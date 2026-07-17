import paramiko, sys, time
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HOST, USER, PASS = "10.50.4.66", "pi", "gordon"
APP = "/opt/cb_test"
ROOT = r"C:\Users\Onkar\Desktop\Bin\cb_test"

def run(c, cmd, t=180):
    _, o, e = c.exec_command(cmd, timeout=t)
    return (o.read() + e.read()).decode("utf-8", errors="replace")

for attempt in range(15):
    try:
        c = paramiko.SSHClient()
        c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        c.connect(HOST, username=USER, password=PASS, timeout=8, allow_agent=False, look_for_keys=False)
        break
    except Exception as exc:
        print(f"wait reboot {attempt}: {exc}")
        time.sleep(10)
else:
    raise SystemExit("Pi not reachable")

sftp = c.open_sftp()
sftp.put(f"{ROOT}/hwtests/t_lights.py", "/tmp/t_lights.py")
sftp.put(f"{ROOT}/cb_test_gui.py", "/tmp/cb_test_gui.py")
sftp.put(f"{ROOT}/tools/verify_suite.py", "/tmp/verify_suite.py")
sftp.close()

cmds = [
    f"echo {PASS} | sudo -S cp /tmp/t_lights.py {APP}/hwtests/t_lights.py",
    f"echo {PASS} | sudo -S cp /tmp/cb_test_gui.py {APP}/cb_test_gui.py",
    f"echo {PASS} | sudo -S cp /tmp/verify_suite.py {APP}/tools/verify_suite.py",
    f"echo {PASS} | sudo -S pkill -f cb_test_gui.py || true",
    "sleep 2",
    f"echo {PASS} | sudo -S pip3 install -q opencv-python-headless 2>/dev/null || true",
    f"echo {PASS} | sudo -S python3 {APP}/tools/verify_suite.py --demo",
    f"DISPLAY=:0 python3 {APP}/tools/gui_smoke.py",
    "rpicam-hello --list-cameras 2>&1; vcgencmd get_camera",
    f"grep -E 'camera|imx219' /boot/firmware/config.txt",
    f"echo {PASS} | sudo -S reboot",
]
for cmd in cmds:
    print(f"\n>>> {cmd}")
    print(run(c, cmd))
c.close()
