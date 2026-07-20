#!/usr/bin/env python3
"""Bin Carrier-Board Test Suite — sequential hardware QA GUI.

Run on the Pi with display:
    sudo python3 cb_test_gui.py
    sudo ./launch_gui.sh
"""

from __future__ import annotations

import json
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import font as tkfont
from tkinter import messagebox, ttk
from typing import Callable, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from hwtests import common as C
from hwtests.registry import REGISTRY, REGISTRY_BY_KEY, OPERATOR_TESTS
from hwtests.results_reporter import ResultsReporter, overall_from_counts
from hwtests.runner import Ctx, run_suite, summarize_counts, write_report

BG = "#0f1117"
BG2 = "#1a1d27"
BG3 = "#252836"
ACCENT = "#6c63ff"
ACCENT2 = "#4ade80"
TEXT = "#eaeaea"
MUTED = "#888899"
BORDER = "#2d3142"

STATUS_COLORS = {
    "pending": MUTED,
    C.PASS: ACCENT2,
    C.WARN: "#fbbf24",
    C.FAIL: "#f87171",
    C.SKIP: "#64748b",
    "running": ACCENT,
}


class GuiBridge:
    def __init__(self, app: "CbTestApp"):
        self.app = app
        self._confirm_result: Optional[bool] = None
        self._confirm_event = threading.Event()
        self._overlay_event = threading.Event()

    def log(self, level: str, msg: str) -> None:
        self.app.post_log(level, msg)

    def confirm(self, question: str) -> Optional[bool]:
        self.app.post_confirm(question)
        self._confirm_event.clear()
        self._confirm_event.wait()
        return self._confirm_result

    def signal_confirm(self, value: bool) -> None:
        self._confirm_result = value
        self._confirm_event.set()

    def prompt_wait(self, message: str) -> None:
        self.app.post_log("info", message)

    def show_info_popup(self, title: str, lines: List[str]) -> bool:
        result: dict = {"ok": False}
        done = threading.Event()

        def work():
            result["ok"] = self.app.show_info_dialog(title, lines)
            done.set()

        self.app.root.after(0, work)
        done.wait()
        return result["ok"]

    def run_pwm_slider(self, pin: int, set_brightness, initial_pct: int = 50) -> Optional[bool]:
        result: dict = {"value": None}
        done = threading.Event()

        def work():
            result["value"] = self.app.show_pwm_panel(pin, set_brightness, initial_pct)
            done.set()

        self.app.root.after(0, work)
        done.wait()
        return result["value"]

    def run_rfid_scan(self, reader, min_tags: int, simulate: bool, stack=None) -> Optional[bool]:
        result: dict = {"value": None}
        done = threading.Event()

        def work():
            result["value"] = self.app.show_rfid_panel(reader, min_tags, simulate, stack=stack)
            done.set()

        self.app.root.after(0, work)
        done.wait()
        return result["value"]

    def run_fan_stress_panel(self, controller, read_state: Callable) -> Optional[bool]:
        result: dict = {"value": None}
        done = threading.Event()

        def work():
            result["value"] = self.app.show_fan_panel(controller, read_state)
            done.set()

        self.app.root.after(0, work)
        done.wait()
        return result["value"]

    def run_camera_preview(self, cfg: dict, white_cfg: Optional[dict] = None) -> Optional[bool]:
        result: dict = {"value": None}
        done = threading.Event()

        def work():
            result["value"] = self.app.show_camera_panel(cfg, white_cfg)
            done.set()

        self.app.root.after(0, work)
        done.wait()
        return result["value"]

    def run_usb_monitor(self, baseline: List[str], expected_ports: int, poll_ms: int) -> Optional[bool]:
        result: dict = {"value": None}
        done = threading.Event()

        def work():
            result["value"] = self.app.show_usb_panel(baseline, expected_ports, poll_ms)
            done.set()

        self.app.root.after(0, work)
        done.wait()
        return result["value"]


