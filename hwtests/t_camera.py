"""Test 6: Pi camera - detect the camera and capture a real test frame.

Mirrors the capture strategy used by the main project's vision_processor.py:
  1) Picamera2 (preferred on Raspberry Pi OS)
  2) rpicam-still / libcamera-still CLI
  3) OpenCV VideoCapture(/dev/video0)
A snapshot is saved into the results folder so you can eyeball image quality.
"""

from __future__ import annotations

import glob
import os
import time

from . import common as C


def _snapshot_path(ctx) -> str:
    stamp = time.strftime("%Y%m%d_%H%M%S")
    return os.path.join(ctx.results_dir, f"camera_test_{stamp}.jpg")


def _try_picamera2(ctx, res, cfg) -> bool:
    try:
        from picamera2 import Picamera2
    except Exception:
        res.info("picamera2 not available")
        return False
    try:
        cams = Picamera2.global_camera_info()
        if not cams:
            res.warn("picamera2 loaded but reports NO cameras attached (check ribbon cable)")
            return False
        res.info(f"picamera2 detects {len(cams)} camera(s): "
                 + ", ".join(str(c.get('Model', '?')) for c in cams))
        picam = Picamera2()
        w = cfg.get("width", 1920)
        h = cfg.get("height", 1080)
        config = picam.create_still_configuration(main={"size": (w, h)})
        picam.configure(config)
        picam.start()
        for _ in range(int(cfg.get("warmup_frames", 5))):
            picam.capture_array()
            time.sleep(0.05)
        path = _snapshot_path(ctx)
        picam.capture_file(path)
        picam.stop()
        picam.close()
        if os.path.isfile(path) and os.path.getsize(path) > 1024:
            res.ok(f"captured frame via Picamera2 -> {path}")
            return True
        res.fail("Picamera2 capture produced an empty/tiny file")
        return False
    except Exception as exc:
        res.warn(f"Picamera2 capture failed: {exc}")
        return False


def _try_rpicam_cli(ctx, res, cfg) -> bool:
    tool = C.which("rpicam-still") or C.which("libcamera-still")
    if not tool:
        res.info("rpicam-still/libcamera-still not installed")
        return False
    # Quick enumeration first
    list_tool = C.which("rpicam-hello") or C.which("libcamera-hello")
    if list_tool:
        rc, out = C.run([list_tool, "--list-cameras"], timeout=15)
        if "Available cameras" in out and "No cameras available" not in out:
            res.info("CLI reports an available camera")
        elif "No cameras available" in out:
            res.warn("CLI reports NO cameras available (check ribbon cable / config)")
    path = _snapshot_path(ctx)
    w = cfg.get("width", 1920)
    h = cfg.get("height", 1080)
    rc, out = C.run([tool, "-n", "-t", "800", "--width", str(w), "--height", str(h),
                     "-o", path], timeout=30)
    if rc == 0 and os.path.isfile(path) and os.path.getsize(path) > 1024:
        res.ok(f"captured frame via {os.path.basename(tool)} -> {path}")
        return True
    res.warn(f"{os.path.basename(tool)} capture failed (rc={rc}): {out[:200]}")
    return False


def _try_opencv(ctx, res, cfg) -> bool:
    try:
        import cv2
    except Exception:
        res.info("opencv (cv2) not available")
        return False
    devices = sorted(glob.glob("/dev/video*"))
    if devices:
        res.info(f"video devices: {', '.join(devices)}")
    for idx in range(0, 4):
        cap = cv2.VideoCapture(idx)
        if not cap.isOpened():
            cap.release()
            continue
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, cfg.get("width", 1920))
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, cfg.get("height", 1080))
        ok = False
        frame = None
        for _ in range(int(cfg.get("warmup_frames", 5)) + 1):
            ok, frame = cap.read()
            time.sleep(0.05)
        cap.release()
        if ok and frame is not None:
            path = _snapshot_path(ctx)
            try:
                cv2.imwrite(path, frame)
            except Exception:
                path = None
            res.ok(f"captured frame via OpenCV /dev/video{idx}"
                   + (f" -> {path}" if path else ""))
            return True
    res.warn("OpenCV could not read a frame from any /dev/video* device")
    return False


def test_camera(ctx):
    cfg = ctx.cfg("camera")
    res = C.Result("camera", "6. Pi camera")

    # Low-level device hints
    vchiq = os.path.exists("/dev/vchiq")
    videos = sorted(glob.glob("/dev/video*"))
    if vchiq:
        res.info("/dev/vchiq present (camera stack available)")
    if videos:
        res.info(f"camera/v4l devices: {', '.join(videos)}")
    if not vchiq and not videos and not C.which("rpicam-hello"):
        res.warn("no obvious camera device nodes found")

    if _try_picamera2(ctx, res, cfg):
        return res.finalize()
    if _try_rpicam_cli(ctx, res, cfg):
        return res.finalize()
    if _try_opencv(ctx, res, cfg):
        return res.finalize()

    res.fail("could not capture an image from any camera backend "
             "(check the camera ribbon cable, and enable the camera in raspi-config)")
    return res.finalize()
