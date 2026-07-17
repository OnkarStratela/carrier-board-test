#!/usr/bin/env python3
"""Watch Ecobin kiosk via Chromium CDP; auto-login + LED bloom on website +1."""
from __future__ import annotations

import json
import os
import socket
import sys
import time
import urllib.error
import urllib.request

try:
    import websocket
except ImportError:
    print("[website-bloom] pip install websocket-client", file=sys.stderr)
    sys.exit(1)

from ecobin_credentials import load_ecobin_credentials

CDP_HOST = "127.0.0.1"
CDP_PORT = 9222
BLOOM_SOCK = "/run/website-bloom.sock"
CLEAR_FLAG = "/home/venuenow/runVersion/clear-inventory.flag"
POLL_SECONDS = 0.03
SUCCESS_SOUND_TOKEN = "FinishBell"

_BLOOM_HOOK_JS = r"""
(() => {
  if (window.__ecobinBloomInstalled) return;
  window.__ecobinBloomInstalled = true;
  window.__ecobinBloomPending = 0;
  window.__ecobinBloomSeq = 0;
  window.__ecobinLastSeenCount = 0;

  const markBloom = () => {
    window.__ecobinBloomSeq = (window.__ecobinBloomSeq || 0) + 1;
    window.__ecobinBloomPending = window.__ecobinBloomSeq;
  };

  const unmute = (el) => {
    if (!el) return;
    try {
      Object.defineProperty(el, "muted", {
        configurable: true,
        get() { return false; },
        set(_) {},
      });
    } catch (_) {
      el.muted = false;
    }
    el.volume = 1;
  };

  try {
    Object.defineProperty(HTMLMediaElement.prototype, "muted", {
      configurable: true,
      get() { return false; },
      set(_) {},
    });
  } catch (_) {}

  document.querySelectorAll('audio,video').forEach(unmute);
  new MutationObserver(() => {
    document.querySelectorAll('audio,video').forEach(unmute);
  }).observe(document.documentElement, { subtree: true, childList: true });

  const origPlay = HTMLMediaElement.prototype.play;
  HTMLMediaElement.prototype.play = function (...args) {
    unmute(this);
    const src = String(this.currentSrc || this.src || "");
    const out = origPlay.apply(this, args);
    if (src.includes("FinishBell") || src.includes("Confirmation")) {
      markBloom();
    }
    return out;
  };

  const tick = () => {
    const el = document.querySelector(
      '[data-testid="count-confirmation-screen"] .ecoBinFlow__countConfirmationValue,' +
      '.ecoBinFlow__countConfirmationValue'
    );
    if (!el) return;
    const n = parseInt(String(el.textContent || "").trim(), 10);
    if (Number.isNaN(n)) return;
    if (n > (window.__ecobinLastSeenCount || 0)) {
      window.__ecobinLastSeenCount = n;
      markBloom();
    }
  };

  const obs = new MutationObserver(tick);
  obs.observe(document.documentElement, {
    subtree: true,
    childList: true,
    characterData: true,
  });
  setInterval(tick, 40);
})();
"""

_READ_PENDING_JS = "window.__ecobinBloomPending || 0"
_RESET_JS = (
    "window.__ecobinBloomPending = 0; window.__ecobinBloomSeq = 0; "
    "window.__ecobinLastSeenCount = 0;"
)
_BLOOM_HOOK_OK_JS = "!!window.__ecobinBloomInstalled"
_LOGGED_IN_JS = "!!document.querySelector('.ecoBinFlow')"
_LOGIN_HOOK_OK_JS = "!!window.__ecobinAutoLoginInstalled"
_LOGIN_ERROR_JS = (
    "window.__ecobinLoginError || "
    "(document.querySelector('.login-error') || {}).textContent || ''"
)


