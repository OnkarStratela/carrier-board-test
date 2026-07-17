# Carrier Board Test (cb_test)

Production hardware test suite and kiosk GUI for the Raspberry Pi carrier board.
Snapshot synced from the live Pi at /opt/cb_test (10.50.4.66).

## Quick start (on the Pi)

`ash
cd /opt/cb_test
sudo ./launch_gui.sh
`

## What it tests

| Component | Module |
|-----------|--------|
| Power switch | hwtests/t_power.py |
| RGB + white lights | hwtests/t_lights.py, hwtests/ui_pwm_slider.py |
| Raspberry Pi | hwtests/t_pi.py |
| Fan | hwtests/t_fan.py |
| Camera | hwtests/t_camera.py, hwtests/camera_capture.py |
| SD card | hwtests/t_sdcard.py |
| Daughter board / ribbon | hwtests/t_daughterboard.py |
| Ethernet | hwtests/t_ethernet.py |
| USB ports | hwtests/t_usb.py |
| Display | hwtests/t_display.py |
| RFID reader | hwtests/t_rfid.py, hwtests/rfid_scanner.py |

## Configure

Edit config.json for GPIO pins, RFID serial port, and test options.

## Verify suite

`ash
python3 tools/verify_suite.py
python3 tools/run_verify.py
`

## EcoBin kiosk (production stack)

The ecobin/ package runs the website-bloom kiosk, RFID LED wedge, and browser embed.
Installed via installer/setup_ecobin.sh on first boot.

## Pi identity

- Hostname: stratela
- Static IP: 10.50.4.66
- App path: /opt/cb_test
