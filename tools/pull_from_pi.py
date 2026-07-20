"""Pull live Pi /opt/cb_test into local repo (code only, skip runtime artifacts)."""
import os
import stat
import paramiko

HOST, USER, PASS = "10.50.4.66", "pi", "gordon"
REMOTE = "/opt/cb_test"
LOCAL = r"C:\Users\Onkar\Desktop\Bin\carrier_board_test"
SKIP_DIRS = {"__pycache__", ".git", "results", "build", "build/cache"}
SKIP_EXT = {".pyc", ".log", ".img", ".img.xz", ".tgz"}


def should_skip(path: str) -> bool:
    parts = path.replace("\\", "/").split("/")
    if any(p in SKIP_DIRS for p in parts):
        return True
    return os.path.splitext(path)[1].lower() in SKIP_EXT


def sftp_get_tree(sftp, remote_dir: str, local_dir: str) -> list[str]:
    copied = []
    for entry in sftp.listdir_attr(remote_dir):
        rname = entry.filename
        if rname.startswith("."):
            continue
        rpath = f"{remote_dir}/{rname}"
        lpath = os.path.join(local_dir, rname)
        rel = os.path.relpath(lpath, LOCAL)
        if should_skip(rel):
            continue
        if stat.S_ISDIR(entry.st_mode):
            os.makedirs(lpath, exist_ok=True)
            copied.extend(sftp_get_tree(sftp, rpath, lpath))
        else:
            os.makedirs(os.path.dirname(lpath), exist_ok=True)
            sftp.get(rpath, lpath)
            copied.append(rel)
    return copied


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username=USER, password=PASS, timeout=20)
    sftp = c.open_sftp()
    files = sftp_get_tree(sftp, REMOTE, LOCAL)
    sftp.close()
    c.close()
    print(f"Pulled {len(files)} files from Pi")
    for f in sorted(files)[:20]:
        print(" ", f)
    if len(files) > 20:
        print(f"  ... and {len(files) - 20} more")


if __name__ == "__main__":
    main()
