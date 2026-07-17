#!/bin/bash
set -euo pipefail
CFG=/boot/firmware/config.txt
cp "$CFG" "${CFG}.bak_audio"
sed -i 's/^dtparam=audio=off$/# dtparam=audio=off  # was blocking HDMI audio/' "$CFG"
grep -q '^dtparam=audio=on' "$CFG" || sed -i '/^# dtparam=audio=off/a dtparam=audio=on' "$CFG"
grep -q '^hdmi_force_edid_audio=1' "$CFG" || echo 'hdmi_force_edid_audio=1' >> "$CFG"
grep -E 'audio|hdmi_force_edid' "$CFG"
