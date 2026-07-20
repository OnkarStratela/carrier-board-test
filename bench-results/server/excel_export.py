"""Write the single bench Excel workbook (all test runs, one sheet)."""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

import xlsxwriter

TEST_COLUMNS = [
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

TEST_LABELS = {
    "power_switch": "Power",
    "pi": "Pi",
    "display": "Display",
    "rgb_light": "RGB",
    "camera": "Camera",
    "fan": "Fan",
    "rfid_reader": "RFID",
    "sd_card": "SD Card",
    "ethernet": "Ethernet",
    "usb_ports": "USB",
    "daughter_cable": "Daughter",
}

SHEET_HEADER = [
    "Started (UTC)",
    "Completed (UTC)",
    "SID",
    "Pi Serial",
    "NID (Novira)",
    "Ecobin Serial",
    "Overall",
] + [TEST_LABELS[k] for k in TEST_COLUMNS]


def parse_log_lines(log_json: Any) -> List[str]:
    """Extract plain log messages — no [info] / level prefixes."""
    lines = log_json
    if isinstance(log_json, str):
        try:
            lines = json.loads(log_json or "[]")
        except json.JSONDecodeError:
            lines = []
    if not isinstance(lines, list):
        return []
    out: List[str] = []
    for entry in lines:
        msg = ""
        if isinstance(entry, dict):
            msg = str(entry.get("message") or "").strip()
        elif isinstance(entry, (list, tuple)) and len(entry) >= 2:
            msg = str(entry[1]).strip()
        if msg:
            out.append(msg)
    return out


def test_cell_data(status: str, log_json: Any) -> Dict[str, Any]:
    return {"status": (status or "").strip(), "logs": parse_log_lines(log_json)}


def _workbook_formats(wb: xlsxwriter.Workbook) -> Dict[str, Any]:
    return {
        "hdr": wb.add_format(
            {"bold": True, "font_color": "#FFFFFF", "bg_color": "#1F2937", "align": "center", "valign": "vcenter"}
        ),
        "text": wb.add_format({"valign": "top"}),
        "test_wrap": wb.add_format({"text_wrap": True, "valign": "top"}),
        "log": wb.add_format({"font_size": 11, "font_color": "#333333"}),
        "PASS": wb.add_format({"bold": True, "font_size": 14, "font_color": "#006100"}),
        "FAIL": wb.add_format({"bold": True, "font_size": 14, "font_color": "#9C0006"}),
        "WARN": wb.add_format({"bold": True, "font_size": 14, "font_color": "#997700"}),
        "SKIP": wb.add_format({"bold": True, "font_size": 14, "font_color": "#595959"}),
        "overall_PASS": wb.add_format(
            {"bold": True, "font_color": "#006100", "bg_color": "#C6EFCE",
             "align": "center", "valign": "vcenter", "text_wrap": True}
        ),
        "overall_FAIL": wb.add_format(
            {"bold": True, "font_color": "#9C0006", "bg_color": "#FFC7CE",
             "align": "center", "valign": "vcenter", "text_wrap": True}
        ),
        "overall_WARN": wb.add_format(
            {"bold": True, "font_color": "#9C6500", "bg_color": "#FFEB9C",
             "align": "center", "valign": "vcenter", "text_wrap": True}
        ),
        "overall_NEUTRAL": wb.add_format(
            {"bold": True, "font_color": "#595959", "bg_color": "#F3F4F6",
             "align": "center", "valign": "vcenter", "text_wrap": True}
        ),
    }


def _overall_format(fmt: Dict[str, Any], status: str):
    status = (status or "").strip().upper()
    return {
        "PASS": fmt["overall_PASS"],
        "FAIL": fmt["overall_FAIL"],
        "WARN": fmt["overall_WARN"],
    }.get(status, fmt["overall_NEUTRAL"])


def _write_test_cell(ws, row: int, col: int, data: Any, fmt: Dict[str, Any]) -> None:
    wrap = fmt["test_wrap"]
    if isinstance(data, dict):
        status = (data.get("status") or "").strip().upper()
        logs = [ln for ln in (data.get("logs") or []) if str(ln).strip()]
    else:
        text = str(data or "")
        if not text:
            ws.write_blank(row, col, None, wrap)
            return
        first, _, rest = text.partition("\n")
        status = first.strip().split(None, 1)[0].upper() if first.strip() else ""
        logs = [ln.strip() for ln in rest.splitlines() if ln.strip()]

    if not status and not logs:
        ws.write_blank(row, col, None, wrap)
        return

    parts: list = [fmt.get(status, fmt["SKIP"]), f"{status} "]
    if logs:
        parts.extend(["\n", fmt["log"], "\n".join(logs)])
    ws.write_rich_string(row, col, *parts, wrap)


def write_test_runs(path: str, rows: List[Dict[str, Any]]) -> None:
    """One workbook, one sheet — every test run is a row (newest first)."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)

    wb = xlsxwriter.Workbook(path)
    ws = wb.add_worksheet("Test Runs")
    fmt = _workbook_formats(wb)

    for col, title in enumerate(SHEET_HEADER):
        ws.write(0, col, title, fmt["hdr"])
        ws.set_column(col, col, 28 if col > 6 else 18)

    ws.freeze_panes(1, 0)

    for idx, item in enumerate(rows):
        row = idx + 1
        ws.set_row(row, 72)
        ws.write(row, 0, item.get("started_at", ""), fmt["text"])
        ws.write(row, 1, item.get("completed_at", ""), fmt["text"])
        ws.write(row, 2, item.get("sid", ""), fmt["text"])
        ws.write(row, 3, item.get("pi_serial", ""), fmt["text"])
        ws.write(row, 4, item.get("nid", ""), fmt["text"])
        ws.write(row, 5, item.get("ecobin_serial", ""), fmt["text"])
        overall = str(item.get("overall") or item.get("status") or "")
        if overall.strip():
            ws.write(row, 6, overall.strip().upper(), _overall_format(fmt, overall))
        else:
            ws.write_blank(row, 6, None, fmt["text"])
        for i, key in enumerate(TEST_COLUMNS, start=7):
            _write_test_cell(ws, row, i, item.get(key, ""), fmt)

    wb.close()