class CbTestApp:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Bin Carrier-Board Test")
        self.root.configure(bg=BG)

        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        self._compact = sh <= 650
        w, h = min(1100, sw), min(580 if self._compact else 760, sh)
        self.root.minsize(min(800, sw), min(520, sh))
        self.root.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 2}")

        self.config_path = os.path.join(HERE, "config.json")
        self.config = self._load_config()
        self.results_dir = os.path.join(HERE, self.config.get("general", {}).get("results_dir", "results"))
        os.makedirs(self.results_dir, exist_ok=True)

        try:
            from hwtests.t_fan import ensure_fan_thermal
            ensure_fan_thermal(self.config)
        except Exception:
            pass

        self.bridge = GuiBridge(self)
        self.log_queue: queue.Queue = queue.Queue()
        self.test_status: Dict[str, str] = {k: "pending" for k, _, _ in REGISTRY}
        self._running = False
        self._stop = False
        self._ctx: Optional[Ctx] = None
        self._reporter: Optional[ResultsReporter] = None
        self._run_identity_snapshot: Optional[tuple[str, str, str]] = None
        self._var_guard_pause = False

        rep_cfg = self.config.get("results_reporting") or {}
        eco = self.config.get("ecobin") or {}
        from hwtests.pi_sid_map import read_pi_serial

        self._pi_id = read_pi_serial()
        self._sid_var = tk.StringVar(value=self._pi_id)
        self._nid_var = tk.StringVar(value=eco.get("ecobin_id", ""))
        self._serial_var = tk.StringVar(value=str(eco.get("serial_number", "")))
        self._sync_var = tk.StringVar(value="")

        self._fonts = {
            "title": tkfont.Font(family="Segoe UI", size=17, weight="bold"),
            "heading": tkfont.Font(family="Segoe UI", size=12, weight="bold"),
            "body": tkfont.Font(family="Segoe UI", size=10),
            "mono": tkfont.Font(family="Consolas", size=10),
        }

        self._build_ui()
        self._poll_log_queue()
        self._reporter = ResultsReporter(self.config, log=self._append_log)
        self._refresh_header()
        self.root.after(2000, self._poll_sync_status)

    def _load_config(self) -> dict:
        try:
            with open(self.config_path) as fh:
                return json.load(fh)
        except (OSError, json.JSONDecodeError):
            return {}

    @staticmethod
    def _looks_like_wedge_epc(value: str) -> bool:
        """RFID wedge types long hex EPC strings — not valid bench identity fields."""
        s = value.strip().upper()
        if len(s) < 12:
            return False
        if not all(ch in "0123456789ABCDEF" for ch in s):
            return False
        return len(s) >= 16 or (len(s) >= 12 and s.isdigit() is False)

    def _set_var_safe(self, var: tk.StringVar, value: str) -> None:
        self._var_guard_pause = True
        try:
            var.set(value)
        finally:
            self._var_guard_pause = False

    def _release_identity_focus(self) -> None:
        """Keep RFID wedge keystrokes out of identity fields unless operator is editing."""
        self._lock_identity_entries()
        try:
            self.root.focus_set()
        except tk.TclError:
            pass

    def _lock_identity_entries(self) -> None:
        for entry in getattr(self, "_identity_entries", ()):
            entry._wedge_editing = False
            entry.config(state="readonly", takefocus=0)

    def _restore_identity_display(self, sid: str, nid: str, serial: str) -> None:
        self._set_var_safe(self._sid_var, sid)
        self._set_var_safe(self._nid_var, nid)
        self._set_var_safe(self._serial_var, serial)
        self._release_identity_focus()

    def _on_identity_var_write(self, field: str) -> None:
        if self._var_guard_pause:
            return
        entry = self._entry_by_field.get(field)
        if entry is not None and entry._wedge_editing and not self._running:
            return
        var = {"sid": self._sid_var, "nid": self._nid_var, "serial": self._serial_var}[field]
        current = var.get()
        if self._run_identity_snapshot and self._running:
            good = self._run_identity_snapshot[{"sid": 0, "nid": 1, "serial": 2}[field]]
            if current != good:
                self.root.after_idle(lambda v=var, g=good: self._set_var_safe(v, g))
            return

    def _make_identity_entry(self, parent: tk.Widget, textvariable: tk.StringVar, width: int, field: str) -> tk.Entry:
        entry = tk.Entry(
            parent,
            textvariable=textvariable,
            font=self._fonts["body"],
            width=width,
            bg=BG3,
            fg=TEXT,
            readonlybackground=BG3,
            disabledbackground=BG3,
            insertbackground=TEXT,
            relief="flat",
            highlightthickness=0,
            bd=0,
            state="readonly",
            takefocus=0,
        )
        entry._wedge_editing = False  # type: ignore[attr-defined]

        def block_wedge_keys(_event=None, w: tk.Entry = entry) -> str:
            if self._running or not w._wedge_editing:  # type: ignore[attr-defined]
                return "break"
            return ""

        def begin_edit(_event=None, w: tk.Entry = entry) -> str:
            if self._running:
                self._release_identity_focus()
                return "break"
            w._wedge_editing = True  # type: ignore[attr-defined]
            w.config(state="normal", takefocus=1)
            w.focus_set()
            return ""

        def end_edit(_event=None, w: tk.Entry = entry) -> None:
            if not w._wedge_editing:  # type: ignore[attr-defined]
                return
            w._wedge_editing = False  # type: ignore[attr-defined]
            w.config(state="readonly", takefocus=0)
            self.root.after(0, self._release_identity_focus)

        entry.bind("<Button-1>", begin_edit)
        entry.bind("<FocusOut>", end_edit)
        for seq in ("<Key>", "<KeyPress>", "<KeyRelease>"):
            entry.bind(seq, block_wedge_keys, add="+")
        return entry

    def _build_ui(self):
        pad = 4 if self._compact else 12
        hdr_h = 44 if self._compact else 64
        left_w = 300 if self._compact else 340
        btn_pady = 6 if self._compact else 10

        header = tk.Frame(self.root, bg=BG2, height=hdr_h)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(header, text="Bin Carrier-Board Test", font=self._fonts["title"],
                 fg=TEXT, bg=BG2).pack(side="left", padx=16, pady=(8 if self._compact else 14))

        id_frame = tk.Frame(self.root, bg=BG3)
        id_frame.pack(fill="x")
        self._identity_entries: List[tk.Entry] = []
        self._entry_by_field: Dict[str, tk.Entry] = {}
        tk.Label(id_frame, text="PI-ID", font=self._fonts["body"], fg=MUTED, bg=BG3).pack(
            side="left", padx=(12, 4), pady=6)
        sid_entry = self._make_identity_entry(id_frame, self._sid_var, 18, "sid")
        sid_entry.pack(side="left", padx=(0, 12))
        self._identity_entries.append(sid_entry)
        self._entry_by_field["sid"] = sid_entry
        tk.Label(id_frame, text="NID", font=self._fonts["body"], fg=MUTED, bg=BG3).pack(
            side="left", padx=(0, 4))
        nid_entry = self._make_identity_entry(id_frame, self._nid_var, 22, "nid")
        nid_entry.pack(side="left", padx=(0, 12))
        self._identity_entries.append(nid_entry)
        self._entry_by_field["nid"] = nid_entry
        tk.Label(id_frame, text="Serial", font=self._fonts["body"], fg=MUTED, bg=BG3).pack(
            side="left", padx=(0, 4))
        serial_entry = self._make_identity_entry(id_frame, self._serial_var, 8, "serial")
        serial_entry.pack(side="left", padx=(0, 12))
        self._identity_entries.append(serial_entry)
        self._entry_by_field["serial"] = serial_entry
        for field, var in (("sid", self._sid_var), ("nid", self._nid_var), ("serial", self._serial_var)):
            var.trace_add("write", lambda *_a, f=field: self._on_identity_var_write(f))
        tk.Label(id_frame, textvariable=self._sync_var, font=self._fonts["body"],
                 fg=ACCENT2, bg=BG3).pack(side="right", padx=12)

        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True)

        # Left: test list
        left = tk.Frame(body, bg=BG2, width=left_w)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)

        tk.Label(left, text="TESTS (in order)", font=self._fonts["body"], fg=MUTED, bg=BG2).pack(
            anchor="w", padx=16, pady=(10 if self._compact else 14, 4),
        )

        self.test_rows: Dict[str, dict] = {}
        for key, label, _ in REGISTRY:
            row = tk.Frame(left, bg=BG2)
            row.pack(fill="x", padx=10, pady=2)
            icon = tk.Label(row, text="○", font=self._fonts["body"], fg=MUTED, bg=BG2, width=2)
            icon.pack(side="left")
            lbl = tk.Label(row, text=label, font=self._fonts["body"], fg=TEXT, bg=BG2, anchor="w")
            lbl.pack(side="left", fill="x", expand=True)
            st = tk.Label(row, text="", font=self._fonts["body"], fg=MUTED, bg=BG2, width=6)
            st.pack(side="right", padx=(0, 4))
            btn = tk.Button(
                row, text="Run", font=self._fonts["body"], fg=TEXT, bg=BG3,
                activebackground=ACCENT, relief="flat", padx=8, pady=2,
                command=lambda k=key: self.run_single(k),
            )
            btn.pack(side="right", padx=2)
            self.test_rows[key] = {"icon": icon, "status": st, "btn": btn}

        tk.Frame(left, bg=BORDER, height=1).pack(fill="x", padx=12, pady=(6 if self._compact else 10))
        tk.Button(left, text="▶  Run All (sequential)", font=self._fonts["body"], fg="#fff", bg=ACCENT,
                  relief="flat", padx=12, pady=(8 if self._compact else 10), command=self.run_all).pack(
            fill="x", padx=16, pady=(2 if self._compact else 4))
        tk.Button(left, text="⏹  Stop", font=self._fonts["body"], fg=TEXT, bg=BG3,
                  relief="flat", padx=12, pady=(6 if self._compact else 8), command=self.stop_tests).pack(
            fill="x", padx=16, pady=(2 if self._compact else 4))
        tk.Button(left, text="↺  Reset", font=self._fonts["body"], fg=TEXT, bg=BG3,
                  relief="flat", padx=12, pady=(6 if self._compact else 8), command=self.reset_tests).pack(
            fill="x", padx=16, pady=(2 if self._compact else 4))

        # Right: log + interactive tabs
        right = tk.Frame(body, bg=BG)
        right.pack(side="left", fill="both", expand=True, padx=pad, pady=pad)

        self.notebook = ttk.Notebook(right)
        self.notebook.pack(fill="both", expand=True)
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TNotebook", background=BG, borderwidth=0)
        style.configure("TNotebook.Tab", background=BG3, foreground=TEXT,
                        padding=([8, 3] if self._compact else [10, 5]))
        style.map("TNotebook.Tab", background=[("selected", ACCENT)])

        log_tab = tk.Frame(self.notebook, bg=BG2)
        self.notebook.add(log_tab, text="  Log  ")
        log_frame = tk.Frame(log_tab, bg=BG2)
        log_frame.pack(fill="both", expand=True, padx=6, pady=6)
        log_scroll = tk.Scrollbar(log_frame, bg=BG3, troughcolor=BG2, activebackground=ACCENT)
        log_scroll.pack(side="right", fill="y")
        self.log_text = tk.Text(
            log_frame, font=self._fonts["mono"], bg="#0d0f14", fg=TEXT,
            relief="flat", wrap="word", padx=10, pady=10,
            yscrollcommand=log_scroll.set,
        )
        self.log_text.pack(side="left", fill="both", expand=True)
        log_scroll.config(command=self.log_text.yview)
        self.log_text.bind("<MouseWheel>", self._on_log_wheel)
        self.log_text.bind("<Button-4>", lambda _e: self.log_text.yview_scroll(-3, "units"))
        self.log_text.bind("<Button-5>", lambda _e: self.log_text.yview_scroll(3, "units"))
        for tag, color in (("ok", ACCENT2), ("warn", "#fbbf24"), ("fail", "#f87171"),
                           ("info", MUTED), ("head", ACCENT)):
            self.log_text.tag_config(tag, foreground=color)

        self.overlay_tab = tk.Frame(self.notebook, bg=BG2)
        self.notebook.add(self.overlay_tab, text="  Interactive  ")
        self.overlay_frame = tk.Frame(self.overlay_tab, bg=BG2)
        self.overlay_frame.pack(fill="both", expand=True)

        confirm_tab = tk.Frame(self.notebook, bg=BG2)
        self.notebook.add(confirm_tab, text="  Confirm  ")
        self.lbl_confirm_q = tk.Label(confirm_tab, text="", font=self._fonts["heading"],
                                      fg=TEXT, bg=BG2, wraplength=640, justify="left")
        self.lbl_confirm_q.pack(pady=(20 if self._compact else 36), padx=20)
        cf = tk.Frame(confirm_tab, bg=BG2)
        cf.pack(pady=btn_pady)
        tk.Button(cf, text="  Yes  ", font=self._fonts["body"], bg=ACCENT2, fg="#000", relief="flat",
                  padx=18, pady=10, command=lambda: self._on_confirm(True)).pack(side="left", padx=6)
        tk.Button(cf, text="  No  ", font=self._fonts["body"], bg="#f87171", fg="#fff", relief="flat",
                  padx=18, pady=10, command=lambda: self._on_confirm(False)).pack(side="left", padx=6)

        self.root.after(100, self._release_identity_focus)

    def _on_confirm(self, value: bool):
        self.bridge.signal_confirm(value)
        self.notebook.select(0)

    def _on_log_wheel(self, event):
        self.log_text.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _refresh_header(self):
        if self._reporter and self.config.get("results_reporting", {}).get("enabled"):
            self._sync_var.set(f"Sync: {self._reporter.status}")
        else:
            self._sync_var.set("")

    def _poll_sync_status(self):
        self._refresh_header()
        self.root.after(2000, self._poll_sync_status)

    def _identity(self) -> tuple[str, str, str]:
        if self._run_identity_snapshot and self._running:
            return self._run_identity_snapshot
        sid = self._sid_var.get().strip() or self._pi_id
        return sid, self._nid_var.get().strip(), self._serial_var.get().strip()

    def _run_saved_message(self, sid: str) -> str:
        if sid.strip().lower() == "prototype":
            return 'Test run "demo" saved online.'
        return f"Test run on {sid.strip()} saved online."

    def _ask_run_saved_confirm(self, sid: str) -> bool:
        result = {"keep": True}
        msg = self._run_saved_message(sid)
        dlg = tk.Toplevel(self.root)
        dlg.title("Test run saved")
        dlg.configure(bg=BG2)
        dlg.transient(self.root)
        dlg.grab_set()
        dlg.resizable(False, False)
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        w, h = 420, 160
        dlg.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 2}")
        tk.Label(dlg, text=msg, font=self._fonts["heading"], fg=TEXT, bg=BG2,
                 wraplength=380, justify="center").pack(pady=(28, 16), padx=20)
        row = tk.Frame(dlg, bg=BG2)
        row.pack(pady=(0, 20))

        def keep():
            result["keep"] = True
            dlg.destroy()

        def discard():
            result["keep"] = False
            dlg.destroy()

        tk.Button(row, text="Confirm", font=self._fonts["body"], bg=ACCENT2, fg="#000",
                  relief="flat", padx=18, pady=8, command=keep).pack(side="left", padx=8)
        tk.Button(row, text="Don't save", font=self._fonts["body"], bg=BG3, fg=TEXT,
                  relief="flat", padx=18, pady=8, command=discard).pack(side="left", padx=8)
        dlg.protocol("WM_DELETE_WINDOW", keep)
        dlg.wait_window()
        return result["keep"]

    def _begin_results_run(self) -> bool:
        rep_cfg = self.config.get("results_reporting") or {}
        if not rep_cfg.get("enabled"):
            return True
        sid, nid, serial = self._identity()
        if not sid:
            messagebox.showerror("PI-ID required", "Pi serial number could not be read.")
            return False
        if not nid or not serial:
            messagebox.showerror(
                "Novira ID required",
                "Enter NID and Ecobin serial (from website login) before running tests.",
            )
            return False
        if self._reporter:
            self._reporter.bind_identity(sid, nid, serial)
            self._reporter.start_run()
            self._refresh_header()
        self._run_identity_snapshot = (sid, nid, serial)
        self.root.after(0, self._release_identity_focus)
        return True

    def _can_run(self, key: str) -> bool:
        if not self.config.get("general", {}).get("sequential", True):
            return True
        keys = [k for k, _, _ in REGISTRY]
        idx = keys.index(key)
        for prior in keys[:idx]:
            st = self.test_status.get(prior, "pending")
            if st not in (C.PASS, C.WARN, C.SKIP):
                return False
        return True

    def _update_test_status(self, key: str, status: str):
        self.test_status[key] = status
        row = self.test_rows.get(key)
        if not row:
            return
        icons = {"pending": "○", C.PASS: "✓", C.WARN: "!", C.FAIL: "✗", C.SKIP: "–", "running": "◉"}
        row["icon"].config(text=icons.get(status, "○"), fg=STATUS_COLORS.get(status, MUTED))
        row["status"].config(text="" if status == "pending" else status,
                             fg=STATUS_COLORS.get(status, MUTED))
        # Enable/disable Run buttons for sequential mode
        for k, r in self.test_rows.items():
            enabled = not self._running and self._can_run(k)
            r["btn"].config(state="normal" if enabled else "disabled")

    def _append_log(self, level: str, msg: str):
        tag = level if level in ("ok", "warn", "fail", "info", "head") else "info"
        self.log_text.insert("end", msg + "\n", tag)
        self.log_text.see("end")

    def post_log(self, level: str, msg: str):
        self.log_queue.put((level, msg))

    def post_confirm(self, question: str):
        self.log_queue.put(("__confirm__", question))

    def _poll_log_queue(self):
        try:
            while True:
                level, msg = self.log_queue.get_nowait()
                if level == "__confirm__":
                    self.lbl_confirm_q.config(text=msg)
                    self.notebook.select(2)
                else:
                    self._append_log(level, msg)
        except queue.Empty:
            pass
        self.root.after(100, self._poll_log_queue)

    def _clear_overlay(self):
        for w in self.overlay_frame.winfo_children():
            w.destroy()

    def show_info_dialog(self, title: str, lines: List[str]) -> bool:
        dlg = tk.Toplevel(self.root)
        dlg.title(title)
        dlg.configure(bg=BG2)
        dlg.transient(self.root)
        dlg.grab_set()
        sw, sh = dlg.winfo_screenwidth(), dlg.winfo_screenheight()
        dlg.geometry(f"480x{min(400, 80 + len(lines) * 22)}+{(sw - 480) // 2}+{(sh - 300) // 2}")
        result = {"ok": False}

        tk.Label(dlg, text=title, font=self._fonts["heading"], fg=TEXT, bg=BG2).pack(pady=(16, 8))
        txt = tk.Text(dlg, font=self._fonts["mono"], bg=BG3, fg=TEXT, height=min(14, len(lines) + 1),
                      relief="flat", wrap="word", padx=12, pady=8)
        txt.pack(fill="both", expand=True, padx=16, pady=4)
        for line in lines:
            txt.insert("end", line + "\n")
        txt.config(state="disabled")

        def ok():
            result["ok"] = True
            dlg.destroy()

        tk.Button(dlg, text="  OK  ", font=self._fonts["body"], bg=ACCENT, fg="#fff", relief="flat",
                  padx=24, pady=8, command=ok).pack(pady=12)
        dlg.wait_window()
        return result["ok"]

    def show_pwm_panel(self, pin: int, set_brightness, initial_pct: int) -> Optional[bool]:
        self.notebook.select(1)
        self._clear_overlay()
        result: dict = {"ok": None}
        done_var = tk.BooleanVar(self.root, value=False)
        gates = self.config.get("camera_gates", {})
        min_span = int(gates.get("min_slider_span_pct", 40))
        bright = {"min": initial_pct, "max": initial_pct, "ok_writes": 0}

        def finish(ok: bool):
            if ok:
                span = bright["max"] - bright["min"]
                passed = bright["ok_writes"] > 0 and span >= min_span
                result["ok"] = passed
                if not passed:
                    self._append_log(
                        "fail",
                        f"White light gate failed — slider span {span}% "
                        f"(need ≥{min_span}%) and {bright['ok_writes']} PWM write(s)",
                    )
            else:
                result["ok"] = False
            done_var.set(True)

        bf = tk.Frame(self.overlay_frame, bg=BG2)
        bf.pack(side="bottom", fill="x", pady=(4, 8))
        tk.Button(bf, text="Cancel", font=self._fonts["body"], bg=BG3, fg=TEXT, relief="flat",
                  command=lambda: finish(False)).pack(side="left", padx=6)
        tk.Button(bf, text="Continue", font=self._fonts["body"], bg=ACCENT, fg="#fff",
                  relief="flat", command=lambda: finish(True)).pack(side="left", padx=6)

        tk.Label(self.overlay_frame, text="White Light Brightness", font=self._fonts["heading"],
                 fg=TEXT, bg=BG2).pack(pady=(12 if self._compact else 20, 4))
        tk.Label(self.overlay_frame, text=f"GPIO{pin} — drag slider low→high to verify dimming",
                 font=self._fonts["body"], fg=MUTED, bg=BG2).pack(pady=(0, 8))
        pct_lbl = tk.Label(self.overlay_frame, text=f"{initial_pct}%", font=self._fonts["title"], fg=TEXT, bg=BG2)
        pct_lbl.pack(pady=8)

        def on_slide(val):
            pct = int(float(val))
            pct_lbl.config(text=f"{pct}%")
            bright["min"] = min(bright["min"], pct)
            bright["max"] = max(bright["max"], pct)
            try:
                set_brightness(pct / 100.0)
                bright["ok_writes"] += 1
            except Exception:
                pass

        scale = tk.Scale(self.overlay_frame, from_=0, to=100, orient="horizontal",
                         length=(380 if self._compact else 460),
                         bg=BG3, fg=TEXT, troughcolor=BG, activebackground=ACCENT,
                         highlightthickness=0, command=on_slide)
        scale.set(initial_pct)
        scale.pack(pady=8)
        on_slide(str(initial_pct))

        self.root.update_idletasks()
        self.root.wait_variable(done_var)
        self._clear_overlay()
        self.notebook.select(0)
        return result["ok"]

    def enter_rfid_split_layout(self) -> None:
        """Right-side panel during RFID test; ecobin website uses the left pane."""
        self._rfid_saved_geom = self.root.geometry()
        self._rfid_saved_full = bool(self.root.attributes("-fullscreen"))
        self.root.attributes("-fullscreen", False)
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        panel_w = int((self.config.get("ecobin") or {}).get("test_panel_width", 400))
        self.root.geometry(f"{panel_w}x{sh}+{max(0, sw - panel_w)}+0")
        self.root.update_idletasks()

    def exit_rfid_split_layout(self) -> None:
        if getattr(self, "_rfid_saved_geom", None):
            self.root.geometry(self._rfid_saved_geom)
        if getattr(self, "_rfid_saved_full", False):
            self.root.attributes("-fullscreen", True)
        self.root.update_idletasks()

    def show_rfid_panel(self, reader, min_tags: int, simulate: bool, stack=None) -> Optional[bool]:
        from hwtests.rfid_scanner import SimulateRfidReader

        self._lock_identity_entries()
        self.root.focus_set()
        self.notebook.select(1)
        self._clear_overlay()
        result: dict = {"ok": None}
        done_var = tk.BooleanVar(self.root, value=False)
        seen: set = set()
        use_ecobin = stack is not None and bool((self.config.get("ecobin") or {}).get("enabled"))
        # Keep the ecobin browser box as tall as possible on the small panel.
        lb_h = (2 if self._compact else 3) if use_ecobin else (3 if self._compact else 4)
        vpad = (8, 2) if self._compact else (16, 4)

        def finish(ok: bool):
            if ok:
                result["ok"] = len(seen) >= min_tags
            else:
                result["ok"] = False
            done_var.set(True)

        bf = tk.Frame(self.overlay_frame, bg=BG2)
        bf.pack(side="bottom", fill="x", pady=(4, 6))
        if simulate:
            tk.Button(bf, text="Simulate Tag", font=self._fonts["body"], bg=BG3, fg=TEXT, relief="flat",
                      command=lambda: (
                          reader.inject_tag() if isinstance(reader, SimulateRfidReader) else None
                      )).pack(side="left", padx=4)
        tk.Button(bf, text="Cancel", font=self._fonts["body"], bg=BG3, fg=TEXT, relief="flat",
                  command=lambda: finish(False)).pack(side="left", padx=6)
        tk.Button(bf, text="Continue", font=self._fonts["body"], bg=ACCENT, fg="#fff", relief="flat",
                  command=lambda: finish(True)).pack(side="left", padx=6)

        status_var = tk.StringVar(value="Scanning…")
        tk.Label(self.overlay_frame, textvariable=status_var, font=self._fonts["body"],
                 fg=MUTED, bg=BG2).pack(side="bottom", pady=(0, 4))

        tag_frame = tk.Frame(self.overlay_frame, bg=BG2)
        tag_frame.pack(side="bottom", fill="x", padx=24 if self._compact else 40, pady=(0, 4))
        hdr = tk.Frame(tag_frame, bg=BG2)
        hdr.pack(fill="x")
        tk.Label(hdr, text="unique EPCs (test log)", font=self._fonts["body"],
                 fg=MUTED, bg=BG2).pack(side="left")
        count_var = tk.StringVar(value="0")
        tk.Label(hdr, textvariable=count_var, font=self._fonts["heading"],
                 fg=ACCENT, bg=BG2).pack(side="right")
        lb = tk.Listbox(tag_frame, font=self._fonts["mono"], bg=BG3, fg=TEXT,
                        height=lb_h, relief="flat")
        lb.pack(fill="x", pady=(2, 0))

        web_host = None
        if use_ecobin:
            web_host = tk.Frame(self.overlay_frame, bg="#000000", highlightbackground=BORDER,
                                highlightthickness=2)
            web_host.pack(side="top", fill="both", expand=True,
                          padx=24 if self._compact else 40, pady=(6, 4))
            tk.Label(web_host, text="Loading ecobin…", font=self._fonts["body"],
                     fg=MUTED, bg="#000000").place(relx=0.5, rely=0.5, anchor="center")

        if not use_ecobin:
            tk.Label(self.overlay_frame, text="Reader & Antenna", font=self._fonts["heading"],
                     fg=TEXT, bg=BG2).pack(side="top", pady=vpad)

        def refresh():
            for epc in reader.tags():
                if epc not in seen:
                    seen.add(epc)
                    lb.insert("end", epc)
            count_var.set(str(len(seen)))
            if reader.error:
                status_var.set(f"Error: {reader.error}")
            elif len(seen) >= min_tags:
                status_var.set(f"Ready — {len(seen)} tag(s) scanned")
            else:
                status_var.set(f"Need {min_tags} tag(s) — keep scanning")
            if result["ok"] is None:
                self.root.after(200, refresh)

        refresh()
        self.root.update_idletasks()
        if web_host is not None and stack is not None:
            stack.mount_browser(web_host)
        self.root.wait_variable(done_var)
        # Close the floating Chromium window before the verdict dialog shows,
        # otherwise it covers the confirm buttons (no WM to restack it).
        if stack is not None and hasattr(stack, "hide_browser"):
            try:
                stack.hide_browser()
            except Exception:
                pass
        self._clear_overlay()
        self.notebook.select(0)
        self._release_identity_focus()
        return result["ok"]

    def show_fan_panel(self, controller, read_state: Callable) -> Optional[bool]:
        self.notebook.select(1)
        self._clear_overlay()
        result = {"ok": None}
        done_var = tk.BooleanVar(self.root, value=False)
        bar_w = 360 if self._compact else 440
        bar_h = 28

        def finish(ok: bool):
            controller.stop_stress()
            st = read_state()
            if ok:
                passed = bool(st.get("gate_ok"))
                result["ok"] = passed
                if not passed:
                    ev = st.get("evidence") or {}
                    self._append_log(
                        "fail",
                        "Fan gate failed — need PWM≥"
                        f"{st.get('min_pwm_for_spin_check', 30)}% with RPM≥"
                        f"{st.get('min_spin_rpm', 400)} "
                        f"(saw PWM {ev.get('peak_pwm', 0)}%, "
                        f"RPM@highPWM {ev.get('rpm_at_high_pwm', 0)}, "
                        f"tach={'yes' if ev.get('saw_tach') else 'no'})",
                    )
            else:
                result["ok"] = False
            done_var.set(True)

        bf = tk.Frame(self.overlay_frame, bg=BG2)
        bf.pack(side="bottom", fill="x", pady=(4, 8))
        tk.Button(bf, text="No", font=self._fonts["body"], bg="#f87171", fg="#fff", relief="flat",
                  command=lambda: finish(False)).pack(side="left", padx=6)
        tk.Button(bf, text="Yes — fan behaved correctly", font=self._fonts["body"], bg=ACCENT, fg="#fff",
                  relief="flat", command=lambda: finish(True)).pack(side="left", padx=6)

        tk.Label(self.overlay_frame,
                 text="Confirm: off below 60°C, kicks in 60–70°C, strong by 70–80°C, slows when cooling",
                 font=self._fonts["body"], fg=MUTED, bg=BG2, wraplength=640).pack(side="bottom", pady=(0, 6))

        fan_var = tk.StringVar(value="Fan: rest (0%)")
        tk.Label(self.overlay_frame, textvariable=fan_var, font=self._fonts["heading"],
                 fg=ACCENT2, bg=BG2).pack(pady=(4, 4))

        meter = tk.Canvas(self.overlay_frame, width=bar_w, height=bar_h + 34,
                          bg=BG2, highlightthickness=0)
        meter.pack(pady=(4, 2))
        meter.create_rectangle(0, 0, bar_w, bar_h, fill=BG3, outline=BG3)
        fill_id = meter.create_rectangle(0, 0, 0, bar_h, fill=ACCENT, outline="")
        # Zone markers: 60 kick-in, 70 hot, 80 throttle
        meter_lo, meter_hi = 40.0, 90.0
        span = meter_hi - meter_lo

        def _x(tc):
            return int(bar_w * max(0.0, min(1.0, (tc - meter_lo) / span)))

        for tc, label, color in ((60, "60°", "#fbbf24"), (70, "70°", "#fb923c"), (80, "80°", "#f87171")):
            x = _x(tc)
            meter.create_line(x, 0, x, bar_h, fill=color, width=2)
            meter.create_text(x, bar_h + 12, text=label, fill=color, font=self._fonts["mono"], anchor="n")
        meter.create_text(0, bar_h + 28, text="cool", fill=MUTED, font=self._fonts["mono"], anchor="w")
        meter.create_text(bar_w, bar_h + 28, text="throttle", fill="#f87171", font=self._fonts["mono"], anchor="e")

        temp_var = tk.StringVar(value="Temperature: —")
        zone_var = tk.StringVar(value="")
        tk.Label(self.overlay_frame, textvariable=temp_var, font=self._fonts["title"],
                 fg=TEXT, bg=BG2).pack(pady=(8, 2))
        tk.Label(self.overlay_frame, textvariable=zone_var, font=self._fonts["body"],
                 fg=MUTED, bg=BG2).pack(pady=(0, 4))
        tk.Label(self.overlay_frame, text="Pi Fan — temperature controlled (up & down)", font=self._fonts["heading"],
                 fg=TEXT, bg=BG2).pack(pady=(10 if self._compact else 14, 4))

        def poll():
            st = read_state()
            t = st.get("temp_c")
            pwm = st.get("pwm_pct") or 0
            r = st.get("rpm")
            lo = float(st.get("min_temp_c", 60))
            hi = float(st.get("max_temp_c", 80))
            temp_var.set(f"Temperature: {t:.1f} °C" if t is not None else "Temperature: —")
            if t is None:
                zone_var.set("")
            elif t < 60:
                zone_var.set("Cool — no fan needed")
            elif t < 70:
                zone_var.set("Warm — fan should be kicking in")
            elif t < 80:
                zone_var.set("Hot — fan should be running")
            elif t < 85:
                zone_var.set("Throttle zone — Pi may slow itself")
            else:
                zone_var.set("Critical — heavy throttling")

            if pwm <= 0:
                fan_var.set(f"Fan: rest (0%)" + (f"  ·  RPM {r}" if r else ""))
            else:
                fan_var.set(f"Fan: {pwm}%" + (f"  ·  RPM {r}" if r is not None else ""))

            if t is not None:
                frac = max(0.0, min(1.0, (t - meter_lo) / span))
                meter.coords(fill_id, 0, 0, int(bar_w * frac), bar_h)
                if t < 60:
                    color = ACCENT
                elif t < 70:
                    color = "#fbbf24"
                elif t < 80:
                    color = "#fb923c"
                else:
                    color = "#f87171"
                meter.itemconfig(fill_id, fill=color)

            if result["ok"] is None:
                self.root.after(400, poll)

        controller.start_stress()
        read_state()
        poll()
        self.root.update_idletasks()
        self.root.wait_variable(done_var)
        self._clear_overlay()
        self.notebook.select(0)
        return result["ok"]

    def show_camera_panel(self, cfg: dict, white_cfg: Optional[dict] = None) -> Optional[bool]:
        import time

        self.notebook.select(1)
        self._clear_overlay()
        result: dict = {"ok": None}
        done_var = tk.BooleanVar(self.root, value=False)
        stop_cam = threading.Event()
        prev_w = 480 if self._compact else 560
        prev_h = 250 if self._compact else 300
        stream_w = int(cfg.get("preview_width", prev_w))
        stream_h = int(cfg.get("preview_height", prev_h))
        white_cfg = white_cfg or {}
        initial_pct = int(white_cfg.get("slider_initial_pct", 50))
        pin = white_cfg.get("gpio_pin", 13)
        pwm = None
        pwm_error = ""
        gates_cfg = self.config.get("camera_gates", {})
        min_span = int(gates_cfg.get("min_slider_span_pct", 40))
        require_white = bool(gates_cfg.get("require_white_pwm", True))
        gate = {
            "cam_live": False,
            "valid_frame": False,
            "frame_detail": "",
            "white_pwm": False,
            "bright_min": initial_pct,
            "bright_max": initial_pct,
        }

        try:
            from hwtests.white_pwm import close_white_pwm, open_white_pwm, white_pwm_frequency

            pwm = open_white_pwm(white_cfg, initial_pct=initial_pct)
            gate["white_pwm"] = True
            pwm_hz = white_pwm_frequency(white_cfg)
        except Exception as exc:
            pwm_error = str(exc)
            pwm_hz = 0

        def set_brightness(duty: float) -> None:
            if pwm is None:
                return
            try:
                pwm.value = max(0.0, min(1.0, duty))
                gate["white_pwm"] = True
            except Exception as exc:
                nonlocal pwm_error
                pwm_error = str(exc)
                self._append_log("fail", f"White light PWM write failed: {exc}")

        def finish(ok: bool):
            stop_cam.set()
            if ok:
                span = gate["bright_max"] - gate["bright_min"]
                white_ok = gate["white_pwm"] if require_white else True
                passed = (
                    gate["cam_live"]
                    and gate["valid_frame"]
                    and white_ok
                    and span >= min_span
                )
                result["ok"] = passed
                if not passed:
                    self._append_log(
                        "fail",
                        "Camera/white gate failed — "
                        f"live={gate['cam_live']} valid={gate['valid_frame']} "
                        f"({gate['frame_detail'] or 'n/a'}) "
                        f"white_pwm={gate['white_pwm']} "
                        f"slider_span={span}% (need ≥{min_span}%)",
                    )
            else:
                result["ok"] = False
            done_var.set(True)

        bf = tk.Frame(self.overlay_frame, bg=BG2)
        bf.pack(side="bottom", fill="x", pady=(4, 8))
        tk.Button(bf, text="Cancel", font=self._fonts["body"], bg=BG3, fg=TEXT, relief="flat",
                  command=lambda: finish(False)).pack(side="left", padx=6)
        tk.Button(bf, text="Continue", font=self._fonts["body"], bg=ACCENT, fg="#fff", relief="flat",
                  command=lambda: finish(True)).pack(side="left", padx=6)

        status_var = tk.StringVar(
            value=(
                f"White light on GPIO{pin} at {pwm_hz} Hz"
                if pwm is not None
                else f"White light unavailable: {pwm_error or 'unknown error'}"
            )
        )
        tk.Label(self.overlay_frame, textvariable=status_var, font=self._fonts["body"],
                 fg=MUTED, bg=BG2).pack(side="bottom", pady=(0, 4))

        slider_frame = tk.Frame(self.overlay_frame, bg=BG2)
        slider_frame.pack(side="bottom", fill="x", padx=12, pady=(0, 4))
        pct_lbl = tk.Label(slider_frame, text=f"{initial_pct}%", font=self._fonts["body"],
                           fg=TEXT, bg=BG2)
        pct_lbl.pack(side="right", padx=6)

        def on_slide(val):
            pct = int(float(val))
            pct_lbl.config(text=f"{pct}%")
            gate["bright_min"] = min(gate["bright_min"], pct)
            gate["bright_max"] = max(gate["bright_max"], pct)
            set_brightness(pct / 100.0)

        scale = tk.Scale(slider_frame, from_=0, to=100, orient="horizontal",
                         length=(300 if self._compact else 400),
                         bg=BG3, fg=TEXT, troughcolor=BG, activebackground=ACCENT,
                         highlightthickness=0, command=on_slide)
        scale.pack(side="left", fill="x", expand=True)
        scale.set(initial_pct)
        tk.Label(self.overlay_frame, text=f"White light brightness (GPIO{pin}) — move low↔high",
                 font=self._fonts["body"], fg=MUTED, bg=BG2).pack(side="bottom", pady=(0, 2))

        preview = tk.Label(self.overlay_frame, bg="#000")
        preview.pack(fill="both", expand=True, padx=12, pady=4)

        tk.Label(self.overlay_frame, text="Confirm white light and live image look correct",
                 font=self._fonts["body"], fg=MUTED, bg=BG2).pack(pady=(0, 4))
        tk.Label(self.overlay_frame, text="White Light & Camera", font=self._fonts["heading"],
                 fg=TEXT, bg=BG2).pack(pady=(10 if self._compact else 12, 4))

        def show_frame(photo):
            preview.config(image=photo)
            preview.image = photo

        def set_status(msg: str):
            status_var.set(msg)

        def camera_loop():
            cam = None
            try:
                from PIL import Image, ImageTk
                from hwtests.camera_capture import LiveCamera, probe_camera, frame_looks_alive

                hint = probe_camera()
                self.root.after(0, lambda: set_status(f"Opening camera — {hint}"))
                cam = LiveCamera(
                    stream_w,
                    stream_h,
                    warmup_frames=int(cfg.get("warmup_frames", 3)),
                    camera_index=cfg.get("camera_index"),
                )
                gate["cam_live"] = True
                self.root.after(0, lambda: set_status("Live — move white light low↔high, then Continue"))
                while not stop_cam.is_set() and result["ok"] is None:
                    rgb = cam.capture_rgb()
                    alive, detail = frame_looks_alive(rgb)
                    gate["frame_detail"] = detail
                    if alive:
                        gate["valid_frame"] = True
                    img = Image.fromarray(rgb)
                    if img.size != (prev_w, prev_h):
                        img = img.resize((prev_w, prev_h))
                    photo = ImageTk.PhotoImage(img)
                    self.root.after(0, lambda p=photo: show_frame(p))
                    time.sleep(0.033)
            except Exception as exc:
                hint = probe_camera()
                gate["cam_live"] = False
                self.root.after(0, lambda: set_status(f"Camera error: {exc} — {hint}"))
            finally:
                if cam is not None:
                    try:
                        cam.close()
                    except Exception:
                        pass

        cam_thread = threading.Thread(target=camera_loop, daemon=True)
        cam_thread.start()

        self.root.update_idletasks()
        self.root.wait_variable(done_var)
        stop_cam.set()
        try:
            from hwtests.white_pwm import close_white_pwm

            close_white_pwm(pwm)
        except Exception:
            pass
        self._clear_overlay()
        self.notebook.select(0)
        return result["ok"]

    def show_usb_panel(self, baseline: List[str], expected_ports: int, poll_ms: int) -> Optional[bool]:
        from hwtests.t_usb import _list_usb_devices, format_port_lines, labelled_device_lines

        self.notebook.select(1)
        self._clear_overlay()
        result: dict = {"ok": None}
        done_var = tk.BooleanVar(self.root, value=False)
        baseline_set = set(baseline)
        lb_h = 7 if self._compact else 9
        usb_cfg = self.config.get("usb_ports", {})

        def finish(ok: bool):
            result["ok"] = ok
            done_var.set(True)

        bf = tk.Frame(self.overlay_frame, bg=BG2)
        bf.pack(side="bottom", fill="x", pady=(4, 8))
        tk.Button(bf, text="Cancel", font=self._fonts["body"], bg=BG3, fg=TEXT, relief="flat",
                  command=lambda: finish(False)).pack(side="left", padx=6)
        tk.Button(bf, text="Continue", font=self._fonts["body"], bg=ACCENT, fg="#fff", relief="flat",
                  command=lambda: finish(True)).pack(side="left", padx=6)

        status_var = tk.StringVar(value="Scanning USB ports…")
        tk.Label(self.overlay_frame, textvariable=status_var, font=self._fonts["body"],
                 fg=MUTED, bg=BG2).pack(side="bottom", pady=(0, 4))

        cols = tk.Frame(self.overlay_frame, bg=BG2)
        cols.pack(fill="both", expand=True, padx=12, pady=4)

        ports_frame = tk.Frame(cols, bg=BG2)
        ports_frame.pack(side="left", fill="both", expand=True, padx=(0, 6))
        tk.Label(ports_frame, text="Ports (what’s plugged where)", font=self._fonts["body"],
                 fg=MUTED, bg=BG2).pack(anchor="w")
        ports_lb = tk.Listbox(ports_frame, font=self._fonts["mono"], bg=BG3, fg=TEXT,
                              height=lb_h, relief="flat")
        ports_lb.pack(fill="both", expand=True, pady=4)

        current_frame = tk.Frame(cols, bg=BG2)
        current_frame.pack(side="left", fill="both", expand=True, padx=(6, 0))
        tk.Label(current_frame, text="All USB devices (named)", font=self._fonts["body"],
                 fg=ACCENT2, bg=BG2).pack(anchor="w")
        lb_wrap = tk.Frame(current_frame, bg=BG3)
        lb_wrap.pack(fill="both", expand=True, pady=4)
        current_hbar = tk.Scrollbar(lb_wrap, orient="horizontal", bg=BG3, troughcolor=BG2,
                                    activebackground=ACCENT)
        current_hbar.pack(side="bottom", fill="x")
        current_lb = tk.Listbox(lb_wrap, font=self._fonts["mono"], bg=BG3, fg=ACCENT2,
                                height=lb_h, relief="flat",
                                xscrollcommand=current_hbar.set)
        current_lb.pack(side="top", fill="both", expand=True)
        current_hbar.config(command=current_lb.xview)

        tk.Label(self.overlay_frame,
                 text="FREE ports update live — keyboard / mouse / USB stick named when detected",
                 font=self._fonts["body"], fg=MUTED, bg=BG2).pack(pady=(0, 4))
        tk.Label(self.overlay_frame, text="USB Ports", font=self._fonts["heading"],
                 fg=TEXT, bg=BG2).pack(pady=(10 if self._compact else 12, 4))

        def poll_usb():
            current = _list_usb_devices()
            new_devs = [d for d in current if d not in baseline_set]

            ports_lb.delete(0, "end")
            free_n = 0
            for line in format_port_lines(usb_cfg):
                ports_lb.insert("end", line)
                if line.strip().endswith(": FREE") or ": FREE" in line:
                    free_n += 1

            current_lb.delete(0, "end")
            labelled = labelled_device_lines(current)
            if labelled:
                for raw, nice in zip(current, labelled):
                    mark = "+ " if raw not in baseline_set else "  "
                    current_lb.insert("end", f"{mark}{nice}")
            else:
                current_lb.insert("end", "(no devices detected)")

            status_var.set(
                f"{free_n} FREE · {len(new_devs)} new since start"
                + ("" if len(new_devs) else " · plug into any FREE port")
            )
            if result["ok"] is None:
                self.root.after(poll_ms, poll_usb)

        poll_usb()
        self.root.update_idletasks()
        self.root.wait_variable(done_var)
        self._clear_overlay()
        self.notebook.select(0)
        return result["ok"]

    def _make_ctx(self) -> Ctx:
        ctx = Ctx(self.config, interactive=True, results_dir=self.results_dir, gui=self.bridge)
        if self._ctx:
            ctx.test_results = dict(self._ctx.test_results)
        return ctx

    def run_all(self):
        if self._running:
            return
        if not self._begin_results_run():
            return
        self._stop = False
        self._running = True
        self.root.after(0, self._release_identity_focus)
        self._ctx = Ctx(self.config, interactive=True, results_dir=self.results_dir, gui=self.bridge)
        for k in self.test_status:
            self._update_test_status(k, "pending")
        self._append_log("head", "=== Running full suite ===")
        threading.Thread(target=self._run_worker, args=(None,), daemon=True).start()

    def run_single(self, key: str):
        if self._running:
            return
        if not self._can_run(key):
            return
        if not self._begin_results_run():
            return
        self._stop = False
        self._running = True
        self.root.after(0, self._release_identity_focus)
        if self._ctx is None:
            self._ctx = Ctx(self.config, interactive=True, results_dir=self.results_dir, gui=self.bridge)
        self._update_test_status(key, "pending")
        threading.Thread(target=self._run_worker, args=({key},), daemon=True).start()

    def stop_tests(self):
        self._stop = True
        self._append_log("warn", "Stop requested…")

    def reset_tests(self):
        if self._running:
            self._stop = True
            self._append_log("warn", "Stop first — then Reset.")
            return
        self._stop = False
        self._ctx = None
        for k in self.test_status:
            self._update_test_status(k, "pending")
        self.log_text.delete("1.0", "end")
        self._clear_overlay()
        self.notebook.select(0)
        self._append_log("info", "Suite reset.")
        self._update_buttons_after_run()

    def _run_worker(self, only: Optional[set]):
        ctx = self._make_ctx()
        C.set_gui_context(self.bridge)

        def on_start(k, label):
            self.post_log("info", "")
            self.post_log("head", f"--- {label} ---")
            self.root.after(0, lambda: self._update_test_status(k, "running"))

        def on_done(r: C.TestResult):
            tag = {"PASS": "ok", "WARN": "warn", "FAIL": "fail", "SKIP": "info"}.get(r.status, "info")
            self.post_log(tag, f"[{r.status}] {r.label} ({r.duration_s:.1f}s)")
            self.post_log("info", "")
            self.root.after(0, lambda: self._update_test_status(r.key, r.status))
            if self._ctx:
                self._ctx.test_results[r.key] = r
            if self._reporter:
                self._reporter.test_done(
                    r.key, r.status, r.duration_s, r.as_dict().get("lines", []),
                )

        if only is None:
            auto_keys = {k for k, _, _ in REGISTRY if k not in OPERATOR_TESTS}
            op_keys = {k for k, _, _ in REGISTRY if k in OPERATOR_TESTS}
            self.post_log("head", "=== Automatic tests (no operator) ===")
            results = list(run_suite(
                ctx, only=auto_keys,
                on_test_start=on_start,
                on_test_done=on_done,
                stop_flag=lambda: self._stop,
            ))
            if not self._stop:
                self.post_log("head", "=== Operator tests (confirm / interactive) ===")
                C.set_gui_context(self.bridge)
                results.extend(run_suite(
                    ctx, only=op_keys,
                    on_test_start=on_start,
                    on_test_done=on_done,
                    stop_flag=lambda: self._stop,
                ))
        else:
            results = run_suite(
                ctx, only=only,
                on_test_start=on_start,
                on_test_done=on_done,
                stop_flag=lambda: self._stop,
            )

        path = write_report(results, ctx)
        counts = summarize_counts(results)
        overall = overall_from_counts(counts)

        def finish():
            if counts[C.FAIL]:
                self._append_log("fail", "Some tests FAILED.")
            elif counts.get(C.WARN):
                self._append_log("warn", "Suite finished with WARN — not a clean pass.")
            elif counts[C.PASS] == len(REGISTRY) and not counts.get(C.SKIP):
                self._append_log("ok", "All tests PASSED.")
            else:
                self._append_log("warn", "Suite finished — incomplete or mixed results.")
            if path:
                self._append_log("head", f"Report: {path}")
            sid, nid, serial = self._run_identity_snapshot or self._identity()
            if self._reporter and self._reporter.sid:
                sid, nid, serial = self._reporter.sid, self._reporter.nid, self._reporter.ecobin_serial
            self._append_log("info", f"Recorded SID={sid} NID={nid} serial={serial} → {overall}")
            log_text = self.log_text.get("1.0", "end-1c")
            if self._reporter and self.config.get("results_reporting", {}).get("enabled"):
                self._reporter.complete(overall, counts, log_text)
                self._reporter.flush()
                if not self._ask_run_saved_confirm(sid):
                    self._reporter.discard_run()
                    self._append_log("warn", "Online record removed (Don't save).")
                else:
                    self._append_log("ok", "Online record confirmed.")
            self._restore_identity_display(sid, nid, serial)
            self._run_identity_snapshot = None
            self._refresh_header()
            self._running = False
            self._update_buttons_after_run()
            C.set_gui_context(None)

        self.root.after(0, finish)

    def _update_buttons_after_run(self):
        for k in self.test_rows:
            enabled = not self._running and self._can_run(k)
            self.test_rows[k]["btn"].config(state="normal" if enabled else "disabled")

    def run(self):
        self._update_buttons_after_run()
        if os.environ.get("CB_TEST_KIOSK") == "1":
            self.root.overrideredirect(True)
            self.root.attributes("-fullscreen", True)
            self.root.bind("<Escape>", lambda _e: self.root.attributes("-fullscreen", False))
        self.root.mainloop()


def main() -> int:
    if not C.is_root() and C.is_raspberry_pi():
        os.execvp("sudo", ["sudo", "-E", sys.executable] + sys.argv)
    app = CbTestApp()
    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
