"""Test 7: RFID reader and antenna — scan tags, show EPCs, operator confirms."""

from __future__ import annotations

from . import common as C
from .production_stack import ProductionRfidStack, should_use_production_stack
from .rfid_scanner import make_reader, prepare_wedge_scan, run_rfid_scan_cli, run_rfid_scan_ui
from .ui_pwm_slider import has_display


def test_rfid_reader(ctx):
    cfg = ctx.cfg("rfid_reader")
    res = C.Result("rfid_reader", "7. Reader & antenna")
    backend = (cfg.get("backend") or "wedge").lower()
    min_tags = int(cfg.get("min_tags_for_pass", 1))

    if not C.is_raspberry_pi() and backend != "simulate":
        res.skip("not running on a Raspberry Pi")
        return res.finalize()

    res.info(f"backend: {backend}, min tags: {min_tags}")

    stack = None
    full_cfg = ctx.config

    try:
        if should_use_production_stack(full_cfg):
            stack = ProductionRfidStack(full_cfg, gui=ctx.gui)
            stack.start()
        prepare_wedge_scan(cfg, config=full_cfg)
        reader = make_reader(cfg, config=full_cfg)
    except Exception as exc:
        if stack is not None:
            stack.stop()
        res.fail(f"could not create reader: {exc}")
        return res.finalize()

    try:
        reader.start()
        res.ok("reader started — scan tags near the antenna")
    except Exception as exc:
        res.fail(f"could not start reader: {exc}")
        return res.finalize()

    simulate = backend == "simulate"
    passed = False

    try:
        if has_display() or (ctx.gui and getattr(ctx.gui, "run_rfid_scan", None)):
            ui_ok = None
            if ctx.gui and getattr(ctx.gui, "run_rfid_scan", None):
                ui_ok = ctx.gui.run_rfid_scan(reader, min_tags, simulate, stack=stack)
            else:
                ui_ok = run_rfid_scan_ui(reader, min_tags=min_tags, simulate=simulate)
            if ui_ok is True:
                passed = True
            elif ui_ok is False:
                if reader.count() >= min_tags:
                    passed = True
                    res.warn("operator cancelled but enough tags scanned")
                else:
                    res.fail(f"only {reader.count()} tag(s) — need {min_tags}")
            else:
                passed = run_rfid_scan_cli(reader, min_tags=min_tags, res=res)
        elif ctx.interactive:
            passed = run_rfid_scan_cli(reader, min_tags=min_tags, res=res)
        else:
            passed = reader.count() >= min_tags

        for epc in reader.tags():
            res.info(f"  EPC: {epc}")

        if reader.error:
            res.fail(f"reader error: {reader.error}")
            passed = False
        elif passed:
            ans = C.confirm(
                f"Scanned {reader.count()} tag(s). Confirm reader and antenna are working?",
                ctx.interactive,
            )
            if ans is False:
                passed = False
                res.fail("operator rejected reader/antenna")
            else:
                res.ok(f"reader and antenna OK ({reader.count()} EPC(s))")
        elif res._res.status == C.PASS:
            res.fail("not enough tags scanned")
    finally:
        reader.stop()
        if stack is not None:
            stack.stop()

    return res.finalize()
