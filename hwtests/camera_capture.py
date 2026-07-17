"""Raspberry Pi camera capture via Picamera2 (libcamera stack)."""

from __future__ import annotations

import time
from typing import List, Optional


class CameraError(RuntimeError):
    pass


def probe_camera() -> str:
    """Return a short human-readable camera status string."""
    try:
        from picamera2 import Picamera2

        cams = Picamera2.global_camera_info()
        if not cams:
            return (
                "no camera detected — check CSI ribbon on CAM0, "
                "and imx708,cam0 + cam0-fix in /boot/firmware/config.txt"
            )
        parts = []
        for i, cam in enumerate(cams):
            model = cam.get("Model") or cam.get("model") or "unknown"
            parts.append(f"[{i}] {model}")
        return "; ".join(parts)
    except ImportError:
        return "picamera2 not installed (sudo apt install -y python3-picamera2)"
    except Exception as exc:
        return f"probe failed: {exc}"


def camera_available() -> bool:
    try:
        from picamera2 import Picamera2

        return bool(Picamera2.global_camera_info())
    except Exception:
        return False


def _to_rgb_array(frame, width: int, height: int):
    import numpy as np
    from PIL import Image

    if frame is None:
        raise CameraError("empty frame from camera")
    arr = np.asarray(frame)
    if arr.ndim == 2:
        arr = np.stack([arr, arr, arr], axis=-1)
    if arr.shape[1] != width or arr.shape[0] != height:
        arr = np.array(Image.fromarray(arr).resize((width, height)))
    return arr


def frame_looks_alive(rgb) -> tuple[bool, str]:
    """Reject dead / black / flat frames that look like a failed sensor."""
    import numpy as np

    try:
        arr = np.asarray(rgb, dtype=np.float32)
    except Exception:
        return False, "unreadable frame"
    if arr.size < 1000:
        return False, "frame too small"
    mean = float(arr.mean())
    std = float(arr.std())
    if mean < 6.0 and std < 3.0:
        return False, f"nearly black (mean={mean:.1f} std={std:.1f})"
    if std < 1.5:
        return False, f"flat/dead frame (mean={mean:.1f} std={std:.1f})"
    return True, f"mean={mean:.1f} std={std:.1f}"


class LiveCamera:
    """Picamera2 preview stream — matches Led-faces camera_preview.py init."""

    def __init__(
        self,
        width: int,
        height: int,
        *,
        warmup_frames: int = 3,
        camera_index: Optional[int] = None,
    ):
        try:
            from picamera2 import Picamera2
        except ImportError as exc:
            raise CameraError(
                "picamera2 is not installed — run: sudo apt install -y python3-picamera2"
            ) from exc

        if not Picamera2.global_camera_info():
            raise CameraError(probe_camera())

        # Use default camera like reference camera_preview.py
        self._picam2 = Picamera2() if camera_index is None else Picamera2(int(camera_index))
        self._width = width
        self._height = height

        try:
            full_res = self._picam2.sensor_resolution
            config = self._picam2.create_preview_configuration(
                main={"size": (width, height)},
                raw={"size": full_res},
            )
        except Exception:
            config = self._picam2.create_preview_configuration(
                main={"size": (width, height)},
            )

        self._picam2.configure(config)
        self._picam2.start()
        time.sleep(0.5)

        try:
            full_w, full_h = self._picam2.sensor_resolution
            self._picam2.set_controls({"ScalerCrop": (0, 0, full_w, full_h)})
        except Exception:
            pass

        for _ in range(max(0, warmup_frames)):
            try:
                self._picam2.capture_array()
            except Exception:
                break
            time.sleep(0.05)

    def capture_rgb(self):
        frame = self._picam2.capture_array()
        return _to_rgb_array(frame, self._width, self._height)

    def close(self) -> None:
        try:
            self._picam2.stop()
        except Exception:
            pass
        try:
            self._picam2.close()
        except Exception:
            pass
