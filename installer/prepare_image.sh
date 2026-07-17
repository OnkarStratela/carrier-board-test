#!/bin/bash
# Prepare a running cb-test SD card for imaging (run once before dd/Etcher clone).
set -euo pipefail

echo "[prep] stopping ecobin test stack..."
pkill -f 'ecobin.novira.tech' 2>/dev/null || true
systemctl stop website-bloom rfid-led 2>/dev/null || true

echo "[prep] removing temp and debug files..."
rm -rf /tmp/* /var/tmp/* 2>/dev/null || true
find /opt/cb_test -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true
find /opt/cb_test -name '*.pyc' -delete 2>/dev/null || true
find /opt/cb_test -name '_*.py' -delete 2>/dev/null || true
rm -f /boot/firmware/config.txt.bak_audio 2>/dev/null || true

echo "[prep] clearing logs and caches..."
journalctl --vacuum-time=1s 2>/dev/null || true
find /var/log -type f \( -name '*.gz' -o -name '*.1' -o -name '*.old' \) -delete 2>/dev/null || true
apt-get clean 2>/dev/null || true
rm -rf /var/lib/apt/lists/* 2>/dev/null || true
rm -rf /home/pi/.cache/* /root/.cache/* 2>/dev/null || true
rm -rf /home/pi/.config/chromium/'Crash Reports'/* 2>/dev/null || true
rm -f /home/pi/.bash_history /root/.bash_history 2>/dev/null || true
history -c 2>/dev/null || true

echo "[prep] clearing wtmp/btmp..."
truncate -s 0 /var/log/wtmp /var/log/btmp /var/log/lastlog 2>/dev/null || true

echo "[prep] done — SD card ready for imaging"
