"""LED feedback driven by the `uhf-keyboard-wedge` unique-tag events.

The wedge owns the CAEN reader on /dev/ttyACM0, types each accepted tag into
the fullscreen Chromium page, and publishes first-seen unique EPCs on a Unix
datagram socket (`/run/rfid-wedge-tags.sock`).

When `website_bloom_enabled` is active, green bloom is triggered only by
website success events on `/run/website-bloom.sock` (from the CDP watcher),
not directly from raw tag socket events. Otherwise each unique tag fires one
green bloom — matching the website's notion of a new container, not every
rescan or Enter keystroke.

Keyboard typing to the website is unchanged.
"""

import atexit
import os
import queue
import signal
import socket
import sys
import threading
import time

from rpi_ws281x import PixelStrip, Color

try:
    from gpiozero import PWMLED
except Exception:  # pragma: no cover
    PWMLED = None  # type: ignore[assignment]

# ── LED configuration (same as rfid_led.py) ────────────────
LED_COUNT      = 19
LED_PIN        = 12
LED_FREQ_HZ    = 600000
LED_DMA        = 10
LED_BRIGHTNESS = 255
LED_INVERT     = False
LED_CHANNEL    = 0
# ────────────────────────────────────────────────────────────

# ── Simple PWM LED on GPIO13 (independent of the WS2812 strip) ──
PWM_LED_PIN        = 13
PWM_LED_FREQUENCY  = 10000
PWM_LED_BRIGHTNESS = 1.0
# ────────────────────────────────────────────────────────────

# ── Colours (HEX) ──────────────────────────────────────────
GREEN_HEX = "#00FF00"
WHITE_HEX = "#FFFFFF"
OFF_HEX   = "#000000"
# ────────────────────────────────────────────────────────────

# ── Green bloom (scan acknowledgment) tuning ───────────────
BLOOM_EXPAND_SECONDS = 0.32
BLOOM_HOLD_SECONDS   = 0.50
BLOOM_FADE_SECONDS   = 0.45
BLOOM_FRAME_SECONDS  = 0.02
# ────────────────────────────────────────────────────────────

# ── Colour-lock refresh ─────────────────────────────────────
REFRESH_SECONDS = 0.05
# ────────────────────────────────────────────────────────────

# ── RF / UHF coordination (written by uhf-keyboard-wedge) ───
RF_FLAG_PATH = "/run/rfid-rf-active"
RF_IDLE_WAIT_SECONDS = 0.25
POST_RF_REWRITE_COUNT = 3
POST_RF_REWRITE_GAP = 0.005
# ────────────────────────────────────────────────────────────

# ── Wedge unique-tag event socket (written by uhf-keyboard-wedge) ──
TAG_EVENT_SOCK = "/run/rfid-wedge-tags.sock"
TEST_TAG_SOCK = "/run/cb-test-rfid-tags.sock"
TAG_EVENT_CLEAR = "CLEAR"
# ────────────────────────────────────────────────────────────

# ── Website-confirmed bloom (written by website_bloom_watcher) ──
WEBSITE_BLOOM_FLAG = "/opt/cb_test/ecobin/website_bloom_enabled"
WEBSITE_BLOOM_SOCK = "/run/website-bloom.sock"
BLOOM_PREFIX = "BLOOM:"
# ────────────────────────────────────────────────────────────


def _force_gpio_low(pin: int) -> None:
    """Force `pin` to OUTPUT driving LOW at the SoC pin-mux register level."""
    import subprocess
    for cmd in (
        ["pinctrl", "set", str(pin), "op", "dl"],
        ["raspi-gpio", "set", str(pin), "op", "dl"],
    ):
        try:
            subprocess.run(
                cmd,
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2,
            )
            return
        except Exception:
            continue


def hex_to_color(hex_code: str) -> int:
    r = int(hex_code[1:3], 16)
    g = int(hex_code[3:5], 16)
    b = int(hex_code[5:7], 16)
    return Color(r, g, b)


def rf_is_active() -> bool:
    try:
        with open(RF_FLAG_PATH, "r", encoding="ascii") as fh:
            return fh.read().strip() == "1"
    except OSError:
        return False


def wait_rf_idle(timeout: float = RF_IDLE_WAIT_SECONDS) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not rf_is_active():
            return True
        time.sleep(0.002)
    return not rf_is_active()


def safe_show(strip: PixelStrip) -> bool:
    if rf_is_active():
        return False
    strip.show()
    return True


def push_frame(strip: PixelStrip, color: int, repeats: int = POST_RF_REWRITE_COUNT) -> None:
    for i in range(strip.numPixels()):
        strip.setPixelColor(i, color)
    for _ in range(repeats):
        if not wait_rf_idle():
            continue
        strip.show()
        time.sleep(POST_RF_REWRITE_GAP)


