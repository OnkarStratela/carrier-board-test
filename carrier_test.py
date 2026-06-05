#!/usr/bin/env python3
"""Carrier board test suite.

Runs a sequence of hardware checks against the Raspberry Pi carrier board and
prints a clear PASS / WARN / FAIL report so you can verify every component
before deployment.

Usage (run ON the Pi):
    sudo python3 carrier_test.py                 # run everything (recommended)
    sudo python3 carrier_test.py --list          # show available tests
    sudo python3 carrier_test.py --only camera,lights
    sudo python3 carrier_test.py --skip display
    sudo python3 carrier_test.py --non-interactive   # no y/n prompts (CI/headless)

`sudo` is needed because the WS2812 LED strip and some sysfs reads require root.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from hwtests import common as C  # noqa: E402
from hwtests import (  # noqa: E402
    t_camera,
    t_daughterboard,
    t_display,
    t_fan,
    t_lights,
    t_pi,
    t_power,
    t_sdcard,
)

# key -> (human label, callable(ctx) -> TestResult | list[TestResult])
REGISTRY = [
    ("power_switch", "1. Power switch", t_power.test_power_switch),
    ("rgb_light", "2. RGB light", t_lights.test_rgb_light),
    ("white_light", "3. White light", t_lights.test_white_light),
    ("pi", "4. Raspberry Pi", t_pi.test_pi),
    ("fan", "5. Pi fan", t_fan.test_fan),
    ("camera", "6. Pi camera", t_camera.test_camera),
    ("sd_card", "7. SD card", t_sdcard.test_sd_card),
    ("daughterboard", "8. Daughter board (ribbon/eth/usb/power)", t_daughterboard.test_daughterboard),
    ("display", "9. Display (HDMI)", t_display.test_display),
]


class Ctx:
    """Carried into every test: parsed config + runtime flags + paths."""

    def __init__(self, config: dict, interactive: bool, results_dir: str):
        self.config = config
        self.interactive = interactive
        self.results_dir = results_dir

    def cfg(self, key: str) -> dict:
        return self.config.get(key, {}) or {}


def load_config(path: str) -> dict:
    try:
        with open(path, "r") as fh:
            return json.load(fh)
    except FileNotFoundError:
        print(f"{C.YELLOW}config.json not found at {path}; using built-in defaults.{C.RESET}")
        return {}
    except json.JSONDecodeError as exc:
        print(f"{C.RED}config.json is invalid JSON: {exc}{C.RESET}")
        sys.exit(2)


def banner(title: str) -> None:
    print()
    print(f"{C.BOLD}{C.BLUE}{'=' * 64}{C.RESET}")
    print(f"{C.BOLD}{C.BLUE}{title}{C.RESET}")
    print(f"{C.BOLD}{C.BLUE}{'=' * 64}{C.RESET}")


def main() -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    parser = argparse.ArgumentParser(description="Raspberry Pi carrier board test suite")
    parser.add_argument("--config", default=os.path.join(here, "config.json"))
    parser.add_argument("--only", help="comma list of test keys to run")
    parser.add_argument("--skip", help="comma list of test keys to skip")
    parser.add_argument("--non-interactive", action="store_true",
                        help="do not ask y/n questions (visual checks become WARN)")
    parser.add_argument("--list", action="store_true", help="list test keys and exit")
    parser.add_argument("--json", dest="json_out", help="write JSON report to this path")
    args = parser.parse_args()

    if args.list:
        print("Available tests:")
        for key, label, _ in REGISTRY:
            print(f"  {key:16s} {label}")
        return 0

    config = load_config(args.config)
    general = config.get("general", {}) or {}
    interactive = general.get("interactive", True) and not args.non_interactive
    if not sys.stdin.isatty():
        interactive = False

    results_dir = os.path.join(here, general.get("results_dir", "results"))
    os.makedirs(results_dir, exist_ok=True)

    ctx = Ctx(config, interactive, results_dir)

    only = set(s.strip() for s in args.only.split(",")) if args.only else None
    skip = set(s.strip() for s in args.skip.split(",")) if args.skip else set()

    banner("CARRIER BOARD TEST SUITE")
    print(f"Board   : {C.BOLD}{C.pi_model()}{C.RESET}")
    print(f"Mode    : {'interactive' if interactive else 'non-interactive'}")
    print(f"Root    : {'yes' if C.is_root() else C.YELLOW + 'NO (run with sudo for LED/sysfs tests)' + C.RESET}")
    print(f"Time    : {_dt.datetime.now().isoformat(timespec='seconds')}")
    if not C.is_raspberry_pi():
        print(f"{C.YELLOW}WARNING: this does not look like a Raspberry Pi. Hardware tests will mostly SKIP.{C.RESET}")

    results = []
    for key, label, func in REGISTRY:
        if only is not None and key not in only:
            continue
        if key in skip:
            continue
        if not ctx.cfg(key).get("enabled", True):
            r = C.TestResult(key=key, label=label, status=C.SKIP,
                             lines=[("info", "disabled in config.json")])
            results.append(r)
            continue

        banner(label)
        try:
            out = func(ctx)
        except KeyboardInterrupt:
            print(f"\n{C.YELLOW}Interrupted by user; stopping.{C.RESET}")
            break
        except Exception as exc:  # a buggy/throwing test must not kill the suite
            r = C.TestResult(key=key, label=label, status=C.FAIL,
                             lines=[("err", f"test crashed: {exc!r}")])
            print(f"   {C.RED}x test crashed: {exc!r}{C.RESET}")
            results.append(r)
            continue

        if isinstance(out, list):
            results.extend(out)
        elif out is not None:
            results.append(out)

    return summarize(results, ctx, args.json_out)


def summarize(results, ctx, json_out) -> int:
    banner("SUMMARY")
    counts = {C.PASS: 0, C.WARN: 0, C.FAIL: 0, C.SKIP: 0}
    for r in results:
        counts[r.status] = counts.get(r.status, 0) + 1
        print(f"  [{C.status_label(r.status)}] {r.label}")

    print()
    print(f"  {C.GREEN}{counts[C.PASS]} pass{C.RESET}  "
          f"{C.YELLOW}{counts[C.WARN]} warn{C.RESET}  "
          f"{C.RED}{counts[C.FAIL]} fail{C.RESET}  "
          f"{C.GREY}{counts[C.SKIP]} skip{C.RESET}")

    stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    report = {
        "timestamp": _dt.datetime.now().isoformat(timespec="seconds"),
        "board": C.pi_model(),
        "interactive": ctx.interactive,
        "counts": counts,
        "results": [r.as_dict() for r in results],
    }
    default_json = os.path.join(ctx.results_dir, f"report_{stamp}.json")
    target = json_out or default_json
    try:
        with open(target, "w") as fh:
            json.dump(report, fh, indent=2)
        print(f"\n  {C.DIM}Full report written to {target}{C.RESET}")
    except OSError as exc:
        print(f"\n  {C.YELLOW}Could not write report: {exc}{C.RESET}")

    if counts[C.FAIL] > 0:
        print(f"\n{C.RED}{C.BOLD}RESULT: FAIL - board is NOT ready for deployment.{C.RESET}")
        return 1
    if counts[C.WARN] > 0:
        print(f"\n{C.YELLOW}{C.BOLD}RESULT: PASS WITH WARNINGS - review the items above.{C.RESET}")
        return 0
    print(f"\n{C.GREEN}{C.BOLD}RESULT: PASS - all checked components are working.{C.RESET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
