"""Test 1: Power switch.

A plain inline power switch has no software signal - if the board is running,
the switch + power path already works, and we confirm power-supply health via
vcgencmd. If your switch is wired to a GPIO for sensing, set power_switch.gpio_pin
in config.json and the test will read/toggle-detect it instead.
"""

from __future__ import annotations

import time

from . import common as C


def _power_health(res):
    cmd = C.which("vcgencmd")
    if not cmd:
        res.info("vcgencmd not available; skipping power-supply health read")
        return
    rc, out = C.run([cmd, "get_throttled"])
    if rc == 0 and "=" in out:
        try:
            val = int(out.split("=")[1], 16)
        except ValueError:
            val = None
        if val == 0:
            res.ok("power supply healthy (no under-voltage flags)")
        elif val is not None:
            if val & 0x1:
                res.fail(f"UNDER-VOLTAGE detected right now ({out}) - check power switch/supply/cable")
            elif val & 0x10000:
                res.warn(f"under-voltage has occurred since boot ({out})")
            else:
                res.info(f"throttle flags: {out}")


def test_power_switch(ctx):
    cfg = ctx.cfg("power_switch")
    res = C.Result("power_switch", "1. Power switch")

    # The script is running -> the board received power through the switch.
    res.ok("board is powered and booted (power path through the switch is working)")

    pin = cfg.get("gpio_pin")
    if pin is None:
        res.info("no sense GPIO configured - treating as a plain inline switch")
        _power_health(res)
        if ctx.interactive:
            C.visual_check(res,
                           "Toggle the power switch OFF then ON: does the board power down and "
                           "back up cleanly? (answer after you have verified, board running again)",
                           ctx.interactive, fail_on_no=True)
        else:
            res.info("manual power-cycle check skipped (non-interactive)")
        return res.finalize()

    # GPIO-sensed switch.
    active_high = cfg.get("active_high", True)
    try:
        from gpiozero import Button
    except Exception:
        res.warn("gpiozero not installed; cannot read switch GPIO. Install: pip3 install gpiozero lgpio")
        _power_health(res)
        return res.finalize()

    btn = None
    try:
        btn = Button(pin, pull_up=active_high)
        state = btn.is_pressed
        res.info(f"power switch GPIO{pin} current state: {'PRESSED/ON' if state else 'RELEASED/OFF'}")
        if ctx.interactive:
            res.info("toggle the switch within 10s to confirm the sense line works...")
            start_state = state
            changed = False
            t_end = time.time() + 10
            while time.time() < t_end:
                if btn.is_pressed != start_state:
                    changed = True
                    break
                time.sleep(0.05)
            if changed:
                res.ok("detected switch state change on GPIO{} - sense line works".format(pin))
            else:
                res.warn("no state change detected (switch not toggled, or sense line not wired)")
        else:
            res.ok(f"read switch GPIO{pin}")
    except Exception as exc:
        res.fail(f"could not read GPIO{pin}: {exc}")
    finally:
        try:
            if btn is not None:
                btn.close()
        except Exception:
            pass

    _power_health(res)
    return res.finalize()
