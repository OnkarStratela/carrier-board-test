#!/usr/bin/env python3
"""Run everything and keep it on.

A continuous "show the board is alive" runner for the Raspberry Pi carrier
board. Unlike carrier_test.py (which runs once and exits), this stays running
until you press Ctrl+C and drives all three visible components at the same
time:

* RGB light (WS2812 strip, GPIO12)  -> cycles RED -> BLUE -> GREEN forever.
* White light (own GPIO, default 13) -> turns on at startup and stays solid on
  until the system is shut down.
* Fan                                 -> starts slow and ramps faster every
  second until it reaches full speed, then holds.

Every status line is printed GREEN when the component is okay and RED when it
is not, so a glance at the terminal tells you whether the board is healthy.

Usage (run ON the Pi):
    sudo python3 run_all.py
    sudo python3 run_all.py --config /path/to/config.json

`sudo` is required: the WS2812 strip, GPIO output and the fan cooling-device
all need root.
"""

from __future__ import annotations

import argparse
import atexit
import glob
import json
import multiprocessing
import os
import signal
import subprocess
import sys
import threading
import time

# ── Colours: forced on so OK=green / NOT-OK=red is always visible ──
_USE_COLOR = os.environ.get("NO_COLOR") is None

def _c(code: str) -> str:
    return code if _USE_COLOR else ""

RESET = _c("\033[0m")
BOLD = _c("\033[1m")
DIM = _c("\033[2m")
RED = _c("\033[31m")
GREEN = _c("\033[32m")
YELLOW = _c("\033[33m")
BLUE = _c("\033[34m")
CYAN = _c("\033[36m")

_PRINT_LOCK = threading.Lock()


def _stamp() -> str:
    return time.strftime("%H:%M:%S")


def ok(tag: str, msg: str) -> None:
    with _PRINT_LOCK:
        print(f"{GREEN}[{_stamp()}] [{tag}] + {msg}{RESET}", flush=True)


def bad(tag: str, msg: str) -> None:
    with _PRINT_LOCK:
        print(f"{RED}[{_stamp()}] [{tag}] x {msg}{RESET}", flush=True)


def info(tag: str, msg: str) -> None:
    # Informational lines are green too: "everything else green if it's okay".
    with _PRINT_LOCK:
        print(f"{GREEN}[{_stamp()}] [{tag}] - {msg}{RESET}", flush=True)


def banner(title: str) -> None:
    with _PRINT_LOCK:
        print()
        print(f"{BOLD}{BLUE}{'=' * 64}{RESET}")
        print(f"{BOLD}{BLUE}{title}{RESET}")
        print(f"{BOLD}{BLUE}{'=' * 64}{RESET}")


def is_raspberry_pi() -> bool:
    try:
        with open("/proc/device-tree/model") as fh:
            if "raspberry pi" in fh.read().lower():
                return True
    except OSError:
        pass
    try:
        with open("/proc/cpuinfo") as fh:
            txt = fh.read().lower()
            return "raspberry pi" in txt or "bcm" in txt
    except OSError:
        return False


def is_root() -> bool:
    return hasattr(os, "geteuid") and os.geteuid() == 0


def load_config(path: str) -> dict:
    try:
        with open(path, "r") as fh:
            return json.load(fh)
    except FileNotFoundError:
        bad("CONFIG", f"config.json not found at {path}; using built-in defaults.")
        return {}
    except json.JSONDecodeError as exc:
        bad("CONFIG", f"config.json is invalid JSON: {exc}")
        return {}


def _force_gpio_low(pin: int) -> None:
    """Drive `pin` LOW at the SoC pin-mux level so a GPIO light ends up OFF
    even on an unclean exit (matches the cleanup used in rfid_led.py)."""
    for cmd in (
        ["pinctrl", "set", str(pin), "op", "dl"],
        ["raspi-gpio", "set", str(pin), "op", "dl"],
    ):
        try:
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=2)
            return
        except Exception:
            continue


# ── White light: turn on, hold until shutdown ───────────────
class WhiteLight:
    """Solid white illuminator on its own GPIO, held on for the whole session."""

    def __init__(self, cfg: dict):
        wl = cfg.get("white_light", {}) or {}
        # Default to GPIO13 (the always-on white LED in rfid_led.py) when the
        # config leaves the pin unset.
        self.pin = wl.get("gpio_pin")
        if self.pin is None:
            self.pin = 13
        self.active_high = wl.get("active_high", True)
        self.brightness = float(wl.get("brightness", 1.0))
        self._dev = None

    def start(self) -> bool:
        try:
            from gpiozero import PWMLED
        except Exception as exc:
            bad("WHITE", f"gpiozero not available ({exc}); white light NOT on. "
                         f"Install with: sudo pip3 install gpiozero lgpio")
            return False
        # Register the SoC-level LOW fallback before claiming the pin so it runs
        # after gpiozero's own atexit cleanup.
        atexit.register(_force_gpio_low, self.pin)
        try:
            self._dev = PWMLED(self.pin, active_high=self.active_high)
            self._dev.value = max(0.0, min(1.0, self.brightness))
            ok("WHITE", f"white light ON (GPIO{self.pin} @ {int(self.brightness * 100)}%); "
                        f"will stay on until shutdown.")
            return True
        except Exception as exc:
            bad("WHITE", f"could not drive GPIO{self.pin}: {exc}")
            return False

    def stop(self) -> None:
        if self._dev is not None:
            try:
                self._dev.value = 0.0
                time.sleep(0.05)
            except Exception:
                pass
            try:
                self._dev.close()
            except Exception:
                pass
        _force_gpio_low(self.pin)
        info("WHITE", "white light off.")


