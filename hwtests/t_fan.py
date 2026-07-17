"""Test 6: Pi fan — EMC2305 I2C fan off by default, ramps with CPU stress temperature."""

from __future__ import annotations

import glob
import multiprocessing
import os
import time

from . import common as C

_fan_ctrl = None


def _find_emc_hwmon():
    for h in glob.glob("/sys/class/hwmon/hwmon*"):
        name = C.read_text(os.path.join(h, "name")) or ""
        if "emc" in name.lower():
            return h
    return None


def _find_fan_cooling():
    for d in glob.glob("/sys/class/thermal/cooling_device*"):
        typ = C.read_text(os.path.join(d, "type")) or ""
        if "emc" in typ.lower() or "fan" in typ.lower():
            return d
    return None


def _read_rpm():
    hwmon = _find_emc_hwmon()
    if not hwmon:
        return _read_rpm_legacy()
    raw = C.read_text(os.path.join(hwmon, "fan1_input"))
    if raw and raw.isdigit():
        return int(raw)
    return None


def _read_rpm_legacy():
    best = None
    for p in glob.glob("/sys/class/hwmon/hwmon*/fan*_input"):
        raw = C.read_text(p)
        if raw and raw.isdigit():
            val = int(raw)
            best = val if best is None else max(best, val)
    return best


def _read_temp_c():
    cmd = C.which("vcgencmd")
    if cmd:
        rc, out = C.run([cmd, "measure_temp"])
        if rc == 0 and "=" in out:
            try:
                return float(out.split("=")[1].split("'")[0])
            except (ValueError, IndexError):
                pass
    raw = C.read_text("/sys/class/thermal/thermal_zone0/temp")
    if raw and raw.isdigit():
        return int(raw) / 1000.0
    return None


class FanI2cController:
    """Control EMC2305 fan via kernel cooling_device + hwmon pwm."""

    def __init__(self, cfg: dict):
        self.cooling = _find_fan_cooling()
        self.hwmon = _find_emc_hwmon()
        if not self.cooling and not self.hwmon:
            raise RuntimeError(
                "EMC2305 fan not found — load dtoverlay=i2c-fan,emc2301,i2c_csi_dsi,addr=0x2f"
            )
        max_raw = C.read_text(os.path.join(self.cooling, "max_state")) if self.cooling else None
        self.max_state = int(max_raw) if max_raw and max_raw.isdigit() else 10
        self._pct = 0
        self.set_speed_pct(0)

    @property
    def speed_pct(self) -> int:
        return self._pct

    def set_speed_pct(self, pct: float) -> None:
        pct = max(0.0, min(100.0, pct))
        self._pct = int(round(pct))
        if self.cooling:
            state = int(round((pct / 100.0) * self.max_state))
            try:
                with open(os.path.join(self.cooling, "cur_state"), "w") as fh:
                    fh.write(str(state))
            except OSError:
                pass
        if self.hwmon:
            pwm_path = os.path.join(self.hwmon, "pwm1")
            if os.path.exists(pwm_path):
                try:
                    with open(pwm_path, "w") as fh:
                        fh.write(str(int(round((pct / 100.0) * 255))))
                except OSError:
                    pass

    def speed_for_temp(self, temp_c: float | None, cfg: dict) -> float:
        """Product-style curve: off <60C, ramp through warm/hot, full by 80C."""
        if temp_c is None:
            return 0.0
        lo = float(cfg.get("min_temp_c", 60))   # warm — kick in
        hi = float(cfg.get("max_temp_c", 80))   # hot — full fan before throttle
        if temp_c <= lo:
            return 0.0
        if temp_c >= hi:
            return 100.0
        return ((temp_c - lo) / (hi - lo)) * 100.0


def ensure_fan_thermal(config: dict | None = None) -> None:
    """Match fan speed to current CPU temperature (product-style control)."""
    global _fan_ctrl
    cfg = (config or {}).get("fan", {}) if config else {}
    if not cfg.get("enabled", True):
        return
    try:
        if _fan_ctrl is None:
            _fan_ctrl = FanI2cController(cfg)
        temp = _read_temp_c()
        _fan_ctrl.set_speed_pct(_fan_ctrl.speed_for_temp(temp, cfg))
    except Exception:
        pass


# Back-compat for older call sites
ensure_fan_off = ensure_fan_thermal


def _burn(stop_event):
    x = 0
    while not stop_event.is_set():
        x += 1
        x *= 2
        x %= 1000000007


def _stress_worker(stop_event):
    procs = []
    n = max(1, os.cpu_count() or 1)
    try:
        for _ in range(n):
            p = multiprocessing.Process(target=_burn, args=(stop_event,))
            p.daemon = True
            p.start()
            procs.append(p)
        while not stop_event.is_set():
            time.sleep(0.1)
    finally:
        for p in procs:
            if p.is_alive():
                p.terminate()
            p.join(timeout=1)


