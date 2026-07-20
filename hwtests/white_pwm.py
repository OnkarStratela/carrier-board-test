"""GPIO white light PWM — shared open/close for test GUI and hwtests."""

from __future__ import annotations

from typing import Any


def white_pwm_frequency(cfg: dict) -> int:
    """lgpio tx_pwm supports 0.1–10000 Hz; 1000 Hz avoids flicker and keeps dimming."""
    raw = int(cfg.get("pwm_frequency_hz", 1000))
    return max(100, min(raw, 10000))


def open_white_pwm(cfg: dict, *, initial_pct: int = 50) -> Any:
    from gpiozero import PWMLED

    pin = int(cfg.get("gpio_pin", 13))
    active_high = bool(cfg.get("active_high", True))
    freq = white_pwm_frequency(cfg)
    initial = max(0.0, min(1.0, initial_pct / 100.0))
    return PWMLED(
        pin,
        active_high=active_high,
        frequency=freq,
        initial_value=initial,
    )


def close_white_pwm(pwm: Any) -> None:
    if pwm is None:
        return
    try:
        pwm.value = 0.0
    except Exception:
        pass
    try:
        pwm.close()
    except Exception:
        pass
