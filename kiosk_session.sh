#!/bin/bash
# Minimal X session — runs only the cb_test GUI (no Pi desktop / no production kiosk).
set -euo pipefail
DIR="$(cd -- "$(dirname "$0")" >/dev/null 2>&1 && pwd)"
export DISPLAY="${DISPLAY:-:0}"

if command -v xset >/dev/null 2>&1; then
    xset s off 2>/dev/null || true
    xset -dpms 2>/dev/null || true
    xset s noblank 2>/dev/null || true
fi

export CB_TEST_KIOSK=1
export CB_TEST_AUTO_TEST=0

if [ "$(id -u)" -ne 0 ]; then
    exec sudo -n -E "$DIR/kiosk_session.sh"
fi

exec python3 "$DIR/cb_test_gui.py"
