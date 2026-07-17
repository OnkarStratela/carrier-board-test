"""RFID reader backends and tag-scan UI."""

from __future__ import annotations

import os
import re
import socket
import threading
import time
from abc import ABC, abstractmethod
from typing import Callable, List, Optional, Set

from . import common as C
from .ui_pwm_slider import has_display

TAG_EVENT_SOCK = "/run/rfid-wedge-tags.sock"
TEST_TAG_SOCK = "/run/cb-test-rfid-tags.sock"
TAG_EVENT_CLEAR = "CLEAR"
CLEAR_INVENTORY_FLAG = "/home/venuenow/runVersion/clear-inventory.flag"
WEDGE_SERVICE = "uhf-keyboard-wedge.service"


class RfidReader(ABC):
    def __init__(self):
        self._tags: Set[str] = set()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._error: Optional[str] = None

    @abstractmethod
    def _open(self) -> None:
        ...

    @abstractmethod
    def _poll_once(self) -> None:
        ...

    def start(self) -> None:
        self._open()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._poll_once()
            except Exception as exc:
                self._error = str(exc)
                break
            time.sleep(0.05)

    def add_tag(self, epc: str) -> bool:
        epc = epc.strip().upper()
        if not epc or len(epc) < 8:
            return False
        with self._lock:
            if epc in self._tags:
                return False
            self._tags.add(epc)
            return True

    def tags(self) -> List[str]:
        with self._lock:
            return sorted(self._tags)

    def count(self) -> int:
        with self._lock:
            return len(self._tags)

    @property
    def error(self) -> Optional[str]:
        return self._error


class WedgeSocketReader(RfidReader):
    """Listen for unique-tag events from uhf-keyboard-wedge on a Unix datagram socket."""

    def __init__(self, sock_path: str = TAG_EVENT_SOCK):
        super().__init__()
        self.sock_path = sock_path
        self._sock: Optional[socket.socket] = None

    def _bind_socket(self) -> socket.socket:
        try:
            if os.path.exists(self.sock_path):
                os.unlink(self.sock_path)
        except OSError:
            pass
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        sock.bind(self.sock_path)
        try:
            os.chmod(self.sock_path, 0o666)
        except OSError:
            pass
        sock.settimeout(0.5)
        return sock

    def _open(self) -> None:
        self._sock = self._bind_socket()
        self._request_wedge_clear()

    def _request_wedge_clear(self) -> None:
        """Tell wedge to forget seen tags and notify listeners."""
        flag_dir = os.path.dirname(CLEAR_INVENTORY_FLAG)
        try:
            os.makedirs(flag_dir, exist_ok=True)
            with open(CLEAR_INVENTORY_FLAG, "w", encoding="utf-8") as fh:
                fh.write("1\n")
        except OSError:
            pass
        time.sleep(0.6)

    def _poll_once(self) -> None:
        if self._sock is None:
            return
        try:
            data, _ = self._sock.recvfrom(256)
        except socket.timeout:
            return
        except OSError as exc:
            self._error = str(exc)
            return
        msg = data.decode("ascii", errors="ignore").strip().upper()
        if not msg or msg == TAG_EVENT_CLEAR:
            if msg == TAG_EVENT_CLEAR:
                with self._lock:
                    self._tags.clear()
            return
        self.add_tag(msg)

    def stop(self) -> None:
        super().stop()
        if self._sock is not None:
            try:
                self._sock.close()
            except Exception:
                pass
            self._sock = None


class SerialRfidReader(RfidReader):
    def __init__(self, port: str, baud: int, tag_pattern: str):
        super().__init__()
        self.port = port
        self.baud = baud
        self._regex = re.compile(tag_pattern)
        self._ser = None

    def _open(self) -> None:
        try:
            import serial
        except ImportError as exc:
            raise RuntimeError("pyserial not installed (pip3 install pyserial)") from exc
        try:
            self._ser = serial.Serial(self.port, self.baud, timeout=0.2)
        except Exception as exc:
            raise RuntimeError(f"cannot open {self.port}: {exc}") from exc

    def _poll_once(self) -> None:
        if self._ser is None:
            return
        raw = self._ser.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="ignore").strip()
        for match in self._regex.finditer(line):
            self.add_tag(match.group(0))

    def stop(self) -> None:
        super().stop()
        if self._ser is not None:
            try:
                self._ser.close()
            except Exception:
                pass


class SimulateRfidReader(RfidReader):
    def _open(self) -> None:
        pass

    def _poll_once(self) -> None:
        pass

    def inject_tag(self) -> str:
        import random
        fake = "".join(f"{random.randint(0, 15):X}" for _ in range(24))
        self.add_tag(fake)
        return fake


