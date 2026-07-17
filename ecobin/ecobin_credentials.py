"""Resolve Ecobin kiosk login credentials for the test bench."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional, Tuple

CONFIG_PATH = Path("/opt/cb_test/config.json")


def read_pi_serial() -> str:
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines():
            if line.lower().startswith("serial"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return ""


def load_ecobin_credentials() -> Optional[Tuple[str, str]]:
    """Return (ecobin_id, serial_number) or None if auto-login disabled."""
    try:
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except OSError:
        return None

    ecobin = cfg.get("ecobin") or {}
    if not ecobin.get("auto_login", True):
        return None

    serial = (ecobin.get("serial_number") or read_pi_serial()).strip()
    if not serial:
        return None

    device_id = (ecobin.get("ecobin_id") or f"VN-{serial}").strip()
    return device_id, serial
