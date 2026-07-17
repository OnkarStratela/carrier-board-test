#!/bin/bash
# CM4 carrier camera: imx708 on CAM0 (Camera Module 3), not imx219.
set -euo pipefail
CONFIG=/boot/firmware/config.txt
DTS=/opt/cb_test/installer/cam0-fix.dts
DTBO=/boot/firmware/overlays/cam0-fix.dtbo
FAN='dtoverlay=i2c-fan,emc2301,i2c_csi_dsi,addr=0x2f,minpwm=0,maxpwm=255,midtemp=85000,maxtemp=95000'

apt-get install -y -qq device-tree-compiler python3-picamera2 python3-opencv rpicam-apps >/dev/null 2>&1 || true
[ -f "$DTS" ] && dtc -@ -I dts -O dtb -o "$DTBO" "$DTS"

cp "$CONFIG" "${CONFIG}.bak-camera-$(date +%s)"
sed -i '/^camera_auto_detect=/d;/dtoverlay=imx/d;/dtoverlay=ov5647/d;/dtoverlay=cam0-fix/d;/dtoverlay=i2c-fan/d;/dtparam=cam0_reg/d;/dtparam=cam1_reg/d' "$CONFIG"
cat >> "$CONFIG" <<EOF
camera_auto_detect=0
dtoverlay=cam0-fix
dtoverlay=imx708,cam0
dtparam=cam0_reg=on
$FAN
EOF
grep -E 'camera|imx|cam0|fan|reg' "$CONFIG"
