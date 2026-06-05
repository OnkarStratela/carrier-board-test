"""Test 9: Display (HDMI -> micro-HDMI).

Detects connected display outputs through whatever stack the image uses
(KMS/DRM via /sys/class/drm, kmsprint, wlr-randr, xrandr, or legacy tvservice),
reports the connected resolution, then asks the operator to confirm a picture.
"""

from __future__ import annotations

import glob
import os

from . import common as C


def _drm_status(res):
    """Read /sys/class/drm/*/status - the most reliable, dependency-free source."""
    connectors = sorted(glob.glob("/sys/class/drm/card*-*"))
    if not connectors:
        return None
    any_connected = False
    for conn in connectors:
        name = os.path.basename(conn)
        status = C.read_text(os.path.join(conn, "status")) or "unknown"
        enabled = C.read_text(os.path.join(conn, "enabled")) or ""
        # only report HDMI connectors prominently, but list all
        if status == "connected":
            any_connected = True
            modes = C.read_text(os.path.join(conn, "modes")) or ""
            first_mode = modes.splitlines()[0] if modes else "?"
            res.ok(f"{name}: CONNECTED (mode {first_mode}, enabled={enabled})")
        else:
            res.info(f"{name}: {status}")
    return any_connected


def _cli_modes(res):
    # wlr-randr (Wayland/labwc), xrandr (X), kmsprint, tvservice (legacy)
    for tool, args in (
        ("wlr-randr", []),
        ("kmsprint", []),
        ("tvservice", ["-s"]),
    ):
        path = C.which(tool)
        if path:
            rc, out = C.run([path, *args], timeout=10)
            if rc == 0 and out:
                res.info(f"{tool}: {out.splitlines()[0] if out else ''}")
                if tool == "tvservice" and "0x12000" in out:
                    res.info("tvservice reports HDMI active")
                return
    xr = C.which("xrandr")
    if xr and os.environ.get("DISPLAY"):
        rc, out = C.run([xr, "--query"], timeout=10)
        if rc == 0:
            for line in out.splitlines():
                if " connected" in line:
                    res.ok(f"xrandr: {line.strip()}")


def test_display(ctx):
    res = C.Result("display", "9. Display (HDMI)")

    if not C.is_raspberry_pi():
        res.skip("not running on a Raspberry Pi")
        return res.finalize()

    connected = _drm_status(res)
    _cli_modes(res)

    if connected is True:
        res.ok("at least one display output is connected")
    elif connected is False:
        res.warn("DRM reports no connected display - check the HDMI<->micro-HDMI cables "
                 "and that the display is powered on")
    else:
        res.info("could not read DRM connector status (headless image?)")

    C.visual_check(res,
                   "Is the picture showing correctly on the external display "
                   "(through the HDMI->micro-HDMI and C->micro-HDMI cables)?",
                   ctx.interactive)

    return res.finalize()
