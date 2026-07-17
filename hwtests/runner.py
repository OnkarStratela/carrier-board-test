"""Run cb_test hardware checks (shared by GUI)."""

from __future__ import annotations

import datetime as _dt
import json
import os
from typing import Callable, Dict, List, Optional, Set

from . import common as C
from .registry import REGISTRY


class Ctx:
    def __init__(self, config: dict, interactive: bool, results_dir: str, gui=None):
        self.config = config
        self.interactive = interactive
        self.results_dir = results_dir
        self.gui = gui
        self.test_results: Dict[str, C.TestResult] = {}

    def cfg(self, key: str) -> dict:
        return self.config.get(key, {}) or {}


def run_suite(
    ctx: Ctx,
    *,
    only: Optional[Set[str]] = None,
    skip: Optional[Set[str]] = None,
    on_test_start: Optional[Callable[[str, str], None]] = None,
    on_test_done: Optional[Callable[[C.TestResult], None]] = None,
    stop_flag: Optional[Callable[[], bool]] = None,
) -> List[C.TestResult]:
    if gui := ctx.gui:
        C.set_gui_context(gui)

    results: List[C.TestResult] = []
    skip = skip or set()

    for key, label, func in REGISTRY:
        if stop_flag and stop_flag():
            break
        if only is not None and key not in only:
            continue
        if key in skip:
            continue
        if not ctx.cfg(key).get("enabled", True):
            r = C.TestResult(key=key, label=label, status=C.SKIP,
                             lines=[("info", "disabled in config.json")])
            results.append(r)
            ctx.test_results[key] = r
            if on_test_done:
                on_test_done(r)
            continue

        if on_test_start:
            on_test_start(key, label)

        try:
            out = func(ctx)
        except KeyboardInterrupt:
            break
        except Exception as exc:
            r = C.TestResult(key=key, label=label, status=C.FAIL,
                             lines=[("err", f"test crashed: {exc!r}")])
            results.append(r)
            ctx.test_results[key] = r
            if on_test_done:
                on_test_done(r)
            continue

        batch = out if isinstance(out, list) else ([out] if out is not None else [])
        for r in batch:
            results.append(r)
            ctx.test_results[r.key] = r
            if on_test_done:
                on_test_done(r)

    if ctx.gui:
        C.set_gui_context(None)
    return results


def write_report(results: List[C.TestResult], ctx: Ctx, json_out: Optional[str] = None) -> str:
    """Write JSON report unless general.save_reports is false."""
    if not ctx.config.get("general", {}).get("save_reports", True):
        return ""

    counts = {C.PASS: 0, C.WARN: 0, C.FAIL: 0, C.SKIP: 0}
    for r in results:
        counts[r.status] = counts.get(r.status, 0) + 1

    stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    report = {
        "timestamp": _dt.datetime.now().isoformat(timespec="seconds"),
        "board": C.pi_model(),
        "interactive": ctx.interactive,
        "counts": counts,
        "results": [r.as_dict() for r in results],
    }
    target = json_out or os.path.join(ctx.results_dir, f"report_{stamp}.json")
    os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
    with open(target, "w") as fh:
        json.dump(report, fh, indent=2)
    return target


def summarize_counts(results: List[C.TestResult]) -> dict:
    counts = {C.PASS: 0, C.WARN: 0, C.FAIL: 0, C.SKIP: 0}
    for r in results:
        counts[r.status] = counts.get(r.status, 0) + 1
    return counts
