"""Test 3: Display (HDMI) — detect output + resolution, confirm picture and touch."""

from __future__ import annotations

import glob
import os

from . import common as C


def _drm_status(res: C.Result):
    connectors = sorted(glob.glob("/sys/class/drm/card*-*"))
    if not connectors:
        return None
    any_connected = False
    for conn in connectors:
        name = os.path.basename(conn)
        status = C.read_text(os.path.join(conn, "status")) or "unknown"
        enabled = C.read_text(os.path.join(conn, "enabled")) or ""
        if status == "connected":
            any_connected = True
            modes = C.read_text(os.path.join(conn, "modes")) or ""
            first_mode = modes.splitlines()[0] if modes else "?"
            res.ok(f"{name}: connected — {first_mode} (enabled={enabled})")
            res.set_detail("resolution", first_mode)
        else:
            res.info(f"{name}: {status}")
    return any_connected


def test_display(ctx):
    res = C.Result("display", "3. Display (HDMI)")

    if not C.is_raspberry_pi():
        res.skip("not running on a Raspberry Pi")
        return res.finalize()

    connected = _drm_status(res)

    if connected is True:
        res.ok("HDMI/DRM output detected")
    elif connected is False:
        res.warn("no connected display — check HDMI cable and power")
    else:
        res.info("DRM status unavailable")

    C.visual_check(
        res,
        "Is the picture showing correctly on the display AND does touch respond?",
        ctx.interactive,
    )

    return res.finalize()
