#!/usr/bin/env python3
"""Wipe all test runs from DB and reset the Excel sheet."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from server.database import ResultsDB
from server.excel_export import write_test_runs

CFG = json.loads((ROOT / "config" / "server.json").read_text(encoding="utf-8"))
DB_PATH = ROOT / CFG["database"]
SHEETS = ROOT / CFG["sheets_dir"]
EXCEL_FILE = CFG.get("excel_file", "test_runs.xlsx")

LEGACY_SHEETS = (
    "live_results.xlsx",
    "live_results_fresh.xlsx",
    "bin_test_register_150.xlsx",
    "bin_test_register_150_fresh.xlsx",
    "bin_test_register_150_NEW.xlsx",
)

if DB_PATH.exists():
    os.remove(DB_PATH)

SHEETS.mkdir(parents=True, exist_ok=True)
(ROOT / "data").mkdir(parents=True, exist_ok=True)

DB = ResultsDB(str(DB_PATH))
rows = DB.export_rows()


def _remove(name: str) -> None:
    path = SHEETS / name
    if not path.exists():
        return
    try:
        os.remove(path)
        print(f"  removed {name}")
    except PermissionError:
        print(f"  SKIP remove {name} — close in Excel")


for legacy in LEGACY_SHEETS:
    _remove(legacy)

path = SHEETS / EXCEL_FILE
try:
    if path.exists():
        os.remove(path)
    write_test_runs(str(path), rows)
    print(f"  OK {EXCEL_FILE} (header only, no runs)")
except PermissionError:
    print(f"  SKIP {EXCEL_FILE} — close in Excel, then run clear_results.bat again")

print(f"Cleared — {len(rows)} runs in database")