# ── RGB light: cycle red -> blue -> green forever ───────────
class RgbCycler(threading.Thread):
    def __init__(self, cfg: dict, stop_event: threading.Event):
        super().__init__(daemon=True)
        self.cfg = cfg.get("rgb_light", {}) or {}
        self.stop_event = stop_event
        self.hold_s = float(self.cfg.get("cycle_hold_seconds", 1.0))
        self._strip = None
        self._Color = None

    def _make_strip(self):
        from rpi_ws281x import PixelStrip, Color
        strip = PixelStrip(
            self.cfg.get("led_count", 18),
            self.cfg.get("gpio_pin", 12),
            self.cfg.get("freq_hz", 800000),
            self.cfg.get("dma", 10),
            self.cfg.get("invert", False),
            self.cfg.get("brightness", 100),
            self.cfg.get("channel", 0),
        )
        strip.begin()
        return strip, Color

    def _fill(self, color) -> None:
        for i in range(self._strip.numPixels()):
            self._strip.setPixelColor(i, color)
        self._strip.show()

    def run(self) -> None:
        try:
            self._strip, self._Color = self._make_strip()
        except ImportError:
            bad("RGB", "rpi_ws281x not installed; RGB strip NOT cycling. "
                       "Install with: sudo pip3 install rpi_ws281x")
            return
        except Exception as exc:
            bad("RGB", f"could not initialise WS2812 strip on "
                       f"GPIO{self.cfg.get('gpio_pin', 12)}: {exc}")
            return

        Color = self._Color
        sequence = [
            ("RED", Color(255, 0, 0)),
            ("BLUE", Color(0, 0, 255)),
            ("GREEN", Color(0, 255, 0)),
        ]
        ok("RGB", f"cycling {self.cfg.get('led_count', 18)} LEDs on "
                  f"GPIO{self.cfg.get('gpio_pin', 12)}: RED -> BLUE -> GREEN")
        try:
            while not self.stop_event.is_set():
                for name, color in sequence:
                    if self.stop_event.is_set():
                        break
                    self._fill(color)
                    info("RGB", f"showing {name}")
                    self.stop_event.wait(self.hold_s)
        except Exception as exc:
            bad("RGB", f"error while driving strip: {exc}")
        finally:
            try:
                self._fill(Color(0, 0, 0))
            except Exception:
                pass
            info("RGB", "strip off.")


# ── Fan: start slow, ramp faster every second ───────────────
def _burn(stop_at: float) -> None:
    x = 0
    while time.time() < stop_at:
        x = (x * 2 + 1) % 1000000007


