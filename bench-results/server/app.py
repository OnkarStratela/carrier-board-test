"""Stratela bin test results API — runs on the bench Windows PC."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from .database import ResultsDB
from .excel_export import write_test_runs

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config" / "server.json"


def load_config() -> dict:
    with open(CONFIG_PATH, encoding="utf-8") as fh:
        return json.load(fh)


CFG = load_config()
DB = ResultsDB(str(ROOT / CFG["database"]))
SHEETS = ROOT / CFG["sheets_dir"]
EXCEL_FILE = CFG.get("excel_file", "test_runs.xlsx")


def refresh_excel() -> None:
    write_test_runs(str(SHEETS / EXCEL_FILE), DB.export_rows())


app = FastAPI(title="Stratela Bin Test Results", version="1.0.0")


def verify_key(x_api_key: Optional[str] = Header(default=None)) -> None:
    expected = CFG.get("api_key", "")
    if expected and x_api_key != expected:
        raise HTTPException(status_code=401, detail="invalid api key")


class RunStart(BaseModel):
    run_id: str
    sid: str
    nid: str
    ecobin_serial: str
    pi_serial: str = ""
    meta: Dict[str, Any] = Field(default_factory=dict)


class TestEvent(BaseModel):
    test_key: str
    status: str
    duration_s: float = 0.0
    lines: list = Field(default_factory=list)


class RunComplete(BaseModel):
    overall: str
    counts: Dict[str, int] = Field(default_factory=dict)
    log_text: str = ""


@app.get("/health")
def health() -> dict:
    return {"ok": True, "runs": len(DB.list_runs())}


@app.post("/api/runs", dependencies=[Depends(verify_key)])
def start_run(body: RunStart) -> dict:
    created = DB.create_run(
        body.run_id,
        body.sid,
        body.nid,
        body.ecobin_serial,
        body.pi_serial,
        body.meta,
    )
    refresh_excel()
    return {"ok": True, "created": created, "run_id": body.run_id}


@app.post("/api/runs/{run_id}/events", dependencies=[Depends(verify_key)])
def post_event(run_id: str, body: TestEvent) -> dict:
    DB.record_event(run_id, body.test_key, body.status, body.duration_s, body.lines)
    refresh_excel()
    return {"ok": True}


@app.post("/api/runs/{run_id}/complete", dependencies=[Depends(verify_key)])
def complete_run(run_id: str, body: RunComplete) -> dict:
    DB.complete_run(run_id, body.overall, body.counts, body.log_text)
    refresh_excel()
    return {"ok": True}


@app.delete("/api/runs/{run_id}", dependencies=[Depends(verify_key)])
def delete_run(run_id: str) -> dict:
    removed = DB.delete_run(run_id)
    refresh_excel()
    return {"ok": True, "removed": removed}


@app.get("/api/runs", dependencies=[Depends(verify_key)])
def list_runs() -> dict:
    return {"runs": DB.export_rows()}
