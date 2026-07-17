#!/bin/bash
# Clean camera boot config — auto-detect only (no conflicting manual overlays).
set -euo pipefail
CONFIG="/boot/firmware/config.txt"
[ -f "$CONFIG" ] || CONFIG="/boot/config.txt"
cp "$CONFIG" "${CONFIG}.bak-cb-test-$(date +%Y%m%d%H%M)"
sed -i 's/^camera_auto_detect=0/camera_auto_detect=1/' "$CONFIG"
grep -q '^camera_auto_detect=' "$CONFIG" || echo "camera_auto_detect=1" >> "$CONFIG"
sed -i 's/^dtoverlay=imx219,cam0/# dtoverlay=imx219,cam0/' "$CONFIG"
sed -i 's/^dtoverlay=imx219,cam1/# dtoverlay=imx219,cam1/' "$CONFIG"
sed -i 's/^dtoverlay=cam0-fix/# dtoverlay=cam0-fix/' "$CONFIG"
grep -E 'camera|imx219|cam0|gpu_mem' "$CONFIG" || true
echo "Reboot required after camera boot config change."