class FanStressController:
    """Background CPU stress toggled so temperature (and fan) go up and down."""

    def __init__(self):
        self._stop = multiprocessing.Event()
        self._stop.set()
        self._thread = None

    def is_stressing(self) -> bool:
        return self._thread is not None and self._thread.is_alive() and not self._stop.is_set()

    def start_stress(self):
        if self.is_stressing():
            return
        self._stop.clear()
        import threading
        self._thread = threading.Thread(target=_stress_worker, args=(self._stop,), daemon=True)
        self._thread.start()

    def stop_stress(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None


def test_fan(ctx):
    global _fan_ctrl
    cfg = ctx.cfg("fan")
    res = C.Result("fan", "6. Pi fan")

    if not C.is_raspberry_pi():
        res.skip("not running on a Raspberry Pi")
        return res.finalize()

    fan = None
    try:
        fan = FanI2cController(cfg)
        _fan_ctrl = fan
        res.info("EMC2305 I2C fan detected — temperature controlled")
    except Exception as exc:
        res.fail(str(exc))
        return res.finalize()

    lo = float(cfg.get("min_temp_c", 60))
    hi = float(cfg.get("max_temp_c", 80))
    fan.set_speed_pct(fan.speed_for_temp(_read_temp_c(), cfg))
    res.info(
        f"fan curve: off <{lo:.0f}°C, ramp {lo:.0f}–{hi:.0f}°C, full ≥{hi:.0f}°C "
        f"(Pi throttles ~80°C+); RPM: {_read_rpm() or 'n/a'}"
    )

    controller = FanStressController()
    cool_at = lo + 12.0   # ~72C: stop heating so temp/fan can fall
    heat_at = lo + 2.0    # ~62C: resume heating when cool enough
    min_rpm = int(cfg.get("min_spin_rpm", 400))
    min_pwm = int(cfg.get("min_pwm_for_spin_check", 30))
    evidence = {
        "peak_pwm": 0,
        "peak_rpm": 0,
        "rpm_at_high_pwm": 0,
        "saw_tach": False,
    }

    def read_state():
        temp = _read_temp_c()
        if temp is not None:
            if temp >= cool_at:
                controller.stop_stress()
            elif temp <= heat_at:
                controller.start_stress()
        fan.set_speed_pct(fan.speed_for_temp(temp, cfg))
        rpm = _read_rpm()
        pwm = fan.speed_pct
        if rpm is not None:
            evidence["saw_tach"] = True
            evidence["peak_rpm"] = max(evidence["peak_rpm"], rpm)
            if pwm >= min_pwm:
                evidence["rpm_at_high_pwm"] = max(evidence["rpm_at_high_pwm"], rpm)
        evidence["peak_pwm"] = max(evidence["peak_pwm"], int(pwm or 0))
        return {
            "temp_c": temp,
            "rpm": rpm,
            "pwm_pct": pwm,
            "min_temp_c": lo,
            "max_temp_c": hi,
            "stressing": controller.is_stressing(),
            "gate_ok": (
                evidence["saw_tach"]
                and evidence["peak_pwm"] >= min_pwm
                and evidence["rpm_at_high_pwm"] >= min_rpm
            ),
            "evidence": dict(evidence),
            "min_spin_rpm": min_rpm,
            "min_pwm_for_spin_check": min_pwm,
        }

    def _gates_pass() -> bool:
        return (
            evidence["saw_tach"]
            and evidence["peak_pwm"] >= min_pwm
            and evidence["rpm_at_high_pwm"] >= min_rpm
        )

    confirmed = None
    if ctx.interactive and ctx.gui and getattr(ctx.gui, "run_fan_stress_panel", None):
        controller.start_stress()
        confirmed = ctx.gui.run_fan_stress_panel(controller, read_state)
    else:
        controller.start_stress()
        deadline = time.time() + 45
        while time.time() < deadline and not _gates_pass():
            read_state()
            time.sleep(0.5)
        controller.stop_stress()
        if not _gates_pass():
            confirmed = False
        else:
            confirmed = C.confirm(
                "Did the fan stay off when cool, speed up as temperature rose, and slow as it cooled?",
                ctx.interactive,
            )
            if confirmed is not True:
                confirmed = False

    controller.stop_stress()
    fan.set_speed_pct(fan.speed_for_temp(_read_temp_c(), cfg))
    res.info(
        f"fan evidence — peak PWM {evidence['peak_pwm']}%, "
        f"peak RPM {evidence['peak_rpm']}, "
        f"RPM@{min_pwm}%+ PWM {evidence['rpm_at_high_pwm']} "
        f"(need ≥{min_rpm})"
    )
    res.set_detail("fan_evidence", dict(evidence))

    if confirmed is True and _gates_pass():
        res.ok("operator confirmed temperature-controlled fan — RPM gates passed")
    elif confirmed is True and not _gates_pass():
        res.fail("operator said yes but fan RPM/PWM gates were not met")
    elif confirmed is False:
        res.fail("fan temperature behaviour failed (rejected or RPM gates not met)")
    else:
        res.fail("fan behaviour not confirmed — cannot soft-pass")

    return res.finalize()
