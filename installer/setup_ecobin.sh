#!/bin/bash
# One-time setup for ecobin production stack on cb-test SD card.
set -euo pipefail
APP=/opt/cb_test

echo "[setup] installing packages..."
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y chromium python3-pip wmctrl pipewire-alsa
pip3 install --break-system-packages websocket-client 2>/dev/null || pip3 install websocket-client

echo "[setup] udev + systemd..."
cp "$APP/installer/99-uinput.rules" /etc/udev/rules.d/
cp "$APP/installer/rfid-led.service" /etc/systemd/system/
cp "$APP/installer/website-bloom.service" /etc/systemd/system/
udevadm control --reload-rules || true
systemctl daemon-reload

echo "[setup] wedge path compatibility..."
mkdir -p /home/venuenow/runVersion
ln -sf "$APP/assets/reader.conf" /home/venuenow/runVersion/reader.conf

chmod +x "$APP/ecobin/launch_chromium.sh"
mkdir -p "$APP/ecobin"
touch "$APP/ecobin/website_bloom_enabled" 2>/dev/null || true
rm -f "$APP/ecobin/website_bloom_enabled"

echo "[setup] HDMI audio (PipeWire + ALSA)..."
mkdir -p /etc/wireplumber/wireplumber.conf.d
cp "$APP/installer/51-hdmi-audio.conf" /etc/wireplumber/wireplumber.conf.d/
rm -f /etc/asound.conf
if [ -x "$APP/installer/enable_hdmi_audio.sh" ]; then
  bash "$APP/installer/enable_hdmi_audio.sh" || true
fi

echo "[setup] done"
