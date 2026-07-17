import paramiko, sys, time
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HOST, USER, PASS = "10.50.4.66", "pi", "gordon"
APP = "/opt/cb_test"

def run(c, cmd, t=180):
    _, o, e = c.exec_command(cmd, timeout=t)
    return (o.read() + e.read()).decode("utf-8", errors="replace")

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(HOST, username=USER, password=PASS, timeout=15, allow_agent=False, look_for_keys=False)

print("=== verify_suite --demo ===")
print(run(c, f"echo {PASS} | sudo -S python3 {APP}/tools/verify_suite.py --demo"))

print("=== gui_smoke ===")
print(run(c, f"DISPLAY=:0 python3 {APP}/tools/gui_smoke.py"))

print("=== camera after boot fix ===")
print(run(c, "rpicam-hello --list-cameras 2>&1; vcgencmd get_camera"))

print("=== reboot ===")
c.exec_command(f"echo {PASS} | sudo -S reboot")
c.close()
print("reboot sent")
