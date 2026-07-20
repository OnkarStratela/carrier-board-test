"""Offline-first sync of test runs to the bench results server."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import urllib.error
import urllib.request
import uuid
from typing import Any, Callable, Dict, Optional

from . import common as C

TEST_KEYS = [
    "power_switch",
    "pi",
    "display",
    "rgb_light",
    "camera",
    "fan",
    "rfid_reader",
    "sd_card",
    "ethernet",
    "usb_ports",
    "daughter_cable",
]


def _pi_serial() -> str:
    try:
        for line in open("/proc/cpuinfo", encoding="utf-8"):
            if line.lower().startswith("serial"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return ""


class ResultsReporter:
    """Queue + retry HTTP reporter. Safe to call from test worker thread."""

    def __init__(self, config: dict, log: Optional[Callable[[str, str], None]] = None):
        self.cfg = config.get("results_reporting") or {}
        self.enabled = bool(self.cfg.get("enabled", False))
        self.api_url = (self.cfg.get("api_url") or "").rstrip("/")
        self.api_key = self.cfg.get("api_key", "")
        self._log = log or (lambda _lvl, _msg: None)
        self.run_id: Optional[str] = None
        self.sid = ""
        self.nid = ""
        self.ecobin_serial = ""
        self._status = "idle"
        self._lock = threading.Lock()
        self._queue_path = self._queue_db_path()
        self._init_queue()
        self._sync_thread = threading.Thread(target=self._sync_loop, daemon=True)
        self._sync_thread.start()

    def _queue_db_path(self) -> str:
        rel = self.cfg.get("queue_db", "results/sync_queue.db")
        base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        return rel if os.path.isabs(rel) else os.path.join(base, rel)

    def _init_queue(self) -> None:
        os.makedirs(os.path.dirname(self._queue_path) or ".", exist_ok=True)
        with sqlite3.connect(self._queue_path) as con:
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS pending (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    payload TEXT NOT NULL,
                    created_at REAL NOT NULL
                )
                """
            )

    @property
    def status(self) -> str:
        with self._lock:
            return self._status

    def bind_identity(self, sid: str, nid: str, ecobin_serial: str) -> None:
        self.sid = sid.strip()
        self.nid = nid.strip()
        self.ecobin_serial = ecobin_serial.strip()

    def start_run(self) -> str:
        if not self.enabled:
            return ""
        self.run_id = str(uuid.uuid4())
        payload = {
            "method": "POST",
            "path": "/api/runs",
            "body": {
                "run_id": self.run_id,
                "sid": self.sid,
                "nid": self.nid,
                "ecobin_serial": self.ecobin_serial,
                "pi_serial": _pi_serial(),
                "meta": {"board": C.pi_model()},
            },
        }
        self._enqueue(payload)
        self._set_status("syncing")
        self._log("info", f"Results run started ({self.run_id[:8]}…) SID={self.sid}")
        return self.run_id

    def test_done(
        self,
        test_key: str,
        status: str,
        duration_s: float = 0.0,
        lines: Optional[list] = None,
    ) -> None:
        if not self.enabled or not self.run_id:
            return
        payload = {
            "method": "POST",
            "path": f"/api/runs/{self.run_id}/events",
            "body": {
                "test_key": test_key,
                "status": status,
                "duration_s": duration_s,
                "lines": lines or [],
            },
        }
        self._enqueue(payload)
        self._set_status("syncing")

    def complete(
        self,
        overall: str,
        counts: Optional[dict] = None,
        log_text: str = "",
    ) -> None:
        if not self.enabled or not self.run_id:
            return
        payload = {
            "method": "POST",
            "path": f"/api/runs/{self.run_id}/complete",
            "body": {"overall": overall, "counts": counts or {}, "log_text": log_text},
        }
        self._enqueue(payload)
        self._set_status("syncing")
        self._log("info", f"Results run complete — overall {overall}")

    def flush(self, timeout: float = 12.0) -> None:
        if not self.enabled:
            return
        deadline = time.time() + timeout
        while time.time() < deadline:
            self._flush_queue()
            with sqlite3.connect(self._queue_path) as con:
                pending = con.execute("SELECT COUNT(*) FROM pending").fetchone()[0]
            if pending == 0:
                return
            time.sleep(0.4)

    def discard_run(self) -> None:
        if not self.enabled or not self.run_id:
            return
        run_id = self.run_id
        item = {"method": "DELETE", "path": f"/api/runs/{run_id}", "body": None}
        if self._send(item):
            self._log("info", f"Test run removed from online records ({run_id[:8]}…)")
        else:
            self._enqueue(item)
            self.flush()
        self.run_id = None
        self._set_status("idle")

    def _set_status(self, status: str) -> None:
        with self._lock:
            self._status = status

    def _enqueue(self, payload: dict) -> None:
        with sqlite3.connect(self._queue_path) as con:
            con.execute(
                "INSERT INTO pending (payload, created_at) VALUES (?, ?)",
                (json.dumps(payload), time.time()),
            )

    def _sync_loop(self) -> None:
        retry = float(self.cfg.get("retry_seconds", 5))
        while True:
            if not self.enabled or not self.api_url:
                time.sleep(retry)
                continue
            try:
                self._flush_queue()
            except Exception as exc:
                self._set_status(f"offline ({exc})")
            time.sleep(retry)

    def _flush_queue(self) -> None:
        with sqlite3.connect(self._queue_path) as con:
            rows = con.execute(
                "SELECT id, payload FROM pending ORDER BY id LIMIT 50"
            ).fetchall()
        if not rows:
            if self.run_id:
                self._set_status("synced")
            return

        sent_ids = []
        for row_id, raw in rows:
            item = json.loads(raw)
            if self._send(item):
                sent_ids.append(row_id)
        if sent_ids:
            with sqlite3.connect(self._queue_path) as con:
                con.executemany("DELETE FROM pending WHERE id=?", [(i,) for i in sent_ids])
            self._set_status("synced")
        else:
            self._set_status("offline")

    def _send(self, item: dict) -> bool:
        url = self.api_url + item["path"]
        body = item.get("body")
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(
            url,
            data=data,
            method=item.get("method", "POST"),
            headers={
                "Content-Type": "application/json",
                "X-API-Key": self.api_key,
            },
        )
        timeout = float(self.cfg.get("timeout_seconds", 8))
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return 200 <= resp.status < 300
        except urllib.error.HTTPError as exc:
            if exc.code == 409:
                return True
            return False
        except (urllib.error.URLError, TimeoutError, OSError):
            return False


def overall_from_counts(counts: dict) -> str:
    if counts.get(C.FAIL, 0):
        return C.FAIL
    if counts.get(C.WARN, 0):
        return C.WARN
    if counts.get(C.PASS, 0) >= len(TEST_KEYS):
        return C.PASS
    return "INCOMPLETE"