def build_login_hook(device_id: str, serial_number: str) -> str:
    device_json = json.dumps(device_id)
    serial_json = json.dumps(serial_number)
    creds_json = json.dumps({"deviceId": device_id, "serialNumber": serial_number})
    return f"""
(() => {{
  if (window.__ecobinAutoLoginInstalled) return;
  window.__ecobinAutoLoginInstalled = true;
  window.__ecobinAutoLoginDevice = {device_json};
  const DEVICE_ID = {device_json};
  const SERIAL = {serial_json};
  const CREDS = {creds_json};

  const isLoggedIn = () => !!document.querySelector('.ecoBinFlow');
  const isSubmitting = () => {{
    const b = document.querySelector('.login-form input[type=submit]');
    return !!b && (b.disabled || String(b.value || '') === 'Signing in...');
  }};

  const setInput = (el, value) => {{
    const native = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value');
    if (native && native.set) native.set.call(el, value);
    else el.value = value;
    el.dispatchEvent(new Event('input', {{ bubbles: true }}));
    el.dispatchEvent(new Event('change', {{ bubbles: true }}));
  }};

  // Fill the login form and submit. Let the app perform device-login and store
  // its own session (no reload — reloading races the app and loops).
  const tryLogin = () => {{
    if (isLoggedIn() || isSubmitting()) return;
    localStorage.setItem('auth.kioskCredentials', JSON.stringify(CREDS));
    const kiosk = document.getElementById('kiosk-id');
    const serial = document.getElementById('serial-number');
    if (!kiosk || !serial) return;
    setInput(kiosk, DEVICE_ID);
    setInput(serial, SERIAL);
    const btn = document.querySelector('.login-form input[type=submit]');
    if (btn && !btn.disabled) btn.click();
  }};

  setInterval(() => {{ if (!isLoggedIn()) tryLogin(); }}, 2000);
  tryLogin();
}})();
"""


class CdpSession:
    def __init__(self, ws_url: str) -> None:
        self._ws = websocket.create_connection(ws_url, timeout=8)

    def close(self) -> None:
        try:
            self._ws.close()
        except Exception:
            pass

    def call(self, method: str, params: dict | None = None, timeout: float = 8.0) -> dict:
        msg_id = int(time.time() * 1000) % 1_000_000
        self._ws.send(json.dumps({"id": msg_id, "method": method, "params": params or {}}))
        self._ws.settimeout(timeout)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            raw = self._ws.recv()
            data = json.loads(raw)
            if data.get("id") == msg_id:
                if "error" in data:
                    raise RuntimeError(data["error"])
                return data.get("result", {})
        raise TimeoutError(method)

    def evaluate(self, expression: str) -> object:
        result = self.call(
            "Runtime.evaluate",
            {"expression": expression, "returnByValue": True},
        )
        return result.get("result", {}).get("value")


def find_ecobin_target() -> dict | None:
    url = f"http://{CDP_HOST}:{CDP_PORT}/json/list"
    with urllib.request.urlopen(url, timeout=3) as resp:
        tabs = json.load(resp)
    for tab in tabs:
        if tab.get("type") == "page" and "ecobin.novira.tech" in tab.get("url", ""):
            return tab
    for tab in tabs:
        if tab.get("type") == "page":
            return tab
    return None


def send_bloom(seq: int) -> None:
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    try:
        sock.sendto(f"BLOOM:{seq}".encode("ascii"), BLOOM_SOCK)
    except OSError as exc:
        print(f"[website-bloom] bloom send failed: {exc}", flush=True)
    finally:
        sock.close()


def ensure_bloom_hook(cdp: CdpSession) -> None:
    try:
        cdp.call("Page.addScriptToEvaluateOnNewDocument", {"source": _BLOOM_HOOK_JS})
    except Exception:
        pass
    if not cdp.evaluate(_BLOOM_HOOK_OK_JS):
        cdp.evaluate(_BLOOM_HOOK_JS)
        print("[website-bloom] injected detection hook", flush=True)


