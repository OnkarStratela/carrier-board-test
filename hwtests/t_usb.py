"""Test 10: Extra USB ports — labelled board/rear ports + device type when possible."""

from __future__ import annotations

import glob
import os
import re
import time

from . import common as C

# Known VID:PID → short name
_KNOWN = {
    "1a86:e5e3": "Display (touch)",
    "04d8:00df": "CAEN reader",
    "0bda:8152": "USB Ethernet",
    "1a40:0101": "USB Hub",
    "1d6b:0002": "Root hub",
}

# Physical layout (confirmed from photos) mapped to USB sysfs paths on this carrier.
# Board Type-A stack top→bottom; rear panel = outer Terminus hub ports 3 & 4.
_PORT_MAP = [
    # (label, hub_sys_path_suffix after "1-", port number on that hub)
    ("Board Port 1 (top)", "1.1", 4),   # CAEN
    ("Board Port 2", "1.1", 3),       # Display touch
    ("Board Port 3", "1.1", 2),       # free
    ("Board Port 4 (bottom)", "1.1", 1),  # free
    ("Rear USB 1", "1", 3),           # free (rear panel)
    ("Rear USB 2", "1", 4),           # free (rear panel)
]


def _read(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def _list_usb_devices():
    lsusb = C.which("lsusb")
    if lsusb:
        rc, out = C.run([lsusb])
        if rc == 0:
            return [ln.strip() for ln in out.splitlines() if ln.strip()]
    devices = []
    for p in glob.glob("/sys/bus/usb/devices/*/product"):
        name = _read(p)
        if name:
            devices.append(name)
    return devices


def _vid_pid_from_lsusb(line: str) -> str | None:
    m = re.search(r"ID\s+([0-9a-fA-F]{4}):([0-9a-fA-F]{4})", line)
    if not m:
        return None
    return f"{m.group(1).lower()}:{m.group(2).lower()}"


def _classify_node(sys_base: str, vid_pid: str, product: str) -> str:
    """Return a short device description (known name or keyboard/mouse/stick/…)."""
    if vid_pid in _KNOWN:
        return _KNOWN[vid_pid]

    classes = set()
    protocols = set()
    for iface_dir in glob.glob(os.path.join(sys_base, "*:*/")):
        ic = _read(os.path.join(iface_dir, "bInterfaceClass")).lower()
        ip = _read(os.path.join(iface_dir, "bInterfaceProtocol")).lower()
        if ic:
            classes.add(ic)
        if ip:
            protocols.add(ip)

    # HID class 03 — protocol 01 keyboard, 02 mouse
    if "03" in classes:
        if "01" in protocols:
            return "Keyboard"
        if "02" in protocols:
            return "Mouse"
        return "HID device"
    if "08" in classes:
        return "USB stick / storage"
    if "0e" in classes:
        return "Camera / webcam"
    if "01" in classes:
        return "Audio device"
    if "02" in classes or "0a" in classes:
        return "Serial / modem"
    if "09" in classes:
        return "USB Hub"
    if "e0" in classes:
        return "Wireless adapter"

    if product:
        return f"Other — {product}"
    return f"Other — {vid_pid}"


def _device_on_hub_port(hub_suffix: str, port: int) -> dict | None:
    """Find device plugged into hub 1-<hub_suffix> port <port>."""
    # Child path: 1-<hub_suffix>.<port> or deeper
    prefix = f"1-{hub_suffix}.{port}"
    candidates = []
    for base in glob.glob("/sys/bus/usb/devices/*"):
        name = os.path.basename(base)
        if ":" in name:
            continue
        if name == prefix or name.startswith(prefix + "."):
            # Only the direct child of this port (exact prefix or first segment)
            rest = name[len(f"1-{hub_suffix}."):]
            first = rest.split(".")[0]
            if first != str(port):
                continue
            # Prefer the device node at exactly this port, not deeper hubs only if class hub
            vid = _read(os.path.join(base, "idVendor")).lower()
            pid = _read(os.path.join(base, "idProduct")).lower()
            if not vid:
                continue
            # Skip if this node IS the hub itself matching wrong
            depth = name.count(".")
            candidates.append((depth, name, base, f"{vid}:{pid}"))

    if not candidates:
        return None
    # shallowest matching device at this port
    candidates.sort(key=lambda x: x[0])
    _, name, base, vid_pid = candidates[0]
    if vid_pid == "1a40:0101":
        return None  # nested hub entry shouldn't appear as plug-in on outer map wrongly
    product = _read(os.path.join(base, "product"))
    return {
        "sys": base,
        "name": name,
        "vid_pid": vid_pid,
        "product": product,
        "label": _classify_node(base, vid_pid, product),
    }


def format_port_lines(cfg: dict | None = None) -> list[str]:
    """Operator-facing port list matching physical layout."""
    lines = ["USB ports:"]
    free_n = 0
    for label, hub_suf, port in _PORT_MAP:
        dev = _device_on_hub_port(hub_suf, port)
        if dev is None:
            lines.append(f"  {label}: FREE")
            free_n += 1
        else:
            lines.append(f"  {label}: {dev['label']}")
    lines.append(f"({free_n} free)")
    lines.append("Display video: micro HDMI (not USB)")
    return lines


def labelled_device_lines(raw_lines: list[str]) -> list[str]:
    out = []
    for line in raw_lines:
        vid_pid = _vid_pid_from_lsusb(line)
        detail = re.sub(
            r"^Bus\s+\d+\s+Device\s+\d+:\s+ID\s+[0-9a-fA-F]{4}:[0-9a-fA-F]{4}\s*",
            "",
            line,
        ).strip()
        if vid_pid and vid_pid in _KNOWN:
            out.append(f"{_KNOWN[vid_pid]} — {detail}" if detail else _KNOWN[vid_pid])
        elif detail:
            out.append(detail)
        else:
            out.append(line)
    return out


def _non_hub(devices):
    return [d for d in devices if "root hub" not in d.lower() and "hub" not in d.lower()]


def test_usb_ports(ctx):
    cfg = ctx.cfg("usb_ports")
    res = C.Result("usb_ports", "10. Extra USB ports")
    expected = int(cfg.get("expected_extra_ports", 4))

    baseline = _list_usb_devices()
    if not baseline:
        res.warn("could not enumerate USB devices")
        return res.finalize()

    res.info(f"{len(baseline)} USB device(s) at start ({len(_non_hub(baseline))} excluding hubs)")
    for line in format_port_lines(cfg):
        res.info(line)

    confirmed = False
    if ctx.interactive and ctx.gui and getattr(ctx.gui, "run_usb_monitor", None):
        res.info(f"plug into any of the {expected} FREE ports — leave CAEN & Display connected")
        confirmed = ctx.gui.run_usb_monitor(baseline, expected, cfg.get("poll_interval_ms", 1000))
        current = _list_usb_devices()
        new_devs = [d for d in current if d not in set(baseline)]
        res.info(f"{len(new_devs)} new device(s) since start")
        for line in format_port_lines(cfg):
            res.info(line)
    else:
        for n in range(1, expected + 1):
            C.prompt_wait(f"Plug a device into a FREE USB port (#{n}), then Continue…")
            time.sleep(1.0)
            now = _list_usb_devices()
            if set(now) != set(baseline):
                res.ok(f"plug #{n}: USB topology changed")
            else:
                res.warn(f"plug #{n}: no change detected")
            baseline = now
        confirmed = True

    if confirmed is True:
        res.ok("operator confirmed extra USB ports")
        res.set_detail("usb_ok", True)
    elif confirmed is False:
        res.fail("operator rejected USB port test")
        res.set_detail("usb_ok", False)
    else:
        res.set_detail("usb_ok", True)

    return res.finalize()
