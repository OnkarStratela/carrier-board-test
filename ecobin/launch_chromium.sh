#!/bin/bash
# Ecobin browser embedded in the RFID test panel (position from host frame).
set -euo pipefail
DIR="$(cd -- "$(dirname "$0")" >/dev/null 2>&1 && pwd)"

# GUI test runs as root; Chromium must run as pi on :0.
if [ "$(id -u)" -eq 0 ] && [ "${ECOBIN_NO_REEXEC:-}" != 1 ]; then
  export ECOBIN_NO_REEXEC=1
  exec sudo -u pi env DISPLAY="${DISPLAY:-:0}" XAUTHORITY="${XAUTHORITY:-/home/pi/.Xauthority}" \
    ECOBIN_BROWSER_X="${ECOBIN_BROWSER_X:-0}" \
    ECOBIN_BROWSER_Y="${ECOBIN_BROWSER_Y:-0}" \
    ECOBIN_BROWSER_WIDTH="${ECOBIN_BROWSER_WIDTH:-624}" \
    ECOBIN_BROWSER_HEIGHT="${ECOBIN_BROWSER_HEIGHT:-600}" \
    ECOBIN_NO_REEXEC=1 "$0" "$@"
fi

URL="$(cat "$DIR/kiosk.url")"
export DISPLAY="${DISPLAY:-:0}"
export XAUTHORITY="${XAUTHORITY:-/home/pi/.Xauthority}"
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
export PULSE_SERVER="${PULSE_SERVER:-unix:${XDG_RUNTIME_DIR}/pulse/native}"

# Use the chromium binary directly to bypass /etc/chromium.d/* which injects
# GPU flags (--enable-gpu-rasterization / ANGLE) that render this page BLACK on
# this Pi. Software rendering (--disable-gpu) is required for the page to show.
BROWSER=""
for c in /usr/lib/chromium/chromium /usr/lib/chromium-browser/chromium-browser; do
  if [ -x "$c" ]; then
    BROWSER="$c"
    break
  fi
done
if [ -z "$BROWSER" ]; then
  BROWSER="$(command -v chromium || command -v chromium-browser || true)"
fi
if [ -z "$BROWSER" ]; then
  echo "chromium not installed" >&2
  exit 1
fi

XPOS="${ECOBIN_BROWSER_X:-0}"
YPOS="${ECOBIN_BROWSER_Y:-0}"
BW="${ECOBIN_BROWSER_WIDTH:-624}"
BH="${ECOBIN_BROWSER_HEIGHT:-600}"

exec "$BROWSER" \
  --app="$URL" \
  --remote-debugging-port=9222 \
  --remote-allow-origins='*' \
  --noerrdialogs \
  --disable-infobars \
  --disable-pinch \
  --disable-gpu \
  --disable-gpu-compositing \
  --autoplay-policy=no-user-gesture-required \
  --disk-cache-dir=/dev/null \
  --disk-cache-size=1 \
  --window-size="${BW},${BH}" \
  --window-position="${XPOS},${YPOS}"
