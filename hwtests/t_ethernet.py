"""Test 10: Ethernet — interface, link, IP, ping."""

from __future__ import annotations

import glob
import os

from . import common as C


def _resolve_iface(cfg_iface: str) -> tuple[str, str]:
    base = f"/sys/class/net/{cfg_iface}"
    if os.path.isdir(base):
        return cfg_iface, base
    candidates = [n for n in glob.glob("/sys/class/net/*")
                  if os.path.basename(n).startswith(("eth", "end", "enx"))]
    if candidates:
        iface = os.path.basename(candidates[0])
        return iface, candidates[0]
    return cfg_iface, base


def test_ethernet(ctx):
    cfg = ctx.cfg("ethernet")
    res = C.Result("ethernet", "10. Ethernet")

    iface, base = _resolve_iface(cfg.get("interface", "eth0"))
    if not os.path.isdir(base):
        res.info("no ethernet interface found")
        res.set_detail("link_up", False)
        if ctx.interactive:
            C.visual_check(
                res,
                "No ethernet detected — confirm OK?",
                ctx.interactive,
                fail_on_no=False,
            )
        else:
            res.ok("no ethernet")
        return res.finalize()

    res.info(f"interface: {iface}")
    mac = C.read_text(f"{base}/address")
    if mac:
        res.info(f"MAC: {mac}")

    operstate = C.read_text(f"{base}/operstate") or "unknown"
    carrier = C.read_text(f"{base}/carrier")
    res.info(f"operstate: {operstate}, carrier: {carrier}")

    link_up = carrier == "1" or operstate == "up"
    res.set_detail("link_up", link_up)

    if link_up:
        res.ok("ethernet link UP")
        speed = C.read_text(f"{base}/speed")
        if speed and speed.lstrip("-").isdigit() and int(speed) > 0:
            res.info(f"link speed: {speed} Mbps")
    else:
        res.info("ethernet link DOWN — no cable connected")

    ip_tool = C.which("ip")
    has_ip = False
    if ip_tool:
        rc, out = C.run([ip_tool, "-4", "-o", "addr", "show", iface])
        if rc == 0 and "inet " in out:
            for part in out.split():
                if part.count(".") == 3:
                    res.info(f"IPv4: {part}")
                    has_ip = True
                    break
        if not has_ip:
            res.info("no IPv4 address")

    host = cfg.get("ping_host", "8.8.8.8")
    ping = C.which("ping")
    if ping and link_up:
        rc, _ = C.run([ping, "-I", iface, "-c", "2", "-W", "2", host], timeout=12)
        if rc == 0:
            res.ok(f"ping to {host} succeeded")
        else:
            res.warn(f"ping to {host} failed (link up but no route)")

    if ctx.interactive:
        if link_up:
            C.visual_check(
                res,
                "Ethernet is connected and working — confirm?",
                ctx.interactive,
            )
        else:
            C.visual_check(
                res,
                "No ethernet cable connected — confirm OK?",
                ctx.interactive,
                fail_on_no=False,
            )

    return res.finalize()
