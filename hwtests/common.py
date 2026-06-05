"""Shared helpers for every carrier-board test module.

Nothing in here imports hardware libraries at module load time, so the suite
can be imported and syntax-checked on any machine (Windows/macOS) even though
the tests themselves only do useful work on the Raspberry Pi.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

# ── Status values ───────────────────────────────────────────
PASS = "PASS"
WARN = "WARN"
FAIL = "FAIL"
SKIP = "SKIP"

_STATUS_RANK = {PASS: 0, SKIP: 1, WARN: 2, FAIL: 3}

# ── Colours (auto-disabled when output is not a terminal) ────
_USE_COLOR = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def _c(code: str) -> str:
    return code if _USE_COLOR else ""


RESET = _c("\033[0m")
BOLD = _c("\033[1m")
DIM = _c("\033[2m")
RED = _c("\033[31m")
GREEN = _c("\033[32m")
YELLOW = _c("\033[33m")
BLUE = _c("\033[34m")
CYAN = _c("\033[36m")
GREY = _c("\033[90m")

_STATUS_COLOR = {PASS: GREEN, WARN: YELLOW, FAIL: RED, SKIP: GREY}


def status_label(status: str) -> str:
    return f"{_STATUS_COLOR.get(status, '')}{status}{RESET}"


# ── Test result model ───────────────────────────────────────
@dataclass
class TestResult:
    key: str
    label: str
    status: str = PASS
    lines: List[Tuple[str, str]] = field(default_factory=list)  # (level, message)
    duration_s: float = 0.0

    def as_dict(self) -> dict:
        return {
            "key": self.key,
            "label": self.label,
            "status": self.status,
            "duration_s": round(self.duration_s, 3),
            "lines": [{"level": lvl, "message": msg} for lvl, msg in self.lines],
        }


class Result:
    """Incremental builder used inside each test. Call .ok/.info/.warn/.fail
    as you discover things; the final status is computed automatically."""

    def __init__(self, key: str, label: str):
        self._res = TestResult(key=key, label=label)
        self._t0 = time.time()
        self._skip = False

    # logging helpers -------------------------------------------------
    def info(self, msg: str) -> "Result":
        self._res.lines.append(("info", msg))
        print(f"   {DIM}- {msg}{RESET}")
        return self

    def ok(self, msg: str) -> "Result":
        self._res.lines.append(("ok", msg))
        print(f"   {GREEN}+ {msg}{RESET}")
        return self

    def warn(self, msg: str) -> "Result":
        self._res.lines.append(("warn", msg))
        if _STATUS_RANK[WARN] > _STATUS_RANK[self._res.status]:
            self._res.status = WARN
        print(f"   {YELLOW}! {msg}{RESET}")
        return self

    def fail(self, msg: str) -> "Result":
        self._res.lines.append(("err", msg))
        self._res.status = FAIL
        print(f"   {RED}x {msg}{RESET}")
        return self

    def skip(self, msg: str) -> "Result":
        self._res.lines.append(("info", msg))
        self._skip = True
        print(f"   {GREY}~ {msg}{RESET}")
        return self

    # finalisation ----------------------------------------------------
    def finalize(self) -> TestResult:
        if self._skip and self._res.status == PASS:
            self._res.status = SKIP
        self._res.duration_s = time.time() - self._t0
        return self._res


# ── Shell / environment helpers ─────────────────────────────
def which(name: str) -> Optional[str]:
    return shutil.which(name)


def run(cmd, timeout: int = 20) -> Tuple[int, str]:
    """Run a command, returning (returncode, combined_output). Never raises."""
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            text=True,
        )
        return proc.returncode, (proc.stdout or "").strip()
    except FileNotFoundError:
        return 127, f"command not found: {cmd[0] if isinstance(cmd, (list, tuple)) else cmd}"
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout}s"
    except Exception as exc:  # pragma: no cover - defensive
        return 1, f"error running {cmd}: {exc}"


def read_text(path: str) -> Optional[str]:
    try:
        with open(path, "r") as fh:
            return fh.read().strip()
    except OSError:
        return None


def is_raspberry_pi() -> bool:
    model = read_text("/proc/device-tree/model") or ""
    if "raspberry pi" in model.lower():
        return True
    cpuinfo = read_text("/proc/cpuinfo") or ""
    return "raspberry pi" in cpuinfo.lower() or "BCM" in cpuinfo


def pi_model() -> str:
    return (read_text("/proc/device-tree/model") or "unknown").replace("\x00", "").strip()


def is_root() -> bool:
    return hasattr(os, "geteuid") and os.geteuid() == 0


def human_bytes(num: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(num) < 1024.0:
            return f"{num:.1f} {unit}"
        num /= 1024.0
    return f"{num:.1f} PB"


def confirm(prompt: str, interactive: bool) -> Optional[bool]:
    """Ask a yes/no question. Returns True/False, or None if non-interactive
    (meaning the check could not be auto-verified and needs a manual look)."""
    if not interactive:
        return None
    try:
        while True:
            ans = input(f"   {CYAN}? {prompt} [y/n]: {RESET}").strip().lower()
            if ans in ("y", "yes"):
                return True
            if ans in ("n", "no"):
                return False
            print("     please answer y or n")
    except (EOFError, KeyboardInterrupt):
        print()
        return None


def visual_check(res: Result, question: str, interactive: bool, fail_on_no: bool = True) -> None:
    """Record the outcome of a human visual confirmation onto `res`."""
    ans = confirm(question, interactive)
    if ans is True:
        res.ok("operator confirmed: " + question)
    elif ans is False:
        if fail_on_no:
            res.fail("operator reported NOT working: " + question)
        else:
            res.warn("operator reported issue: " + question)
    else:
        res.warn("manual verification required (non-interactive): " + question)
