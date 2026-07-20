"""Map each CM4 Pi serial to a stable SID on the shared test SD card."""

from __future__ import annotations

import json
import os
from typing import Dict


def read_pi_serial() -> str:
    try:
        with open("/proc/cpuinfo", encoding="utf-8") as fh:
            for line in fh:
                if line.lower().startswith("serial"):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return ""


def _map_path(results_dir: str) -> str:
    return os.path.join(results_dir, "pi_sid_map.json")


def _load_map(path: str) -> Dict[str, str]:
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            return {str(k): str(v) for k, v in data.items()}
    except (OSError, json.JSONDecodeError, TypeError):
        pass
    return {}


def _save_map(path: str, mapping: Dict[str, str]) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(mapping, fh, indent=2, sort_keys=True)
        fh.write("\n")
    os.replace(tmp, path)


def _next_sid(mapping: Dict[str, str], max_slots: int) -> str:
    used = set()
    for value in mapping.values():
        text = str(value).strip()
        if text.isdigit():
            used.add(int(text))
    for n in range(1, max_slots + 1):
        if n not in used:
            return str(n)
    return ""


def sid_for_pi(results_dir: str, *, fallback: str = "", max_slots: int = 150) -> str:
    """Return stable SID for this CM4; assign the next free slot for a new Pi."""
    serial = read_pi_serial()
    if not serial:
        return fallback.strip()

    path = _map_path(results_dir)
    mapping = _load_map(path)
    if serial in mapping:
        return mapping[serial].strip()

    sid = _next_sid(mapping, max_slots) or serial
    mapping[serial] = sid
    try:
        _save_map(path, mapping)
    except OSError:
        pass
    return sid
