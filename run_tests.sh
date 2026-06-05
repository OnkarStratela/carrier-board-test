#!/bin/bash
# Convenience launcher for the carrier board test suite (run on the Raspberry Pi).
#
#   chmod +x run_tests.sh
#   ./run_tests.sh                 # run everything
#   ./run_tests.sh --only camera   # forward args to carrier_test.py

set -u

SCRIPT_DIR="$(cd -- "$(dirname "$0")" >/dev/null 2>&1 && pwd)"
cd "$SCRIPT_DIR"

# Normalise line endings in case the folder was copied from Windows.
sed -i 's/\r$//' carrier_test.py 2>/dev/null || true

if [ "$(id -u)" -ne 0 ]; then
    echo "Re-running with sudo (needed for the WS2812 LED strip and some sysfs reads)..."
    exec sudo -E python3 "$SCRIPT_DIR/carrier_test.py" "$@"
fi

exec python3 "$SCRIPT_DIR/carrier_test.py" "$@"