def prepare_wedge_scan(cfg: dict, *, config: dict | None = None) -> None:
    """Ensure wedge service is running before binding the tag-event socket."""
    if (cfg.get("backend") or "wedge").lower() != "wedge":
        return
    from .production_stack import ensure_venuenow_paths

    ensure_venuenow_paths()
    rc, _ = C.run(["systemctl", "is-active", WEDGE_SERVICE], timeout=10)
    if rc != 0:
        C.run(["systemctl", "start", WEDGE_SERVICE], timeout=15)
        time.sleep(3.0)
    else:
        time.sleep(0.3)


def _tag_socket_for_reader(cfg: dict, config: dict | None) -> str:
    if config and (config.get("ecobin") or {}).get("enabled", False):
        return cfg.get("test_tag_socket", TEST_TAG_SOCK)
    return cfg.get("wedge_socket", TAG_EVENT_SOCK)


def make_reader(cfg: dict, config: dict | None = None) -> RfidReader:
    backend = (cfg.get("backend") or "wedge").lower()
    if backend == "wedge":
        return WedgeSocketReader(_tag_socket_for_reader(cfg, config))
    if backend == "serial":
        return SerialRfidReader(
            port=cfg.get("serial_port", "/dev/ttyACM0"),
            baud=int(cfg.get("baud_rate", 115200)),
            tag_pattern=cfg.get("tag_pattern", r"[0-9A-Fa-f]{8,64}"),
        )
    if backend == "simulate":
        return SimulateRfidReader()
    raise ValueError(f"unknown rfid backend: {backend!r}")


def run_rfid_scan_ui(
    reader: RfidReader,
    *,
    min_tags: int = 1,
    simulate: bool = False,
) -> Optional[bool]:
    if not has_display():
        return None

    import tkinter as tk
    from tkinter import font as tkfont

    result: dict[str, Optional[bool]] = {"value": None}
    seen: Set[str] = set()

    root = tk.Tk()
    root.title("Reader & Antenna")
    root.configure(bg="#1a1a2e")
    root.geometry("520x480")

    header = tkfont.Font(family="Segoe UI", size=16, weight="bold")
    body = tkfont.Font(family="Segoe UI", size=11)
    count_font = tkfont.Font(family="Segoe UI", size=28, weight="bold")

    tk.Label(root, text="Reader & Antenna", font=header, fg="#eaeaea", bg="#1a1a2e").pack(pady=(20, 4))
    tk.Label(root, text="Scan tags — EPCs appear below", font=body, fg="#888899", bg="#1a1a2e").pack()

    count_var = tk.StringVar(value="0")
    tk.Label(root, textvariable=count_var, font=count_font, fg="#6c63ff", bg="#1a1a2e").pack()
    tk.Label(root, text="unique EPCs", font=body, fg="#888899", bg="#1a1a2e").pack(pady=(0, 8))

    lf = tk.Frame(root, bg="#2d2d44")
    lf.pack(fill="both", expand=True, padx=24, pady=8)
    lb = tk.Listbox(lf, font=("Consolas", 11), bg="#2d2d44", fg="#eaeaea", relief="flat", height=10)
    lb.pack(fill="both", expand=True, padx=8, pady=8)

    status_var = tk.StringVar(value="Scanning…")
    tk.Label(root, textvariable=status_var, font=body, fg="#888899", bg="#1a1a2e").pack(pady=4)

    def refresh():
        for epc in reader.tags():
            if epc not in seen:
                seen.add(epc)
                lb.insert("end", epc)
        count_var.set(str(len(seen)))
        if reader.error:
            status_var.set(f"Error: {reader.error}")
        elif len(seen) >= min_tags:
            status_var.set(f"Ready — {len(seen)} tag(s)")
        if result["value"] is None:
            root.after(200, refresh)

    def finish():
        result["value"] = len(seen) >= min_tags
        root.quit()
        root.destroy()

    bf = tk.Frame(root, bg="#1a1a2e")
    bf.pack(pady=12)
    if simulate:
        tk.Button(bf, text="Simulate Tag", font=body, bg="#3d3d5c", fg="#ccc",
                  relief="flat", command=lambda: (
                      reader.inject_tag() if isinstance(reader, SimulateRfidReader) else None
                  )).pack(side="left", padx=4)
    tk.Button(bf, text="Cancel", font=body, bg="#3d3d5c", fg="#ccc", relief="flat",
              command=lambda: (result.update({"value": False}), root.quit(), root.destroy())).pack(side="left", padx=4)
    tk.Button(bf, text="Finish Scanning", font=body, bg="#6c63ff", fg="#fff", relief="flat",
              command=finish).pack(side="left", padx=4)

    refresh()
    root.mainloop()
    return result["value"]


def run_rfid_scan_cli(reader: RfidReader, *, min_tags: int = 1, res: C.Result) -> bool:
    res.info("CLI scan: wave tags, then press Enter")
    deadline = time.time() + 120
    try:
        while time.time() < deadline and reader.count() < min_tags and not reader.error:
            time.sleep(0.2)
        input("   Press Enter when done scanning…")
    except (EOFError, KeyboardInterrupt):
        print()
    return reader.count() >= min_tags
