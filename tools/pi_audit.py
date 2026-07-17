#!/usr/bin/env python3
"""Remote audit of cb_test on Pi — hardware, UI files, test modules."""
import paramiko
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HOST, USER, PASS = "10.50.4.66", "pi", "gordon"
APP = "/opt/cb_test"

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(HOST, username=USER, password=PASS, timeout=15, allow_agent=False, look_for_keys=False)

cmds = [
    f"wc -l {APP}/cb_test_gui.py",
    f"grep -n '_interactive_lock\\|wait_variable\\|Event().wait\\|notebook.select' {APP}/cb_test_gui.py",
    f"grep sequential {APP}/config.json",
    "ps aux | grep cb_test_gui | grep -v grep",
    "rpicam-hello --list-cameras 2>&1; vcgencmd get_camera",
    "dmesg | grep -i imx219 | tail -3",
    "grep -E 'camera|imx219|cam0' /boot/firmware/config.txt",
    f"python3 -c \"import sys; sys.path.insert(0,'{APP}'); from hwtests.registry import REGISTRY; print(len(REGISTRY),'tests')\"",
    f"ls -la {APP}/results/*.json 2>/dev/null | tail -5",
]
for cmd in cmds:
    _, o, e = c.exec_command(cmd, timeout=20)
    out = o.read().decode("utf-8", errors="replace")
    err = e.read().decode("utf-8", errors="replace")
    print(f"\n=== {cmd[:80]} ===")
    print(out or err)

c.close()
