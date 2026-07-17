"""Tests 4 & 5: RGB light (WS2812 GPIO12) and white light (GPIO13 PWM)."""

from __future__ import annotations

import time

from . import common as C


def _make_strip(cfg):
    from rpi_ws281x import PixelStrip, Color
    strip = PixelStrip(
        cfg.get("led_count", 19),
        cfg.get("gpio_pin", 12),
        cfg.get("freq_hz", 600000),
        cfg.get("dma", 10),
        cfg.get("invert", False),
        cfg.get("brightness", 255),
        cfg.get("channel", 0),
    )
    strip.begin()
    return strip, Color


def _fill(strip, color):
    for i in range(strip.numPixels()):
        strip.setPixelColor(i, color)
    strip.show()


def test_rgb_light(ctx):
    cfg = ctx.cfg("rgb_light")
    res = C.Result("rgb_light", "4. RGB light")

    if not C.is_root():
        res.warn("not running as root — WS2812 may need sudo")

    try:
        strip, Color = _make_strip(cfg)
    except ImportError:
        res.fail("rpi_ws281x not installed (pip3 install rpi_ws281x)")
        return res.finalize()
    except Exception as exc:
        res.fail(f"could not init WS2812 on GPIO{cfg.get('gpio_pin', 12)}: {exc}")
        return res.finalize()

    hold = float(cfg.get("cycle_hold_seconds", 1.2))
    sequence = [
        ("RED", Color(255, 0, 0)),
        ("GREEN", Color(0, 255, 0)),
        ("BLUE", Color(0, 0, 255)),
    ]
    driven = []
    try:
        res.info(f"cycling {cfg.get('led_count', 19)} LEDs on GPIO{cfg.get('gpio_pin', 12)}")
        if strip.numPixels() != int(cfg.get("led_count", 19)):
            res.fail(
                f"LED count mismatch: strip reports {strip.numPixels()}, "
                f"config expects {cfg.get('led_count', 19)}"
            )
            return res.finalize()
        for name, color in sequence:
            res.info(f"showing {name}")
            _fill(strip, color)
            sample = strip.getPixelColor(0)
            if sample != color:
                res.fail(f"{name}: pixel write verify failed (got {sample:#08x}, want {color:#08x})")
                return res.finalize()
            driven.append(name)
            time.sleep(hold)
        _fill(strip, Color(0, 0, 0))
        if driven != ["RED", "GREEN", "BLUE"]:
            res.fail(f"incomplete RGB cycle: {driven}")
            return res.finalize()
        res.ok("drove RED → GREEN → BLUE (pixel write verified)")
        res.set_detail("rgb_driven", driven)
    except Exception as exc:
        res.fail(f"strip error: {exc}")
        return res.finalize()

    if ctx.interactive:
        _fill(strip, Color(255, 0, 0))
    ans = C.confirm("Did the RGB strip show red, green, and blue correctly?", ctx.interactive)
    if ans is True:
        res.ok("operator confirmed RGB colours")
    elif ans is False:
        res.fail("operator rejected RGB colours")
    else:
        res.fail("RGB visual confirmation required — cannot soft-pass")
    try:
        _fill(strip, Color(0, 0, 0))
    except Exception:
        pass
    return res.finalize()


def test_white_light(ctx):
    cfg = ctx.cfg("white_light")
    res = C.Result("white_light", "5. White light")
    wtype = (cfg.get("type") or "gpio").lower()

    if wtype == "ws281x_shared":
        return _white_via_strip(ctx, res)
    return _white_via_gpio(ctx, res, cfg)


def _white_via_strip(ctx, res):
    rgb_cfg = ctx.cfg("rgb_light")
    cfg = ctx.cfg("white_light")
    try:
        strip, Color = _make_strip(rgb_cfg)
    except Exception as exc:
        res.fail(f"could not init strip for white: {exc}")
        return res.finalize()
    try:
        initial = int(cfg.get("slider_initial_pct", 50))
        _fill(strip, Color(255, 255, 255))
        res.ok("strip driven white")
        if ctx.interactive and cfg.get("pwm_slider", True) and ctx.gui and getattr(ctx.gui, "run_pwm_slider", None):
            def set_brightness(duty):
                b = int(max(0, min(1, duty)) * 255)
                _fill(strip, Color(b, b, b))

            if ctx.gui.run_pwm_slider(rgb_cfg.get("gpio_pin", 12), set_brightness, initial) is False:
                res.fail("operator cancelled white light test")
                return res.finalize()
        C.visual_check(
            res,
            "Did the white light turn on and respond to the brightness slider correctly?",
            ctx.interactive,
        )
    finally:
        try:
            _fill(strip, Color(0, 0, 0))
        except Exception:
            pass
    return res.finalize()


def _white_via_gpio(ctx, res, cfg):
    pin = cfg.get("gpio_pin", 13)
    active_high = cfg.get("active_high", True)

    try:
        from gpiozero import PWMLED
    except Exception:
        res.fail("gpiozero not installed (pip3 install gpiozero lgpio)")
        return res.finalize()

    pwm = None
    try:
        pwm = PWMLED(pin, active_high=active_high)
        res.info(f"white light on GPIO{pin} via PWM")

        def set_brightness(duty: float) -> None:
            pwm.value = max(0.0, min(1.0, duty))

        initial = int(cfg.get("slider_initial_pct", 50))
        if ctx.interactive and cfg.get("pwm_slider", True):
            if ctx.gui and getattr(ctx.gui, "run_pwm_slider", None):
                if ctx.gui.run_pwm_slider(pin, set_brightness, initial) is False:
                    res.fail("operator cancelled white light test")
                    return res.finalize()
            else:
                from .ui_pwm_slider import has_display, run_brightness_slider
                if has_display():
                    if run_brightness_slider(set_brightness, pin=pin, initial_pct=initial,
                                           title="White Light Brightness") is False:
                        res.fail("operator cancelled white light test")
                        return res.finalize()
                else:
                    set_brightness(1.0)

        C.visual_check(
            res,
            "Did the white light turn on and respond to the brightness slider correctly?",
            ctx.interactive,
        )
    except Exception as exc:
        res.fail(f"GPIO{pin} error: {exc}")
    finally:
        try:
            if pwm is not None:
                pwm.value = 0.0
                pwm.close()
        except Exception:
            pass
    return res.finalize()
