"""Test 1: Power switch — always passes when the board is running."""

from __future__ import annotations

from . import common as C


def _power_health(res: C.Result) -> None:
    cmd = C.which("vcgencmd")
    if not cmd:
        res.info("vcgencmd not available; skipping under-voltage check")
        return
    rc, out = C.run([cmd, "get_throttled"])
    if rc != 0 or "=" not in out:
        return
    try:
        val = int(out.split("=")[1], 16)
    except ValueError:
        return
    if val == 0:
        res.ok("power supply healthy (no under-voltage flags)")
    elif val & 0x1:
        res.warn(f"under-voltage detected now ({out}) — check supply/cable")
    elif val & 0x10000:
        res.warn(f"under-voltage occurred since boot ({out})")
    else:
        res.info(f"throttle flags: {out}")


def test_power_switch(ctx):
    cfg = ctx.cfg("power_switch")
    res = C.Result("power_switch", "1. Power switch")

    res.ok("board is powered and booted — power switch path is working")
    _power_health(res)

    pin = cfg.get("gpio_pin")
    if pin is not None:
        try:
            from gpiozero import Button
            btn = Button(pin, pull_up=cfg.get("active_high", True))
            state = btn.is_pressed
            res.info(f"optional sense GPIO{pin}: {'ON' if state else 'OFF'}")
            btn.close()
        except Exception as exc:
            res.info(f"sense GPIO{pin} not readable: {exc}")

    res.set_detail("power_ok", True)
    return res.finalize()