def fill_strip(strip: PixelStrip, color: int) -> None:
    for i in range(strip.numPixels()):
        strip.setPixelColor(i, color)
    safe_show(strip)


def _ease(x: float) -> float:
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    return x * x * (3.0 - 2.0 * x)


def _white_green_blend(level: float) -> int:
    if level <= 0.0:
        return Color(255, 255, 255)
    if level >= 1.0:
        return Color(0, 255, 0)
    rb = int(round(255 * (1.0 - level)))
    return Color(rb, 255, rb)


def green_bloom_over_white(
    strip: PixelStrip,
    stop_event: "threading.Event",
    tag_events: "queue.Queue[float]",
) -> bool:
    n = strip.numPixels()
    if n <= 0:
        return True

    wait_rf_idle()

    center = (n - 1) / 2.0
    max_radius = center

    def _new_tag() -> bool:
        try:
            tag_events.get_nowait()
            return True
        except queue.Empty:
            return False

    while not stop_event.is_set():
        retrigger = False

        start = time.monotonic()
        while True:
            if stop_event.is_set():
                return False
            if _new_tag():
                retrigger = True
                break
            e = (time.monotonic() - start) / BLOOM_EXPAND_SECONDS
            if e >= 1.0:
                break
            radius = _ease(e) * max_radius
            for i in range(n):
                edge = radius - abs(i - center) + 1.0
                level = 0.0 if edge <= 0.0 else (edge if edge < 1.0 else 1.0)
                strip.setPixelColor(i, _white_green_blend(level))
            safe_show(strip)
            time.sleep(BLOOM_FRAME_SECONDS)
        if retrigger:
            continue

        fill_strip(strip, Color(0, 255, 0))
        hold_until = time.monotonic() + BLOOM_HOLD_SECONDS
        next_refresh = time.monotonic() + REFRESH_SECONDS
        while time.monotonic() < hold_until:
            if stop_event.is_set():
                return False
            if _new_tag():
                retrigger = True
                break
            if time.monotonic() >= next_refresh:
                if not rf_is_active():
                    fill_strip(strip, Color(0, 255, 0))
                next_refresh += REFRESH_SECONDS
            time.sleep(BLOOM_FRAME_SECONDS)
        if retrigger:
            continue

        start = time.monotonic()
        while True:
            if stop_event.is_set():
                return False
            if _new_tag():
                retrigger = True
                break
            e = (time.monotonic() - start) / BLOOM_FADE_SECONDS
            if e >= 1.0:
                break
            level = 1.0 - _ease(e)
            fill_strip(strip, _white_green_blend(level))
            time.sleep(BLOOM_FRAME_SECONDS)
        if retrigger:
            continue

        fill_strip(strip, Color(255, 255, 255))
        return True

    return False


def _normalize_epc(raw: str) -> str:
    return "".join(ch for ch in raw.strip().upper() if ch in "0123456789ABCDEF")


def _is_valid_epc(epc: str) -> bool:
    return len(epc) >= 8 and len(epc) % 2 == 0


def website_bloom_enabled() -> bool:
    return os.path.isfile(WEBSITE_BLOOM_FLAG)


def _forward_test_tag(msg: str) -> None:
    if not msg:
        return
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        s.sendto(msg.encode("ascii"), TEST_TAG_SOCK)
        s.close()
    except OSError:
        pass


def _bind_tag_event_socket() -> socket.socket:
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    try:
        if os.path.exists(TAG_EVENT_SOCK):
            os.unlink(TAG_EVENT_SOCK)
    except OSError:
        pass
    sock.bind(TAG_EVENT_SOCK)
    os.chmod(TAG_EVENT_SOCK, 0o666)
    sock.settimeout(1.0)
    return sock


def _bind_website_bloom_socket() -> socket.socket:
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    try:
        if os.path.exists(WEBSITE_BLOOM_SOCK):
            os.unlink(WEBSITE_BLOOM_SOCK)
    except OSError:
        pass
    sock.bind(WEBSITE_BLOOM_SOCK)
    os.chmod(WEBSITE_BLOOM_SOCK, 0o666)
    sock.settimeout(1.0)
    return sock


