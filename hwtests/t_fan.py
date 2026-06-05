"""Test 5: Pi fan - detect the cooling fan, read RPM, and spin it up under load.

Works with the Raspberry Pi 5 active cooler / official PWM fans (tach exposed
via hwmon as fanN_input) and with the thermal-framework cooling_device used by
the Pi 4 PoE/fan HATs. Falls back to an interactive "is the fan spinning?" check.
"""

from __future__ import annotations

import glob
import multiprocessing
import os
import time

from . import common as C


def _find_fan_rpm_files():
    paths = []
    for p in glob.glob("/sys/class/hwmon/hwmon*/fan*_input"):
        paths.append(p)
    # Pi 5 cooling fan platform device
    for p in glob.glob("/sys/devices/platform/cooling_fan/hwmon/hwmon*/fan*_input"):
        if p not in paths:
            paths.append(p)
    return paths


def _read_rpm():
    best = None
    for p in _find_fan_rpm_files():
        raw = C.read_text(p)
        if raw and raw.isdigit():
            val = int(raw)
            best = val if best is None else max(best, val)
    return best


def _find_cooling_devices():
    devs = []
    for d in glob.glob("/sys/class/thermal/cooling_device*"):
        typ = C.read_text(os.path.join(d, "type")) or ""
        if "fan" in typ.lower() or "cooling_fan" in typ.lower() or "pwm-fan" in typ.lower():
            devs.append((d, typ))
    return devs


def _burn(stop_at):
    x = 0
    while time.time() < stop_at:
        x += 1
        x *= 2
        x %= 1000000007


def _stress_cpu(seconds: int):
    """Spin all cores for `seconds` to provoke the fan to speed up."""
    stop_at = time.time() + seconds
    procs = []
    n = max(1, (os.cpu_count() or 1))
    try:
        for _ in range(n):
            p = multiprocessing.Process(target=_burn, args=(stop_at,))
            p.start()
            procs.append(p)
        for p in procs:
            p.join()
    except Exception:
        # If multiprocessing is unavailable, just busy-loop on this thread.
        _burn(stop_at)


def test_fan(ctx):
    cfg = ctx.cfg("fan")
    res = C.Result("fan", "5. Pi fan")

    if not C.is_raspberry_pi():
        res.skip("not running on a Raspberry Pi")
        return res.finalize()

    rpm_files = _find_fan_rpm_files()
    cooling = _find_cooling_devices()
    have_tach = bool(rpm_files)

    if have_tach:
        res.info(f"fan tachometer found: {rpm_files[0]}")
    if cooling:
        for d, typ in cooling:
            state = C.read_text(os.path.join(d, "cur_state"))
            maxs = C.read_text(os.path.join(d, "max_state"))
            res.info(f"cooling device '{typ}': state {state}/{maxs}")

    if not have_tach and not cooling:
        res.warn("no fan tachometer or cooling device detected in sysfs")
        C.visual_check(res, "Is the Pi fan physically spinning?", ctx.interactive)
        return res.finalize()

    # If we have a tachometer, spin the CPU and confirm RPM rises.
    if have_tach:
        idle = _read_rpm()
        res.info(f"idle fan RPM: {idle}")
        stress_s = int(cfg.get("stress_seconds", 8) or 0)
        if stress_s > 0:
            res.info(f"stressing CPU for {stress_s}s to spin up the fan...")
            _stress_cpu(stress_s)
            time.sleep(1.0)
            loaded = _read_rpm()
            res.info(f"fan RPM under load: {loaded}")
        else:
            loaded = idle

        min_rpm = cfg.get("min_expected_rpm", 100)
        peak = max(v for v in (idle, loaded) if v is not None) if (idle is not None or loaded is not None) else None
        if peak is None:
            res.warn("could not read RPM value")
        elif peak >= min_rpm:
            res.ok(f"fan is spinning (peak {peak} RPM)")
        else:
            res.warn(f"fan RPM stayed low (peak {peak} RPM). It may only spin when hot, "
                     f"or it is not connected.")
            C.visual_check(res, "Is the Pi fan spinning now?", ctx.interactive, fail_on_no=True)
    else:
        # Only a cooling_device (no tach): we can see state but not RPM.
        res.info("fan controlled via thermal cooling device (no RPM tach exposed)")
        C.visual_check(res, "Is the Pi fan spinning (at least sometimes when warm)?",
                       ctx.interactive, fail_on_no=False)

    return res.finalize()
