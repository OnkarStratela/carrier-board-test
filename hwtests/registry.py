"""Test registry — fixed sequence for bin carrier-board QA."""

from __future__ import annotations

from hwtests import (
    t_camera,
    t_daughterboard,
    t_display,
    t_ethernet,
    t_fan,
    t_lights,
    t_pi,
    t_power,
    t_rfid,
    t_sdcard,
    t_usb,
)

REGISTRY = [
    ("power_switch", "1. Power switch", t_power.test_power_switch),
    ("pi", "2. Raspberry Pi", t_pi.test_pi),
    ("display", "3. Display (HDMI)", t_display.test_display),
    ("rgb_light", "4. RGB light", t_lights.test_rgb_light),
    ("camera", "5. White light & camera", t_camera.test_camera),
    ("fan", "6. Pi fan", t_fan.test_fan),
    ("rfid_reader", "7. Reader & antenna", t_rfid.test_rfid_reader),
    ("sd_card", "8. SD card", t_sdcard.test_sd_card),
    ("ethernet", "9. Ethernet", t_ethernet.test_ethernet),
    ("usb_ports", "10. Extra USB ports", t_usb.test_usb_ports),
    ("daughter_cable", "11. Daughter cable", t_daughterboard.test_daughter_cable),
]

# Run All: these need Confirm / Interactive panels. Everything else runs first automatically.
OPERATOR_TESTS = frozenset({
    "display",
    "rgb_light",
    "camera",
    "fan",
    "rfid_reader",
    "ethernet",
    "usb_ports",
    "daughter_cable",
})

REGISTRY_BY_KEY = {k: (label, fn) for k, label, fn in REGISTRY}
