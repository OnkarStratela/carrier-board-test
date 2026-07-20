"""SQLite store — append-only test run events."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class ResultsDB:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
        self._init_schema()

    @contextmanager
    def _conn(self):
        con = sqlite3.connect(self.db_path, timeout=30)
        con.row_factory = sqlite3.Row
        try:
            yield con
            con.commit()
        finally:
            con.close()

    def _init_schema(self) -> None:
        with self._conn() as con:
            con.executescript(
                """
                CREATE TABLE IF NOT EXISTS test_runs (
                    run_id TEXT PRIMARY KEY,
                    sid TEXT NOT NULL,
                    nid TEXT NOT NULL,
                    ecobin_serial TEXT NOT NULL,
                    pi_serial TEXT,
                    status TEXT NOT NULL DEFAULT 'RUNNING',
                    overall TEXT,
                    started_at TEXT NOT NULL,
                    completed_at TEXT,
                    counts_json TEXT,
                    meta_json TEXT
                );
                CREATE TABLE IF NOT EXISTS test_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    test_key TEXT NOT NULL,
                    status TEXT NOT NULL,
                    duration_s REAL,
                    recorded_at TEXT NOT NULL,
                    UNIQUE(run_id, test_key),
                    FOREIGN KEY(run_id) REFERENCES test_runs(run_id)
                );
                CREATE INDEX IF NOT EXISTS idx_runs_sid ON test_runs(sid);
                CREATE INDEX IF NOT EXISTS idx_runs_started ON test_runs(started_at);
                """
            )
            self._migrate_columns(con)

    def _migrate_columns(self, con: sqlite3.Connection) -> None:
        for stmt in (
            "ALTER TABLE test_events ADD COLUMN log_json TEXT",
            "ALTER TABLE test_runs ADD COLUMN log_text TEXT",
        ):
            try:
                con.execute(stmt)
            except sqlite3.OperationalError:
                pass

    def create_run(
        self,
        run_id: str,
        sid: str,
        nid: str,
        ecobin_serial: str,
        pi_serial: str = "",
        meta: Optional[dict] = None,
    ) -> bool:
        """Returns False if run_id already exists (idempotent)."""
        with self._conn() as con:
            cur = con.execute("SELECT 1 FROM test_runs WHERE run_id=?", (run_id,))
            if cur.fetchone():
                return False
            con.execute(
                """
                INSERT INTO test_runs
                (run_id, sid, nid, ecobin_serial, pi_serial, status, started_at, meta_json)
                VALUES (?, ?, ?, ?, ?, 'RUNNING', ?, ?)
                """,
                (
                    run_id,
                    sid.strip(),
                    nid.strip(),
                    ecobin_serial.strip(),
                    pi_serial.strip(),
                    _utc_now(),
                    json.dumps(meta or {}),
                ),
            )
        return True

    def record_event(
        self,
        run_id: str,
        test_key: str,
        status: str,
        duration_s: float = 0.0,
        lines: Optional[list] = None,
    ) -> None:
        log_json = json.dumps(lines or [])
        with self._conn() as con:
            con.execute(
                """
                INSERT INTO test_events
                (run_id, test_key, status, duration_s, recorded_at, log_json)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id, test_key) DO UPDATE SET
                    status=excluded.status,
                    duration_s=excluded.duration_s,
                    recorded_at=excluded.recorded_at,
                    log_json=excluded.log_json
                """,
                (run_id, test_key, status, duration_s, _utc_now(), log_json),
            )

    def complete_run(
        self,
        run_id: str,
        overall: str,
        counts: Optional[dict] = None,
        log_text: str = "",
    ) -> None:
        with self._conn() as con:
            con.execute(
                """
                UPDATE test_runs
                SET status='COMPLETE', overall=?, completed_at=?, counts_json=?, log_text=?
                WHERE run_id=?
                """,
                (overall, _utc_now(), json.dumps(counts or {}), log_text, run_id),
            )

    def list_runs(self) -> List[Dict[str, Any]]:
        with self._conn() as con:
            rows = con.execute(
                "SELECT * FROM test_runs ORDER BY started_at DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_run(self, run_id: str) -> bool:
        with self._conn() as con:
            cur = con.execute("DELETE FROM test_runs WHERE run_id=?", (run_id,))
            con.execute("DELETE FROM test_events WHERE run_id=?", (run_id,))
        return cur.rowcount > 0

    def run_events(self, run_id: str) -> Dict[str, Dict[str, Any]]:
        with self._conn() as con:
            rows = con.execute(
                "SELECT test_key, status, duration_s, recorded_at, log_json FROM test_events WHERE run_id=?",
                (run_id,),
            ).fetchall()
        return {r["test_key"]: dict(r) for r in rows}

    def export_rows(self) -> List[Dict[str, Any]]:
        """Flatten runs + per-test columns for Excel."""
        from .excel_export import TEST_COLUMNS, test_cell_data

        out: List[Dict[str, Any]] = []
        for run in self.list_runs():
            events = self.run_events(run["run_id"])
            row = {
                "run_id": run["run_id"],
                "started_at": run["started_at"],
                "completed_at": run["completed_at"] or "",
                "sid": run["sid"],
                "nid": run["nid"],
                "ecobin_serial": run["ecobin_serial"],
                "pi_serial": run["pi_serial"] or "",
                "overall": run["overall"] or run["status"],
                "status": run["status"],
            }
            for key in TEST_COLUMNS:
                ev = events.get(key)
                if ev:
                    row[key] = test_cell_data(ev.get("status", ""), ev.get("log_json"))
                else:
                    row[key] = {"status": "", "logs": []}
            out.append(row)
        return out
