"""Test 2: Raspberry Pi — model, cores, RAM, temperature, throttling, uptime."""

from __future__ import annotations

import os

from . import common as C


def _vcgencmd(arg: str):
    cmd = C.which("vcgencmd")
    if not cmd:
        return None
    rc, out = C.run([cmd, arg])
    return out if rc == 0 else None


def _collect_pi_info(cfg: dict) -> tuple[list[str], bool]:
    """Return (display lines, healthy_enough_to_pass)."""
    lines: list[str] = []
    healthy = True

    if not C.is_raspberry_pi():
        lines.append("Platform: not a Raspberry Pi (dev machine?)")
        return lines, True

    lines.append(f"Model: {C.pi_model()}")

    cores = os.cpu_count() or 0
    lines.append(f"CPU cores: {cores}")

    try:
        la1, la5, la15 = os.getloadavg()
        lines.append(f"Load average: {la1:.2f} / {la5:.2f} / {la15:.2f}")
    except (OSError, AttributeError):
        pass

    meminfo = C.read_text("/proc/meminfo") or ""
    total_kb = avail_kb = 0
    for line in meminfo.splitlines():
        if line.startswith("MemTotal:"):
            total_kb = int(line.split()[1])
        elif line.startswith("MemAvailable:"):
            avail_kb = int(line.split()[1])
    if total_kb:
        total_mb = total_kb / 1024
        avail_mb = avail_kb / 1024
        lines.append(f"RAM: {total_mb:.0f} MB total, {avail_mb:.0f} MB available")
        min_ram = cfg.get("min_total_ram_mb", 0)
        if min_ram and total_mb < min_ram:
            lines.append(f"WARNING: RAM below expected {min_ram} MB")
            healthy = False

    temp_c = None
    out = _vcgencmd("measure_temp")
    if out and "=" in out:
        try:
            temp_c = float(out.split("=")[1].split("'")[0])
        except (ValueError, IndexError):
            pass
    if temp_c is None:
        raw = C.read_text("/sys/class/thermal/thermal_zone0/temp")
        if raw and raw.isdigit():
            temp_c = int(raw) / 1000.0
    if temp_c is not None:
        max_temp = cfg.get("max_safe_temp_c", 80)
        lines.append(f"SoC temperature: {temp_c:.1f} °C")
        if temp_c >= max_temp:
            lines.append(f"FAIL: temperature at/above limit {max_temp} °C")
            healthy = False
    else:
        lines.append("SoC temperature: unavailable")

    throttled = _vcgencmd("get_throttled")
    if throttled:
        lines.append(f"Throttling: {throttled}")
        try:
            val = int(throttled.split("=")[1], 16)
            if val & 0x7:
                healthy = False
        except ValueError:
            pass
    else:
        lines.append("Throttling: vcgencmd unavailable")

    up = C.read_text("/proc/uptime")
    if up:
        try:
            secs = float(up.split()[0])
            h = int(secs // 3600)
            m = int((secs % 3600) // 60)
            lines.append(f"Uptime: {h}h {m}m")
        except (ValueError, IndexError):
            pass

    return lines, healthy


def test_pi(ctx):
    cfg = ctx.cfg("pi")
    res = C.Result("pi", "2. Raspberry Pi")

    lines, healthy = _collect_pi_info(cfg)
    for line in lines:
        if line.startswith("FAIL:") or line.startswith("WARNING:"):
            res.warn(line)
        else:
            res.info(line)

    if healthy:
        res.ok("Raspberry Pi is up and running")
    else:
        res.fail("Raspberry Pi health checks failed")

    return res.finalize()
