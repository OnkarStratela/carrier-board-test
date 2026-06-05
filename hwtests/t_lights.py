"""Tests 2 & 3: RGB light and White light.

The RGB light is the WS2812 addressable strip on GPIO12 (matches leds_on.py).
The white light may be either:
  - a separate on/off illuminator on its own GPIO  (type: "gpio"), or
  - the same WS2812 strip driven full white            (type: "ws281x_shared").

Both tests physically drive the hardware, then ask the operator to confirm.
"""

from __future__ import annotations

import time

from . import common as C


def _make_strip(cfg):
    """Build and begin a WS2812 PixelStrip from config. Returns (strip, Color)."""
    from rpi_ws281x import PixelStrip, Color
    strip = PixelStrip(
        cfg.get("led_count", 18),
        cfg.get("gpio_pin", 12),
        cfg.get("freq_hz", 800000),
        cfg.get("dma", 10),
        cfg.get("invert", False),
        cfg.get("brightness", 100),
        cfg.get("channel", 0),
    )
    strip.begin()
    return strip, Color


def _fill(strip, color):
    for i in range(strip.numPixels()):
        strip.setPixelColor(i, color)
    strip.show()


# ── RGB light (WS2812 strip) ────────────────────────────────
def test_rgb_light(ctx):
    cfg = ctx.cfg("rgb_light")
    res = C.Result("rgb_light", "2. RGB light")

    if not C.is_root():
        res.warn("not running as root - WS2812 on GPIO needs sudo; result may be unreliable")

    try:
        strip, Color = _make_strip(cfg)
    except ImportError:
        res.fail("rpi_ws281x not installed (pip3 install rpi_ws281x). Cannot drive RGB strip.")
        return res.finalize()
    except Exception as exc:
        res.fail(f"could not initialise WS2812 strip on GPIO{cfg.get('gpio_pin', 12)}: {exc}")
        return res.finalize()

    sequence = [
        ("RED", Color(255, 0, 0)),
        ("GREEN", Color(0, 255, 0)),
        ("BLUE", Color(0, 0, 255)),
    ]
    try:
        res.info(f"cycling {cfg.get('led_count', 18)} LEDs on GPIO{cfg.get('gpio_pin', 12)}")
        for name, color in sequence:
            res.info(f"showing {name}")
            _fill(strip, color)
            time.sleep(1.2 if ctx.interactive else 0.4)
        _fill(strip, Color(0, 0, 0))
        res.ok("drove RED -> GREEN -> BLUE on the strip")
    except Exception as exc:
        res.fail(f"error while driving strip: {exc}")
        return res.finalize()

    # Re-show a colour during the confirm so the operator can look.
    if ctx.interactive:
        _fill(strip, Color(255, 0, 0))
    C.visual_check(res, "Did the RGB strip light up and change colours (red/green/blue)?",
                   ctx.interactive)
    try:
        _fill(strip, Color(0, 0, 0))
    except Exception:
        pass
    return res.finalize()


# ── White light (separate illuminator or shared strip) ──────
def test_white_light(ctx):
    cfg = ctx.cfg("white_light")
    res = C.Result("white_light", "3. White light")
    wtype = (cfg.get("type") or "gpio").lower()

    if wtype == "ws281x_shared":
        return _white_via_strip(ctx, res)
    return _white_via_gpio(ctx, res, cfg)


def _white_via_strip(ctx, res):
    rgb_cfg = ctx.cfg("rgb_light")
    res.info("white light configured as the shared WS2812 strip (full white)")
    if not C.is_root():
        res.warn("not running as root - WS2812 needs sudo")
    try:
        strip, Color = _make_strip(rgb_cfg)
    except ImportError:
        res.fail("rpi_ws281x not installed; cannot drive white via strip")
        return res.finalize()
    except Exception as exc:
        res.fail(f"could not initialise strip: {exc}")
        return res.finalize()
    try:
        _fill(strip, Color(255, 255, 255))
        res.ok("drove strip full white")
        C.visual_check(res, "Did the strip light up bright WHITE?", ctx.interactive)
    except Exception as exc:
        res.fail(f"error driving white: {exc}")
    finally:
        try:
            _fill(strip, Color(0, 0, 0))
        except Exception:
            pass
    return res.finalize()


def _white_via_gpio(ctx, res, cfg):
    pin = cfg.get("gpio_pin")
    if pin is None:
        res.skip("white_light.gpio_pin not set in config.json - cannot test "
                 "(set the BCM pin that switches your white illuminator)")
        return res.finalize()

    active_high = cfg.get("active_high", True)
    try:
        from gpiozero import LED
    except Exception:
        res.fail("gpiozero not installed (pip3 install gpiozero lgpio). Cannot toggle white light.")
        return res.finalize()

    led = None
    try:
        led = LED(pin, active_high=active_high)
        res.info(f"toggling white light on GPIO{pin} (active_high={active_high})")
        for _ in range(3):
            led.on()
            time.sleep(0.5)
            led.off()
            time.sleep(0.3)
        led.on()  # leave on for the visual confirm
        res.ok(f"toggled GPIO{pin}")
        C.visual_check(res, "Did the WHITE light turn on (and blink)?", ctx.interactive)
    except Exception as exc:
        res.fail(f"could not drive GPIO{pin}: {exc}")
    finally:
        try:
            if led is not None:
                led.off()
                led.close()
        except Exception:
            pass
    return res.finalize()