def ensure_login_hook(cdp: CdpSession, credentials: tuple[str, str]) -> None:
    device_id, serial_number = credentials
    hook = build_login_hook(device_id, serial_number)
    try:
        cdp.call("Page.addScriptToEvaluateOnNewDocument", {"source": hook})
    except Exception:
        pass
    installed_for = str(cdp.evaluate("window.__ecobinAutoLoginDevice || ''") or "")
    if installed_for and installed_for != device_id:
        print("[website-bloom] stale login hook, reloading page", flush=True)
        cdp.evaluate(
            "window.__ecobinAutoLoginInstalled = false; "
            "window.__ecobinAutoLoginDevice = ''"
        )
        cdp.evaluate("location.reload()")
        return
    if not cdp.evaluate(_LOGIN_HOOK_OK_JS):
        cdp.evaluate(hook)
        print(
            f"[website-bloom] injected auto-login for {device_id} / {serial_number}",
            flush=True,
        )


def main() -> int:
    credentials = load_ecobin_credentials()
    if credentials:
        print(
            f"[website-bloom] auto-login enabled: {credentials[0]} / {credentials[1]}",
            flush=True,
        )
    else:
        print("[website-bloom] auto-login disabled", flush=True)

    print("[website-bloom] starting (CDP + login + bloom)", flush=True)
    last_sent = 0
    last_hook_check = 0.0
    last_login_check = 0.0
    logged_in_announced = False
    last_login_error = ""
    cdp: CdpSession | None = None

    while True:
        try:
            if cdp is None:
                tab = find_ecobin_target()
                if not tab:
                    print("[website-bloom] waiting for Chromium page...", flush=True)
                    time.sleep(2)
                    continue
                ws_url = tab.get("webSocketDebuggerUrl")
                if not ws_url:
                    time.sleep(2)
                    continue
                cdp = CdpSession(ws_url)
                cdp.call("Runtime.enable")
                cdp.call("Page.enable")
                if credentials:
                    ensure_login_hook(cdp, credentials)
                ensure_bloom_hook(cdp)
                cdp.evaluate(
                    "document.querySelectorAll('audio,video').forEach("
                    "e=>{e.muted=false;e.volume=1})"
                )
                print(f"[website-bloom] attached to {tab.get('url', '?')}", flush=True)
                last_sent = 0
                logged_in_announced = False
                last_login_error = ""

            if os.path.exists(CLEAR_FLAG):
                cdp.evaluate(_RESET_JS)
                last_sent = 0
                try:
                    os.unlink(CLEAR_FLAG)
                except OSError:
                    pass
                print("[website-bloom] session reset", flush=True)

            if credentials and time.monotonic() - last_login_check > 1.0:
                if cdp.evaluate(_LOGGED_IN_JS):
                    if not logged_in_announced:
                        print("[website-bloom] kiosk logged in", flush=True)
                        logged_in_announced = True
                else:
                    ensure_login_hook(cdp, credentials)
                    logged_in_announced = False
                    err = str(cdp.evaluate(_LOGIN_ERROR_JS) or "").strip()
                    if err and err != last_login_error:
                        print(f"[website-bloom] login failed: {err}", flush=True)
                        last_login_error = err
                last_login_check = time.monotonic()

            if time.monotonic() - last_hook_check > 5.0:
                if not cdp.evaluate(_BLOOM_HOOK_OK_JS):
                    ensure_bloom_hook(cdp)
                if credentials and not cdp.evaluate(_LOGIN_HOOK_OK_JS):
                    ensure_login_hook(cdp, credentials)
                last_hook_check = time.monotonic()

            pending = cdp.evaluate(_READ_PENDING_JS)
            try:
                seq = int(pending or 0)
            except (TypeError, ValueError):
                seq = 0

            if seq > last_sent:
                send_bloom(seq)
                cdp.evaluate("window.__ecobinBloomPending = 0")
                print(f"[website-bloom] bloom trigger (seq={seq})", flush=True)
                last_sent = seq

            time.sleep(POLL_SECONDS)

        except (urllib.error.URLError, ConnectionRefusedError, OSError, TimeoutError) as exc:
            print(f"[website-bloom] CDP reconnect: {exc}", flush=True)
            if cdp is not None:
                cdp.close()
            cdp = None
            time.sleep(2)
        except Exception as exc:
            print(f"[website-bloom] error: {exc}", flush=True)
            if cdp is not None:
                cdp.close()
            cdp = None
            time.sleep(2)


if __name__ == "__main__":
    sys.exit(main())
