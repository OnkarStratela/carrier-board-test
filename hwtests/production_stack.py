"""Start/stop production ecobin stack during RFID hardware test."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from typing import Any, Optional

from . import common as C

APP = "/opt/cb_test"
ECOBIN = os.path.join(APP, "ecobin")
ENABLED_FLAG = os.path.join(ECOBIN, "website_bloom_enabled")
VENUE_DIR = "/home/venuenow/runVersion"
READER_CONF_LINK = os.path.join(VENUE_DIR, "reader.conf")
CLEAR_FLAG = os.path.join(VENUE_DIR, "clear-inventory.flag")
WEDGE_SERVICE = "uhf-keyboard-wedge.service"
RFID_LED_SERVICE = "rfid-led.service"
WEBSITE_BLOOM_SERVICE = "website-bloom.service"


def ensure_venuenow_paths() -> None:
    """Wedge binary expects production paths — provide via symlinks only."""
    os.makedirs(VENUE_DIR, exist_ok=True)
    src = os.path.join(APP, "assets", "reader.conf")
    if not os.path.lexists(READER_CONF_LINK):
        try:
            os.symlink(src, READER_CONF_LINK)
        except FileExistsError:
            pass
        except OSError:
            C.run(["ln", "-sf", src, READER_CONF_LINK], timeout=5)


def clear_inventory() -> None:
    ensure_venuenow_paths()
    try:
        with open(CLEAR_FLAG, "w", encoding="utf-8") as fh:
            fh.write("1\n")
    except OSError:
        pass
    time.sleep(0.6)


class ProductionRfidStack:
    """Ecobin in-panel browser + wedge typing + website bloom + LED feedback."""

    def __init__(self, config: dict, gui: Any = None):
        self.config = config
        self.ecobin = config.get("ecobin") or {}
        self.gui = gui
        self._browser_proc: Optional[subprocess.Popen] = None
        self._host = None
        self._sync_after_id: Optional[str] = None
        self._started = False
        self._mounted = False
        self._launching = False

    def start(self) -> None:
        if not self.ecobin.get("enabled", True):
            return
        if self._started:
            return

        ensure_venuenow_paths()
        try:
            open(ENABLED_FLAG, "a").close()
        except OSError:
            pass

        for svc in (WEDGE_SERVICE, RFID_LED_SERVICE, WEBSITE_BLOOM_SERVICE):
            rc, _ = C.run(["systemctl", "is-active", svc], timeout=10)
            if rc != 0:
                C.run(["systemctl", "start", svc], timeout=20)
                time.sleep(0.8)

        self._started = True

    def mount_browser(self, host_widget) -> None:
        """Launch Chromium sized/positioned over the tkinter host frame."""
        if not self._started or self._mounted:
            return

        self._host = host_widget
        sys.path.insert(0, ECOBIN)
        from browser_embed import (
            find_ecobin_window,
            focus_ecobin_window,
            move_window,
            widget_geometry,
        )

        self._embed = (widget_geometry, find_ecobin_window, move_window)
        self._focus = focus_ecobin_window

        def do_mount(attempt: int = 0, last_h: int = -1) -> None:
            if self._mounted or self._launching:
                return
            host_widget.update_idletasks()
            x, y, w, h = widget_geometry(host_widget)
            # The host frame expands over several idle cycles (e.g. 239px ->
            # 485px). There is no window manager to resize Chromium afterward, so
            # wait until the height is stable AND reasonable before launching, or
            # Chromium fills only part of the panel and leaves a black gap.
            if attempt < 50 and (h < 260 or h != last_h):
                if self.gui and hasattr(self.gui, "app"):
                    self.gui.app.root.after(120, lambda: do_mount(attempt + 1, h))
                return

            env = os.environ.copy()
            env.setdefault("DISPLAY", ":0")
            env.setdefault("XAUTHORITY", "/home/pi/.Xauthority")
            env["ECOBIN_BROWSER_X"] = str(x)
            env["ECOBIN_BROWSER_Y"] = str(y)
            env["ECOBIN_BROWSER_WIDTH"] = str(w)
            env["ECOBIN_BROWSER_HEIGHT"] = str(h)

            launch = os.path.join(ECOBIN, "launch_chromium.sh")
            if os.path.isfile(launch):
                self._launching = True
                C.run(["pkill", "-f", "ecobin.novira.tech"], timeout=5)
                time.sleep(0.5)
                self._browser_proc = subprocess.Popen(
                    ["/bin/bash", launch],
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )

            clear_inventory()
            self._mounted = True
            self._launching = False
            self._schedule_focus()
            self._schedule_sync()

        do_mount()

    def _schedule_focus(self, attempt: int = 0) -> None:
        """Chromium maps a moment after launch; retry focusing so wedge keystrokes
        land on the website (needed for green bloom + success sound)."""
        if not self._mounted or getattr(self, "_focus", None) is None:
            return
        try:
            self._focus()
        except Exception:
            pass
        if attempt < 8 and self.gui and hasattr(self.gui, "app"):
            self.gui.app.root.after(700, lambda: self._schedule_focus(attempt + 1))

    def hide_browser(self) -> None:
        """Remove the floating Chromium window once scanning is done so overlay
        dialogs (the pass/fail verdict) are visible. There is no window manager
        to restack Chromium behind tkinter, so it must be closed."""
        if self.gui and hasattr(self.gui, "app") and self._sync_after_id:
            try:
                self.gui.app.root.after_cancel(self._sync_after_id)
            except Exception:
                pass
            self._sync_after_id = None
        if self._browser_proc is not None:
            try:
                self._browser_proc.terminate()
                self._browser_proc.wait(timeout=5)
            except Exception:
                try:
                    self._browser_proc.kill()
                except Exception:
                    pass
            self._browser_proc = None
        C.run(["pkill", "-f", "ecobin.novira.tech"], timeout=5)
        self._host = None
        self._mounted = False

    def _schedule_sync(self) -> None:
        if not self._mounted or self._host is None:
            return
        if self.gui and hasattr(self.gui, "app"):
            self._sync_after_id = self.gui.app.root.after(200, self._sync_position)
        else:
            self._sync_position()

    def _sync_position(self) -> None:
        self._sync_after_id = None
        if not self._mounted or self._host is None:
            return

        widget_geometry, find_ecobin_window, move_window = self._embed
        x, y, w, h = widget_geometry(self._host)
        win_id = find_ecobin_window()
        if win_id:
            move_window(win_id, x, y, w, h)

        self._schedule_sync()

    def stop(self) -> None:
        if not self._started and not self._mounted:
            return

        if self.gui and hasattr(self.gui, "app") and self._sync_after_id:
            try:
                self.gui.app.root.after_cancel(self._sync_after_id)
            except Exception:
                pass
            self._sync_after_id = None

        if self._browser_proc is not None:
            try:
                self._browser_proc.terminate()
                self._browser_proc.wait(timeout=5)
            except Exception:
                try:
                    self._browser_proc.kill()
                except Exception:
                    pass
            self._browser_proc = None
        C.run(["pkill", "-f", "ecobin.novira.tech"], timeout=5)

        for svc in (WEBSITE_BLOOM_SERVICE, RFID_LED_SERVICE):
            C.run(["systemctl", "stop", svc], timeout=15)

        try:
            if os.path.isfile(ENABLED_FLAG):
                os.unlink(ENABLED_FLAG)
        except OSError:
            pass

        self._host = None
        self._mounted = False
        self._started = False


def should_use_production_stack(config: dict) -> bool:
    rfid = config.get("rfid_reader") or {}
    if (rfid.get("backend") or "wedge").lower() != "wedge":
        return False
    return bool((config.get("ecobin") or {}).get("enabled", True))
