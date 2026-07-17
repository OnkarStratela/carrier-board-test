"""Position Chromium over a tkinter host frame on X11."""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import Optional, Tuple


def widget_geometry(widget) -> Tuple[int, int, int, int]:
    widget.update_idletasks()
    return (
        int(widget.winfo_rootx()),
        int(widget.winfo_rooty()),
        max(120, int(widget.winfo_width())),
        max(120, int(widget.winfo_height())),
    )


def _run(cmd: list[str], timeout: float = 3.0) -> Tuple[int, str]:
    env = os.environ.copy()
    env.setdefault("DISPLAY", ":0")
    env.setdefault("XAUTHORITY", "/home/pi/.Xauthority")
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
        return proc.returncode, (proc.stdout or "").strip()
    except Exception:
        return 1, ""


def find_ecobin_window() -> Optional[str]:
    if shutil.which("wmctrl"):
        rc, out = _run(["wmctrl", "-l"])
        if rc == 0:
            for line in out.splitlines():
                low = line.lower()
                if "ecobin" in low or "kiosk" in low:
                    return line.split()[0]
    if shutil.which("xdotool"):
        for name in ("Kiosk", "ecobin"):
            rc, out = _run(["xdotool", "search", "--name", name])
            if rc == 0 and out:
                return out.splitlines()[0].strip()
    return None


def focus_ecobin_window() -> bool:
    """Give the Chromium (ecobin) window X input focus so the RFID wedge's typed
    EPCs reach the website. There is no window manager to do this automatically."""
    try:
        from Xlib import X, display
    except Exception:
        return False
    try:
        d = display.Display()
        root = d.screen().root
        for w in root.query_tree().children:
            try:
                cls = w.get_wm_class()
            except Exception:
                cls = None
            if cls and "ecobin" in "/".join(cls):
                try:
                    w.set_input_focus(X.RevertToParent, X.CurrentTime)
                    w.configure(stack_mode=X.Above)
                    d.sync()
                    return True
                except Exception:
                    return False
    except Exception:
        return False
    return False


def move_window(win_id: str, x: int, y: int, w: int, h: int) -> bool:
    if shutil.which("wmctrl"):
        rc, _ = _run(["wmctrl", "-i", "-r", win_id, "-e", f"0,{x},{y},{w},{h}"])
        if rc == 0:
            return True
    if shutil.which("xdotool"):
        _run(["xdotool", "windowmove", win_id, str(x), str(y)])
        _run(["xdotool", "windowsize", win_id, str(w), str(h)])
        return True
    return False
