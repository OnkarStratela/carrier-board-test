"""Test 7: SD card - presence, free space, read/write speed, mount health."""

from __future__ import annotations

import os
import time

from . import common as C


def _speed_test(res, results_dir: str, size_mb: int) -> None:
    """Write then read a temp file on the root (SD) filesystem and report MB/s."""
    path = os.path.join(results_dir, ".sdcard_speedtest.tmp")
    chunk = b"\xa5" * (1024 * 1024)  # 1 MB
    try:
        # Write
        t0 = time.time()
        with open(path, "wb") as fh:
            for _ in range(size_mb):
                fh.write(chunk)
            fh.flush()
            os.fsync(fh.fileno())
        write_s = time.time() - t0
        write_mbps = size_mb / write_s if write_s > 0 else 0

        # Drop caches if we can, so the read is honest (best effort, needs root).
        try:
            with open("/proc/sys/vm/drop_caches", "w") as dc:
                dc.write("3")
        except OSError:
            pass

        # Read
        t0 = time.time()
        with open(path, "rb") as fh:
            while fh.read(1024 * 1024):
                pass
        read_s = time.time() - t0
        read_mbps = size_mb / read_s if read_s > 0 else 0

        res.info(f"write speed: {write_mbps:.1f} MB/s ({size_mb} MB)")
        res.info(f"read speed : {read_mbps:.1f} MB/s")
        if write_mbps < 2 or read_mbps < 2:
            res.warn("SD card I/O is very slow - card may be failing or counterfeit")
        else:
            res.ok("SD card read/write speed OK")
    except OSError as exc:
        res.fail(f"SD card read/write test failed: {exc}")
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def test_sd_card(ctx):
    cfg = ctx.cfg("sd_card")
    res = C.Result("sd_card", "7. SD card")

    if not hasattr(os, "statvfs"):
        res.skip("filesystem stats unavailable on this OS (run on the Pi)")
        return res.finalize()

    # Capacity / free space on the root filesystem (the SD card on a Pi).
    try:
        st = os.statvfs(ctx.results_dir)
        total = st.f_blocks * st.f_frsize
        free = st.f_bavail * st.f_frsize
        used = total - free
        res.info(f"root filesystem: {C.human_bytes(total)} total, "
                 f"{C.human_bytes(used)} used, {C.human_bytes(free)} free")
        min_free_gb = cfg.get("min_free_gb", 1.0)
        if free < min_free_gb * (1024 ** 3):
            res.warn(f"low free space (<{min_free_gb} GB) - may affect image capture")
        else:
            res.ok("free space OK")
    except OSError as exc:
        res.fail(f"could not stat filesystem: {exc}")

    # Identify the backing block device (mmcblk* = SD card slot).
    found_mmc = False
    try:
        for name in os.listdir("/sys/block"):
            if name.startswith("mmcblk"):
                found_mmc = True
                size = C.read_text(f"/sys/block/{name}/size")
                if size and size.isdigit():
                    bytes_ = int(size) * 512
                    res.info(f"block device /dev/{name}: {C.human_bytes(bytes_)}")
                # CID / card name if exposed
                cid_name = C.read_text(f"/sys/block/{name}/device/name")
                if cid_name:
                    res.info(f"  card model: {cid_name}")
        if found_mmc:
            res.ok("SD/eMMC block device present")
        else:
            res.info("no mmcblk device found (booting from USB/SSD?)")
    except OSError:
        pass

    # Read-only root would be a red flag for a deployed board.
    mounts = C.read_text("/proc/mounts") or ""
    for line in mounts.splitlines():
        parts = line.split()
        if len(parts) >= 4 and parts[1] == "/":
            opts = parts[3].split(",")
            if "ro" in opts:
                res.warn("root filesystem is mounted READ-ONLY")
            else:
                res.ok("root filesystem mounted read-write")
            break

    # Optional speed test
    size_mb = int(cfg.get("speed_test_mb", 0) or 0)
    if size_mb > 0:
        _speed_test(res, ctx.results_dir, size_mb)
    else:
        res.info("speed test disabled (speed_test_mb=0)")

    return res.finalize()
