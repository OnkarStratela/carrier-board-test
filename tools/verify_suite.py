#!/usr/bin/env python3
"""Run on Pi (via SSH): headless verification of all 12 cb_test modules.

Usage:
  sudo python3 /opt/cb_test/tools/verify_suite.py
  sudo python3 /opt/cb_test/tools/verify_suite.py --demo   # creates then deletes demo report
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, APP)

from hwtests import common as C
from hwtests.registry import REGISTRY
from hwtests.runner import Ctx, run_suite, write_report


class AutoGui:
    """Minimal GUI stub — auto-confirms prompts, skips interactive panels."""

    def log(self, level: str, msg: str) -> None:
        print(f"  [{level}] {msg}")

    def confirm(self, question: str):
        self.log("info", f"auto-confirm: {question[:80]}")
        return True

    def prompt_wait(self, message: str) -> None:
        self.log("info", f"auto-continue: {message[:80]}")

    def show_info_popup(self, title: str, lines):
        for ln in lines[:5]:
            self.log("info", ln)
        return True

    def run_pwm_slider(self, *a, **k):
        return True

    def run_rfid_scan(self, reader, min_tags, simulate):
        if simulate:
            reader.inject_tag()
        return reader.count() >= min_tags

    def run_fan_stress_panel(self, *a, **k):
        return True

    def run_camera_preview(self, cfg):
        from hwtests.camera_capture import camera_available, hardware_hint, prepare_camera_stack

        prepare_camera_stack()
        if camera_available():
            return True
        self.log("fail", hardware_hint())
        return None

    def run_usb_monitor(self, *a, **k):
        return True


def load_config():
    with open(os.path.join(APP, "config.json")) as fh:
        cfg = json.load(fh)
    cfg.setdefault("general", {})["sequential"] = False
    # Use simulate RFID so verify does not need tags
    cfg.setdefault("rfid_reader", {})["backend"] = "simulate"
    return cfg


def run_verify(demo: bool) -> int:
    cfg = load_config()
    results_dir = os.path.join(APP, "results")
    os.makedirs(results_dir, exist_ok=True)
    gui = AutoGui()
    ctx = Ctx(cfg, interactive=True, results_dir=results_dir, gui=gui)
    C.set_gui_context(gui)

    print("=" * 60)
    print("cb_test verify_suite — running all 12 tests (auto GUI)")
    print("=" * 60)

    outcomes = {}
    t0 = time.time()

    def on_start(key, label):
        print(f"\n>> {label}")

    def on_done(r):
        outcomes[r.key] = r.status
        mark = {"PASS": "+", "WARN": "!", "FAIL": "x", "SKIP": "~"}.get(r.status, "?")
        print(f"   [{mark}] {r.status} ({r.duration_s:.1f}s)")

    results = run_suite(ctx, on_test_start=on_start, on_test_done=on_done)
    report_path = write_report(results, ctx)

    if demo:
        print(f"\n(demo report written: {report_path})")
        try:
            os.remove(report_path)
            print("(demo report deleted)")
        except OSError as exc:
            print(f"(could not delete demo report: {exc})")

    elapsed = time.time() - t0
    counts = {C.PASS: 0, C.WARN: 0, C.FAIL: 0, C.SKIP: 0}
    for r in results:
        counts[r.status] = counts.get(r.status, 0) + 1

    print("\n" + "=" * 60)
    print(f"Done in {elapsed:.1f}s — PASS={counts[C.PASS]} WARN={counts[C.WARN]} "
          f"FAIL={counts[C.FAIL]} SKIP={counts[C.SKIP]}")
    for key, label, _ in REGISTRY:
        st = outcomes.get(key, "?")
        print(f"  {label:30s} {st}")
    print("=" * 60)

    # Camera hardware note
    from hwtests.camera_capture import hardware_hint, camera_available

    print("\nCamera hardware:", hardware_hint())
    print("Camera available:", camera_available())

    C.set_gui_context(None)
    return 0 if counts[C.FAIL] == 0 else 1


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--demo", action="store_true", help="write then delete demo report")
    args = p.parse_args()
    if not C.is_root() and C.is_raspberry_pi():
        os.execvp("sudo", ["sudo", "-E", sys.executable, *sys.argv])
    raise SystemExit(run_verify(args.demo))


if __name__ == "__main__":
    main()
