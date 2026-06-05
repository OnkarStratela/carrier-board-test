# Carrier Board Test Suite

One command to verify every component on the Raspberry Pi carrier board **before deployment**.
It runs a sequence of hardware checks and prints a clear `PASS / WARN / FAIL` report
(plus a saved JSON report under `results/`).

## What it tests

| # | Component | How it is tested |
|---|-----------|------------------|
| 1 | Power switch | Confirms the board is powered through the switch; reads under-voltage flags; optional GPIO-sense + interactive power-cycle |
| 2 | RGB light | Drives the WS2812 strip (GPIO12) through red/green/blue, then asks you to confirm |
| 3 | White light | Toggles the white illuminator on its GPIO (or the strip in white), then asks you to confirm |
| 4 | Raspberry Pi | Model, CPU cores, RAM, SoC temperature, throttling/under-voltage, uptime |
| 5 | Pi fan | Reads fan RPM (Pi 5 tach) / cooling device, stresses CPU to spin it up, or asks you to confirm |
| 6 | Pi camera | Captures a real test frame (Picamera2 → rpicam-still → OpenCV) and saves it to `results/` |
| 7 | SD card | Free space, block device info, read-only check, read/write speed benchmark |
| 8 | Daughter board (ribbon) | Derived health from the items below — proves the ribbon is conducting |
| 8a | Ethernet | Interface, link/carrier, IP, ping |
| 8b | Extra USB ports | Lists USB devices and (interactive) hot-plug check of each extra port |
| 8c | Power cable | Under-voltage / core-voltage status via `vcgencmd` |
| 9 | Display (HDMI) | Detects connected DRM/HDMI output + resolution, then asks you to confirm the picture |

## Install (on the Pi)

```bash
# System tools (recommended)
sudo apt update
sudo apt install -y python3-picamera2 python3-opencv rpicam-apps \
                    libraspberrypi-bin ethtool usbutils

# LED + GPIO libraries (for the light tests)
sudo pip3 install rpi_ws281x gpiozero lgpio   # or use a virtualenv
```

Most checks (Pi, SD card, fan, ethernet, USB, power, display) need **nothing** beyond
the standard Raspberry Pi OS tools.

## Configure your wiring

Open `config.json` and set the pins that match **your** board:

- `white_light.gpio_pin` — the BCM GPIO that switches the white light (required for the white-light test).
  If the white light is actually the same WS2812 strip shown white, set `white_light.type` to `"ws281x_shared"` instead.
- `power_switch.gpio_pin` — only if your power switch feeds back to a GPIO (leave `null` for a plain inline switch).
- `rgb_light` — already matches your `leds_on.py` (GPIO12, 18 LEDs). Adjust `led_count` if needed.
- `ethernet.interface` — usually `eth0` (auto-falls back to detected `end0`/`enx…`).

## Run

```bash
chmod +x run_tests.sh
./run_tests.sh                      # runs everything (auto-uses sudo)
```

Or directly:

```bash
sudo python3 carrier_test.py                 # all tests
sudo python3 carrier_test.py --list          # list test keys
sudo python3 carrier_test.py --only camera,rgb_light
sudo python3 carrier_test.py --skip display
sudo python3 carrier_test.py --non-interactive   # headless / CI (no y/n prompts)
```

`sudo` is required: the WS2812 LED strip and some sysfs reads need root.

## Run everything and keep it on

`carrier_test.py` runs a checklist once and exits. If instead you just want the
board to come alive and **stay** alive (for a demo, a burn-in, or a quick "is it
all working?" glance), use `run_all.py`:

```bash
chmod +x run_all.sh
./run_all.sh                       # auto-uses sudo
# or: sudo python3 run_all.py
```

It runs until you press **Ctrl+C**, driving all three visible components at once:

- **RGB light** (WS2812 strip, GPIO12) — cycles **RED → BLUE → GREEN** forever
  (hold time: `rgb_light.cycle_hold_seconds`).
- **White light** (own GPIO, default **GPIO13**) — turns on at startup and
  **stays solid on until you shut it down** (pin/brightness:
  `white_light.gpio_pin` / `white_light.brightness`).
- **Fan** — **starts slow and ramps faster every second** until full speed,
  then holds. It uses a direct PWM pin if you set `fan.pwm_gpio_pin`, otherwise
  the kernel thermal `cooling_device`, otherwise a CPU-stress fallback.

Every status line is printed **green when the component is okay** and **red when
it is not**, so the terminal tells you at a glance whether the board is healthy.
On Ctrl+C everything is turned off cleanly (the white light included).

## Output

- Live colored log per component (`+` ok, `!` warn, `x` fail, `-` info).
- A summary table at the end with an overall verdict.
- A timestamped JSON report in `results/` (and any captured camera snapshot).
- Exit code `1` if any test FAILED (handy for automation), `0` otherwise.

## Notes / assumptions

- The **ribbon cable** can't be probed directly; its result is derived — if the daughter
  board's ethernet/USB/power all work, the ribbon is conducting correctly.
- Visual components (lights, fan, display) ask for a quick `y/n` confirmation because software
  alone can't see them. Use `--non-interactive` to skip prompts (those become `WARN`/manual-verify).
- Designed to run **on the Pi**. It will run on other OSes for a syntax check, but hardware
  tests will mostly report `SKIP`.