def main() -> int:
    atexit.register(_force_gpio_low, PWM_LED_PIN)

    pwm_led = None
    if PWMLED is not None:
        try:
            pwm_led = PWMLED(PWM_LED_PIN, frequency=PWM_LED_FREQUENCY)
            pwm_led.value = PWM_LED_BRIGHTNESS
            print(f"[LED-RFID] GPIO{PWM_LED_PIN} PWM LED ON.")
            sys.stdout.flush()
        except Exception as exc:
            print(f"[LED-RFID] WARN: could not init GPIO{PWM_LED_PIN} PWM LED: {exc}")
            pwm_led = None
    else:
        print("[LED-RFID] WARN: gpiozero not available; skipping GPIO13 PWM LED.")

    strip = PixelStrip(
        LED_COUNT, LED_PIN, LED_FREQ_HZ,
        LED_DMA, LED_INVERT, LED_BRIGHTNESS, LED_CHANNEL,
    )
    strip.begin()

    WHITE = hex_to_color(WHITE_HEX)
    OFF   = hex_to_color(OFF_HEX)
    push_frame(strip, WHITE)

    tag_events: "queue.Queue[float]" = queue.Queue()
    stop_event = threading.Event()

    def led_worker() -> None:
        fill_strip(strip, WHITE)
        while not stop_event.is_set():
            try:
                tag_events.get(timeout=REFRESH_SECONDS)
            except queue.Empty:
                if not rf_is_active():
                    fill_strip(strip, WHITE)
                continue
            wait_rf_idle()
            if not green_bloom_over_white(strip, stop_event, tag_events):
                break
            push_frame(strip, WHITE)
        fill_strip(strip, OFF)

    led_thread = threading.Thread(target=led_worker, daemon=True)
    led_thread.start()

    print("[LED-RFID] RF-aware WS2812 updates enabled (pause during UHF TX).")
    sys.stdout.flush()

    unique_count = [0]
    seen_epcs: set[str] = set()

    def tag_event_listener() -> None:
        while not stop_event.is_set():
            sock = None
            try:
                sock = _bind_tag_event_socket()
                print(f"[LED-RFID] Listening for unique tags on {TAG_EVENT_SOCK}")
                sys.stdout.flush()
                while not stop_event.is_set():
                    try:
                        data, _addr = sock.recvfrom(256)
                    except socket.timeout:
                        continue
                    except OSError as exc:
                        print(f"[LED-RFID] Socket read error: {exc}")
                        break

                    msg = data.decode("ascii", errors="ignore").strip().upper()
                    if not msg:
                        continue
                    if msg == TAG_EVENT_CLEAR:
                        seen_epcs.clear()
                        unique_count[0] = 0
                        _forward_test_tag(TAG_EVENT_CLEAR)
                        print("[LED-RFID] Unique-tag session cleared")
                        sys.stdout.flush()
                        continue

                    epc = _normalize_epc(msg)
                    if not _is_valid_epc(epc):
                        continue
                    _forward_test_tag(epc)

                    if epc in seen_epcs:
                        continue

                    seen_epcs.add(epc)
                    unique_count[0] += 1
                    print(f"[LED-RFID] Unique tag: {epc} (#{unique_count[0]})")
                    sys.stdout.flush()
                    tag_events.put(time.time())
            except OSError as exc:
                print(f"[LED-RFID] Socket bind error: {exc} — retrying")
                sys.stdout.flush()
            finally:
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass
            time.sleep(1)

    def website_bloom_listener() -> None:
        while not stop_event.is_set():
            sock = None
            try:
                sock = _bind_website_bloom_socket()
                print(f"[LED-RFID] Listening for website blooms on {WEBSITE_BLOOM_SOCK}")
                sys.stdout.flush()
                while not stop_event.is_set():
                    try:
                        data, _addr = sock.recvfrom(256)
                    except socket.timeout:
                        continue
                    except OSError as exc:
                        print(f"[LED-RFID] Website bloom socket error: {exc}")
                        break

                    msg = data.decode("ascii", errors="ignore").strip()
                    if msg.startswith(BLOOM_PREFIX):
                        print(f"[LED-RFID] Website bloom trigger ({msg})")
                        sys.stdout.flush()
                        tag_events.put(time.time())
            except OSError as exc:
                print(f"[LED-RFID] Website bloom bind error: {exc} — retrying")
                sys.stdout.flush()
            finally:
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass
            time.sleep(1)

    tag_thread = threading.Thread(target=tag_event_listener, daemon=True)
    tag_thread.start()

    def shutdown(*_args) -> None:
        if stop_event.is_set():
            return
        print("\n[LED-RFID] Shutting down...")
        stop_event.set()
        led_thread.join(timeout=2)
        fill_strip(strip, OFF)
        if pwm_led is not None:
            try:
                pwm_led.value = 0.0
                time.sleep(0.05)
            except Exception:
                pass
            try:
                pwm_led.close()
            except Exception:
                pass
        _force_gpio_low(PWM_LED_PIN)
        for sock_path in (TAG_EVENT_SOCK, WEBSITE_BLOOM_SOCK):
            try:
                if os.path.exists(sock_path):
                    os.unlink(sock_path)
            except OSError:
                pass

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    if website_bloom_enabled():
        print("[LED-RFID] Ready — white idle, green bloom on website +1.")
    else:
        print("[LED-RFID] Ready — white idle, green bloom on each unique new tag.")
    sys.stdout.flush()
    try:
        while not stop_event.is_set():
            time.sleep(0.5)
    finally:
        shutdown()

    return 0


if __name__ == "__main__":
    sys.exit(main())
