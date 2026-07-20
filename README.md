# Carrier Board Test — Full Backup

Complete Stratela bin carrier-board QA setup: **Pi test app**, **bench PC results server**, and **recorded test data**.

Synced: **2026-07-20** from live Pi `10.50.4.66:/opt/cb_test` and bench PC `Desktop/results`.

---

## Repository layout

```
carrier-board-test/
├── cb_test_gui.py          # Kiosk GUI (main entry on Pi)
├── config.json             # Pins, tests, results API, ecobin login
├── hwtests/                # Hardware test modules
├── ecobin/                 # Production RFID / LED / browser stack
├── installer/              # Pi image / first-boot scripts
├── assets/                 # UHF wedge binary, reader.conf
├── tools/                  # Verify, deploy, pull-from-Pi helpers
├── bench-results/          # Windows bench PC — API, DB, Excel
│   ├── start_server.bat
│   ├── data/results.db
│   └── sheets/test_runs.xlsx
└── backup/pi-runtime/      # SD-card runtime snapshot (SID map, sync queue)
```

---

## Quick start — Pi (test SD card)

App installs to `/opt/cb_test`. On the bench:

```bash
cd /opt/cb_test
sudo ./launch_gui.sh
```

Or kiosk mode (auto on boot):

```bash
sudo CB_TEST_KIOSK=1 python3 cb_test_gui.py
```

| Item | Value |
|------|-------|
| Hostname | stratela |
| Static IP | 10.50.4.66 |
| SSH user | pi |
| App path | /opt/cb_test |

---

## Quick start — Bench PC (results server)

```powershell
cd bench-results
.\start_server.bat
```

Server: **http://0.0.0.0:8787** · API key: `stratela-bench-2026`

Excel output: `bench-results/sheets/test_runs.xlsx` (one row per test run).

Clear all runs: `bench-results/clear_results.bat`

---

## What gets tested

| # | Test | Module |
|---|------|--------|
| 1 | Power switch | `hwtests/t_power.py` |
| 2 | Raspberry Pi | `hwtests/t_pi.py` |
| 3 | Display (HDMI) | `hwtests/t_display.py` |
| 4 | RGB light | `hwtests/t_lights.py` |
| 5 | White light & camera | `hwtests/t_camera.py` |
| 6 | Pi fan | `hwtests/t_fan.py` |
| 7 | RFID reader | `hwtests/t_rfid.py` |
| 8 | SD card | `hwtests/t_sdcard.py` |
| 9 | Ethernet | `hwtests/t_ethernet.py` |
| 10 | USB ports | `hwtests/t_usb.py` |
| 11 | Daughter cable | `hwtests/t_daughterboard.py` |

---

## Operator workflow (150-bin SD card)

1. Insert shared test SD into bin CM4, power on.
2. **PI-ID** auto-fills from CM4 serial.
3. **NID + Serial** pre-filled from `config.json` ecobin section (edit per bin if needed).
4. Run tests in order (or **Run All**).
5. Results sync to bench PC within ~5 s → SQLite + Excel.
6. Move SD to next bin.

---

## Deploy Pi from this repo

```bash
# On bench PC (with SSH access):
python tools/pull_from_pi.py   # pull live → local (reverse direction for deploy)

# Copy to Pi:
scp -r . pi@10.50.4.66:/tmp/cb_test_backup
ssh pi@10.50.4.66 'sudo rsync -a /tmp/cb_test_backup/ /opt/cb_test/ && sudo reboot'
```

---

## Sync tools

| Script | Purpose |
|--------|---------|
| `tools/pull_from_pi.py` | Pull `/opt/cb_test` code from live Pi |
| `tools/pull_pi_runtime.py` | Pull SD runtime data (SID map, sync queue) |
| `tools/verify_suite.py` | Run test suite checks locally |
| `tools/run_verify.py` | Remote verify via SSH |

---

## Notes

- **Large artifacts excluded**: `.img`, build cache, Python venvs, `__pycache__`.
- **Included in backup**: `bench-results/data/results.db`, `sheets/test_runs.xlsx`, `backup/pi-runtime/`.
- **EcoBin production stack** in `ecobin/` — installed via `installer/setup_ecobin.sh`.
- White light PWM: **1000 Hz** on GPIO 13 (`hwtests/white_pwm.py`) — flicker-free with working dimming.
