"""Combined white light + Pi camera — live preview under illumination."""

from __future__ import annotations

import glob
import os
import time

from . import common as C
from .camera_capture import camera_available, probe_camera


def test_camera(ctx):
    cfg = ctx.cfg("camera")
    white_cfg = ctx.cfg("white_light")
    res = C.Result("camera", "5. White light & camera")

    status = probe_camera()
    res.info(f"camera probe: {status}")

    videos = sorted(glob.glob("/dev/video*"))
    if videos:
        res.info(f"video devices: {', '.join(videos)}")

    confirmed = None
    if ctx.interactive and ctx.gui and getattr(ctx.gui, "run_camera_preview", None):
        confirmed = ctx.gui.run_camera_preview(cfg, white_cfg)
    else:
        confirmed = _capture_fallback(ctx, res, cfg)

    if confirmed is True:
        res.ok("operator confirmed white light & camera — hardware gates passed")
    elif confirmed is False:
        res.fail("white light & camera failed (cancelled or hardware gates not met)")
    else:
        if not camera_available():
            res.fail(status)
        else:
            res.fail("camera preview unavailable — cannot pass without live proof")

    return res.finalize()


def _capture_fallback(ctx, res, cfg) -> bool:
    """Headless / no-GUI fallback: capture one still frame."""
    from .camera_capture import frame_looks_alive

    w, h = cfg.get("width", 1280), cfg.get("height", 720)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    save = ctx.config.get("general", {}).get("save_reports", True)
    out_dir = ctx.results_dir if save else "/tmp"
    path = os.path.join(out_dir, f"camera_test_{stamp}.jpg")

    try:
        from picamera2 import Picamera2

        cams = Picamera2.global_camera_info()
        if not cams:
            res.fail(probe_camera())
            return False
        picam = Picamera2() if cfg.get("camera_index") is None else Picamera2(int(cfg.get("camera_index", 0)))
        picam.configure(picam.create_still_configuration(main={"size": (w, h), "format": "RGB888"}))
        picam.start()
        time.sleep(0.5)
        for _ in range(int(cfg.get("warmup_frames", 3))):
            picam.capture_array("main")
        arr = picam.capture_array("main")
        picam.capture_file(path)
        picam.stop()
        picam.close()
        alive, detail = frame_looks_alive(arr)
        res.info(f"frame check: {detail}")
        if not alive:
            res.fail(f"captured frame failed liveliness check: {detail}")
            return False
        if os.path.isfile(path) and os.path.getsize(path) > 1024:
            res.ok(f"captured still -> {path}")
            return C.confirm("Did the camera capture look OK?", ctx.interactive) is True
    except Exception as exc:
        res.info(f"Picamera2 fallback: {exc}")

    res.fail("could not open camera")
    return False
