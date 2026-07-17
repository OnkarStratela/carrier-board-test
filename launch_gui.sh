#!/bin/bash
# Launch the Bin Carrier-Board Test GUI (auto-elevates to root, preserves display).
set -euo pipefail
DIR="$(cd -- "$(dirname "$0")" >/dev/null 2>&1 && pwd)"
cd "$DIR"
export DISPLAY="${DISPLAY:-:0}"
export XAUTHORITY="${XAUTHORITY:-/home/pi/.Xauthority}"
export CB_TEST_AUTO_TEST="${CB_TEST_AUTO_TEST:-0}"

if [ "$(id -u)" -ne 0 ]; then
    exec sudo -n -E "$DIR/launch_gui.sh"
fi

exec python3 "$DIR/cb_test_gui.py"
