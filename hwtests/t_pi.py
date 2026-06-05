"""Test 4: Raspberry Pi itself - model, cores, RAM, temperature, throttling."""

from __future__ import annotations

import os

from . import common as C


def _vcgencmd(arg: str):
    cmd = C.which("vcgencmd")
    if not cmd:
        return None
    rc, out = C.run([cmd, arg])
    if rc != 0:
        return None
    return out


def test_pi(ctx):
    cfg = ctx.cfg("pi")
    res = C.Result("pi", "4. Raspberry Pi")

    if not C.is_raspberry_pi():
        res.skip("not running on a Raspberry Pi")
        return res.finalize()

    res.info(f"model: {C.pi_model()}")

    # CPU cores
    try:
        cores = os.cpu_count() or 0
        res.info(f"cpu cores: {cores}")
        if cores < 1:
            res.warn("could not determine CPU core count")
    except Exception as exc:
        res.warn(f"cpu core read failed: {exc}")

    # Load average
    try:
        la1, la5, la15 = os.getloadavg()
        res.info(f"load average: {la1:.2f} {la5:.2f} {la15:.2f}")
    except (OSError, AttributeError):
        pass

    # RAM
    meminfo = C.read_text("/proc/meminfo") or ""
    total_kb = 0
    avail_kb = 0
    for line in meminfo.splitlines():
        if line.startswith("MemTotal:"):
            total_kb = int(line.split()[1])
        elif line.startswith("MemAvailable:"):
            avail_kb = int(line.split()[1])
    if total_kb:
        total_mb = total_kb / 1024
        avail_mb = avail_kb / 1024
        res.info(f"RAM: {total_mb:.0f} MB total, {avail_mb:.0f} MB available")
        min_ram = cfg.get("min_total_ram_mb", 0)
        if min_ram and total_mb < min_ram:
            res.warn(f"total RAM {total_mb:.0f} MB is below expected {min_ram} MB")
        else:
            res.ok("RAM detected")
    else:
        res.warn("could not read /proc/meminfo")

    # Temperature
    temp_c = None
    out = _vcgencmd("measure_temp")  # e.g. "temp=47.2'C"
    if out and "=" in out:
        try:
            temp_c = float(out.split("=")[1].split("'")[0])
        except (ValueError, IndexError):
            temp_c = None
    if temp_c is None:
        raw = C.read_text("/sys/class/thermal/thermal_zone0/temp")
        if raw and raw.isdigit():
            temp_c = int(raw) / 1000.0
    if temp_c is not None:
        max_temp = cfg.get("max_safe_temp_c", 80)
        if temp_c >= max_temp:
            res.fail(f"SoC temperature {temp_c:.1f} C is at/above safe limit {max_temp} C")
        elif temp_c >= max_temp - 10:
            res.warn(f"SoC temperature {temp_c:.1f} C is getting warm (limit {max_temp} C)")
        else:
            res.ok(f"SoC temperature {temp_c:.1f} C (healthy)")
    else:
        res.warn("could not read SoC temperature")

    # Throttling / power
    throttled = _vcgencmd("get_throttled")  # e.g. "throttled=0x0"
    if throttled and "=" in throttled:
        try:
            val = int(throttled.split("=")[1], 16)
        except ValueError:
            val = None
        if val is not None:
            if val == 0:
                res.ok("no throttling/under-voltage flags (throttled=0x0)")
            else:
                flags = []
                if val & 0x1:
                    flags.append("under-voltage NOW")
                if val & 0x4:
                    flags.append("currently throttled")
                if val & 0x2:
                    flags.append("ARM freq capped now")
                if val & 0x10000:
                    flags.append("under-voltage occurred")
                if val & 0x40000:
                    flags.append("throttling occurred")
                msg = f"throttled flags set ({throttled}): " + ", ".join(flags)
                # "now" conditions are real problems; "occurred" are warnings.
                if val & 0x7:
                    res.fail(msg)
                else:
                    res.warn(msg)
    else:
        res.info("vcgencmd not available; skipping throttle check")

    # Uptime (proves the board booted and is stable)
    up = C.read_text("/proc/uptime")
    if up:
        try:
            secs = float(up.split()[0])
            res.info(f"uptime: {secs/3600:.1f} h")
        except (ValueError, IndexError):
            pass

    return res.finalize()
