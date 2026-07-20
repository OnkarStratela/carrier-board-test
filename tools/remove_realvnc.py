#!/usr/bin/env python3
"""Remove RealVNC Server and UI from the Pi."""
import paramiko
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PASS = "gordon"
HOST = "10.50.4.66"


def run(c, cmd: str, timeout: int = 120) -> str:
    print(">>>", cmd[:90])
    _, o, e = c.exec_command(cmd, timeout=timeout)
    out = (o.read() + e.read()).decode("utf-8", "replace").strip()
    if out:
        print(out)
    return out


c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(HOST, username="pi", password=PASS, timeout=15, allow_agent=False, look_for_keys=False)

run(c, f"echo {PASS} | sudo -S systemctl stop vncserver-x11-serviced 2>/dev/null || true")
run(c, f"echo {PASS} | sudo -S systemctl disable vncserver-x11-serviced 2>/dev/null || true")
run(c, f"echo {PASS} | sudo -S systemctl mask vncserver-x11-serviced 2>/dev/null || true")
run(c, f"echo {PASS} | sudo -S pkill -9 -f vncserver-x11 2>/dev/null || true")
run(c, f"echo {PASS} | sudo -S pkill -9 -f vncserverui 2>/dev/null || true")

run(
    c,
    f"echo {PASS} | sudo -S DEBIAN_FRONTEND=noninteractive apt-get remove -y --purge realvnc-vnc-server 2>&1",
    timeout=180,
)
run(c, f"echo {PASS} | sudo -S DEBIAN_FRONTEND=noninteractive apt-get autoremove -y 2>&1", timeout=180)

# Remove configs and leftover binaries
for cmd in [
    f"echo {PASS} | sudo -S rm -rf /etc/vnc /root/.vnc /home/pi/.vnc",
    f"echo {PASS} | sudo -S rm -f /usr/bin/vncserverui /usr/bin/vncserverui.real.bak",
    f"echo {PASS} | sudo -S rm -f /usr/bin/vncserver-x11-serviced /usr/bin/vncserver-x11-core /usr/bin/vncagent",
    "dpkg -l | grep -i realvnc || echo 'realvnc packages gone'",
    "systemctl is-enabled vncserver-x11-serviced 2>&1 || true",
    "ps aux | grep -i realvnc | grep -v grep || echo 'no realvnc processes'",
    "pgrep -af cb_test_gui || true",
]:
    run(c, cmd)

c.close()
print("\nDone — RealVNC removed from Pi.")
