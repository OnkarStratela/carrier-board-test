"""Download Pi runtime data (SD-side results queue and SID map)."""
import os
import paramiko

HOST, USER, PASS = "10.50.4.66", "pi", "gordon"
REMOTE = "/opt/cb_test/results"
LOCAL = r"C:\Users\Onkar\Desktop\Bin\carrier_board_test\backup\pi-runtime"
FILES = ["pi_sid_map.json", "sync_queue.db", "first_boot_identity.log"]


def main() -> None:
    os.makedirs(LOCAL, exist_ok=True)
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username=USER, password=PASS, timeout=20)
    sftp = c.open_sftp()
    for name in FILES:
        try:
            sftp.get(f"{REMOTE}/{name}", os.path.join(LOCAL, name))
            print("saved", name)
        except FileNotFoundError:
            print("missing", name)
        except OSError as exc:
            print("skip", name, exc)
    sftp.close()
    c.close()


if __name__ == "__main__":
    main()
