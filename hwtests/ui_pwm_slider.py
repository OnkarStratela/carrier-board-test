"""Mobile-style PWM brightness slider for white-light dimming."""

from __future__ import annotations

import os
import tkinter as tk
from tkinter import font as tkfont
from typing import Callable, Optional


def has_display() -> bool:
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def run_brightness_slider(
    set_brightness: Callable[[float], None],
    *,
    pin: int,
    title: str = "PWM Light Test",
    initial_pct: int = 50,
) -> Optional[bool]:
    if not has_display():
        return None

    result: dict[str, Optional[bool]] = {"value": None}

    root = tk.Tk()
    root.title(title)
    root.configure(bg="#1a1a2e")
    root.resizable(False, False)

    win_w, win_h = 480, 320
    sw = root.winfo_screenwidth()
    sh = root.winfo_screenheight()
    root.geometry(f"{win_w}x{win_h}+{(sw - win_w) // 2}+{(sh - win_h) // 2}")

    header = tkfont.Font(family="Segoe UI", size=16, weight="bold")
    body = tkfont.Font(family="Segoe UI", size=11)
    pct_font = tkfont.Font(family="Segoe UI", size=42, weight="bold")

    tk.Label(root, text="Brightness", font=header, fg="#eaeaea", bg="#1a1a2e").pack(pady=(24, 4))
    tk.Label(root, text=f"GPIO{pin} PWM white light", font=body, fg="#888899", bg="#1a1a2e").pack(pady=(0, 8))

    pct_label = tk.Label(root, text=f"{initial_pct}%", font=pct_font, fg="#ffffff", bg="#1a1a2e")
    pct_label.pack(pady=(0, 16))

    slider_frame = tk.Frame(root, bg="#1a1a2e")
    slider_frame.pack(fill="x", padx=40, pady=(0, 8))

    def on_slide(val: str) -> None:
        pct = int(float(val))
        pct_label.config(text=f"{pct}%")
        set_brightness(pct / 100.0)

    slider = tk.Scale(
        slider_frame, from_=0, to=100, orient="horizontal", showvalue=False, length=340,
        sliderlength=28, width=18, bg="#2d2d44", fg="#eaeaea", troughcolor="#3d3d5c",
        activebackground="#6c63ff", highlightthickness=0, command=on_slide,
    )
    slider.set(initial_pct)
    slider.pack(side="left", fill="x", expand=True)

    btn_frame = tk.Frame(root, bg="#1a1a2e")
    btn_frame.pack(pady=(24, 24))

    def finish(ok: bool) -> None:
        result["value"] = ok
        root.quit()
        root.destroy()

    tk.Button(btn_frame, text="  Cancel  ", font=body, bg="#3d3d5c", fg="#cccccc",
              relief="flat", padx=16, pady=8, command=lambda: finish(False)).pack(side="left", padx=8)
    tk.Button(btn_frame, text="  Done — light works  ", font=body, bg="#6c63ff", fg="#ffffff",
              relief="flat", padx=16, pady=8, command=lambda: finish(True)).pack(side="left", padx=8)

    set_brightness(initial_pct / 100.0)
    root.mainloop()
    return result["value"]
