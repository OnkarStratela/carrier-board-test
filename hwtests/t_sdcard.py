"""Test 9: SD card — free space and read/write speed."""

from __future__ import annotations

import os
import time

from . import common as C


def _speed_test(res: C.Result, results_dir: str, size_mb: int) -> None:
    path = os.path.join(results_dir, ".sdcard_speedtest.tmp")
    chunk = b"\xa5" * (1024 * 1024)
    try:
        t0 = time.time()
        with open(path, "wb") as fh:
            for _ in range(size_mb):
                fh.write(chunk)
            fh.flush()
            os.fsync(fh.fileno())
        write_s = time.time() - t0
        write_mbps = size_mb / write_s if write_s > 0 else 0

        try:
            with open("/proc/sys/vm/drop_caches", "w") as dc:
                dc.write("3")
        except OSError:
            pass

        t0 = time.time()
        with open(path, "rb") as fh:
            while fh.read(1024 * 1024):
                pass
        read_s = time.time() - t0
        read_mbps = size_mb / read_s if read_s > 0 else 0

        res.info(f"write speed: {write_mbps:.1f} MB/s")
        res.info(f"read speed:  {read_mbps:.1f} MB/s")
        res.set_detail("write_mbps", round(write_mbps, 1))
        res.set_detail("read_mbps", round(read_mbps, 1))
        if write_mbps < 2 or read_mbps < 2:
            res.warn("SD card I/O is very slow")
        else:
            res.ok("read/write speed OK")
    except OSError as exc:
        res.fail(f"speed test failed: {exc}")
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def test_sd_card(ctx):
    cfg = ctx.cfg("sd_card")
    res = C.Result("sd_card", "9. SD card")

    if not hasattr(os, "statvfs"):
        res.skip("filesystem stats unavailable")
        return res.finalize()

    try:
        st = os.statvfs(ctx.results_dir)
        total = st.f_blocks * st.f_frsize
        free = st.f_bavail * st.f_frsize
        used = total - free
        res.info(f"total: {C.human_bytes(total)}, used: {C.human_bytes(used)}, "
                 f"free: {C.human_bytes(free)}")
        res.set_detail("free_gb", round(free / (1024 ** 3), 2))
        min_free_gb = cfg.get("min_free_gb", 1.0)
        if free < min_free_gb * (1024 ** 3):
            res.warn(f"low free space (< {min_free_gb} GB)")
        else:
            res.ok("free space OK")
    except OSError as exc:
        res.fail(f"could not stat filesystem: {exc}")

    size_mb = int(cfg.get("speed_test_mb", 0) or 0)
    if size_mb > 0:
        res.info(f"Running {size_mb} MB read/write benchmark — please wait…")
        _speed_test(res, ctx.results_dir, size_mb)
    else:
        res.info("speed test disabled")

    return res.finalize()