class FanRamp(threading.Thread):
    """Ramp the fan one step faster every second until it hits full speed.

    Tries, in order:
      1. A direct PWM fan pin  (config: fan.pwm_gpio_pin)         -> duty 0..1
      2. A kernel thermal cooling_device cur_state               -> 0..max_state
      3. CPU stress fallback (a thermally controlled fan spins up as it heats).
    """

    def __init__(self, cfg: dict, stop_event: threading.Event):
        super().__init__(daemon=True)
        self.cfg = cfg.get("fan", {}) or {}
        self.stop_event = stop_event
        self._pwm = None

    # -- method 1: direct PWM pin -------------------------------------
    def _run_pwm_pin(self, pin: int) -> bool:
        try:
            from gpiozero import PWMOutputDevice
        except Exception:
            return False
        try:
            self._pwm = PWMOutputDevice(pin)
        except Exception as exc:
            bad("FAN", f"could not open PWM fan on GPIO{pin}: {exc}")
            return False

        start = float(self.cfg.get("pwm_start", 0.2))
        step = float(self.cfg.get("pwm_step", 0.1))
        duty = start
        self._pwm.value = max(0.0, min(1.0, duty))
        ok("FAN", f"PWM fan on GPIO{pin}: starting slow at {int(duty * 100)}% duty, "
                  f"+{int(step * 100)}% every second.")
        while not self.stop_event.is_set():
            self.stop_event.wait(1.0)
            if self.stop_event.is_set():
                break
            if duty < 1.0:
                duty = min(1.0, duty + step)
                self._pwm.value = duty
                if duty >= 1.0:
                    ok("FAN", "fan at FULL speed (100% duty); holding.")
                else:
                    info("FAN", f"fan speeding up: {int(duty * 100)}% duty")
        try:
            self._pwm.value = 0.0
            self._pwm.close()
        except Exception:
            pass
        info("FAN", "fan off.")
        return True

    # -- method 2: thermal cooling_device -----------------------------
    def _find_cooling_device(self):
        for d in sorted(glob.glob("/sys/class/thermal/cooling_device*")):
            try:
                with open(os.path.join(d, "type")) as fh:
                    typ = fh.read().strip().lower()
            except OSError:
                continue
            if "fan" in typ:
                cur = os.path.join(d, "cur_state")
                if os.access(cur, os.W_OK):
                    return d, typ, cur
        return None

    def _run_cooling_device(self) -> bool:
        found = self._find_cooling_device()
        if not found:
            return False
        d, typ, cur = found
        try:
            with open(os.path.join(d, "max_state")) as fh:
                max_state = int(fh.read().strip())
        except (OSError, ValueError):
            max_state = 1
        if max_state < 1:
            max_state = 1

        ok("FAN", f"cooling device '{typ}' (0..{max_state}): "
                  f"starting slow, +1 step every second.")
        level = 0
        try:
            with open(cur, "w") as fh:
                fh.write("0")
                fh.flush()
        except OSError as exc:
            bad("FAN", f"could not write cur_state: {exc}")
            return False

        while not self.stop_event.is_set():
            self.stop_event.wait(1.0)
            if self.stop_event.is_set():
                break
            if level < max_state:
                level += 1
            try:
                with open(cur, "w") as fh:  # rewrite each second so the
                    fh.write(str(level))    # thermal governor doesn't undo us
                    fh.flush()
            except OSError as exc:
                bad("FAN", f"lost control of fan cur_state: {exc}")
                return True
            if level >= max_state:
                ok("FAN", f"fan at FULL speed (state {level}/{max_state}); holding.")
            else:
                info("FAN", f"fan speeding up: state {level}/{max_state}")
        try:
            with open(cur, "w") as fh:
                fh.write("0")
        except OSError:
            pass
        info("FAN", "fan back to automatic control.")
        return True

    # -- method 3: CPU stress fallback --------------------------------
    def _run_cpu_stress(self) -> None:
        info("FAN", "no controllable fan found; stressing the CPU so a "
                    "thermally-controlled fan spins up (it gets faster as the "
                    "chip heats).")
        n = max(1, os.cpu_count() or 1)
        procs = []
        far = time.time() + 10 * 365 * 24 * 3600  # effectively "until killed"
        try:
            for _ in range(n):
                p = multiprocessing.Process(target=_burn, args=(far,), daemon=True)
                p.start()
                procs.append(p)
            ok("FAN", f"CPU load running on {n} core(s); fan should ramp up as it heats.")
            self.stop_event.wait()
        finally:
            for p in procs:
                try:
                    p.terminate()
                except Exception:
                    pass
            info("FAN", "CPU load stopped.")

    def run(self) -> None:
        try:
            pwm_pin = self.cfg.get("pwm_gpio_pin")
            if pwm_pin is not None and self._run_pwm_pin(int(pwm_pin)):
                return
            if self._run_cooling_device():
                return
            self._run_cpu_stress()
        except Exception as exc:
            bad("FAN", f"fan control crashed: {exc}")


def main() -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    parser = argparse.ArgumentParser(
        description="Run everything on the carrier board and keep it on.")
    parser.add_argument("--config", default=os.path.join(here, "config.json"))
    args = parser.parse_args()

    config = load_config(args.config)

    banner("RUN EVERYTHING - carrier board live mode")
    if not is_root():
        bad("SYSTEM", "NOT running as root. The WS2812 strip, GPIO and fan need "
                      "sudo. Re-run with: sudo python3 run_all.py")
    if not is_raspberry_pi():
        bad("SYSTEM", "this does not look like a Raspberry Pi; hardware control "
                      "will likely fail. (Running anyway for a dry run.)")
    else:
        ok("SYSTEM", "Raspberry Pi detected; bringing everything up.")

    stop_event = threading.Event()

    white = WhiteLight(config)
    white.start()

    rgb = RgbCycler(config, stop_event)
    fan = FanRamp(config, stop_event)
    rgb.start()
    fan.start()

    shutting_down = threading.Event()

    def shutdown(*_args) -> None:
        if shutting_down.is_set():
            return
        shutting_down.set()
        with _PRINT_LOCK:
            print()
        info("SYSTEM", "shutting down... (Ctrl+C)")
        stop_event.set()
        rgb.join(timeout=3)
        fan.join(timeout=3)
        white.stop()
        ok("SYSTEM", "all components stopped cleanly.")

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    ok("SYSTEM", "everything is running. Press Ctrl+C to stop.")
    try:
        while not stop_event.is_set():
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
