"""Test 8: Daughter board (connected via ribbon cable).

Returns SEVERAL results, because the daughter board carries multiple things:
  8a. Ethernet cable / port
  8b. Two extra USB ports
  8c. Power cable

The ribbon cable itself cannot be probed directly - but if the daughter board's
ethernet/USB/power all work, the ribbon is conducting fine. So the ribbon result
is derived from the sub-tests.
"""

from __future__ import annotations

import glob
import os
import time

from . import common as C


# ── 8a. Ethernet ────────────────────────────────────────────
def _test_ethernet(ctx):
    cfg = ctx.cfg("ethernet")
    res = C.Result("ethernet", "8a. Ethernet cable / port")
    iface = cfg.get("interface", "eth0")
    base = f"/sys/class/net/{iface}"

    if not os.path.isdir(base):
        # maybe a different name (end0 on some Pi 5 images)
        candidates = [n for n in glob.glob("/sys/class/net/*")
                      if os.path.basename(n).startswith(("eth", "end", "enx"))]
        if candidates:
            iface = os.path.basename(candidates[0])
            base = candidates[0]
            res.info(f"configured interface not found; using detected '{iface}'")
        else:
            res.fail(f"no ethernet interface found (looked for '{cfg.get('interface', 'eth0')}')")
            return res.finalize()

    res.info(f"interface: {iface}")
    mac = C.read_text(f"{base}/address")
    if mac:
        res.info(f"MAC: {mac}")

    operstate = C.read_text(f"{base}/operstate") or "unknown"
    carrier = C.read_text(f"{base}/carrier")
    res.info(f"operstate: {operstate}, carrier: {carrier}")

    if carrier == "1" or operstate == "up":
        res.ok("ethernet link is UP (cable connected)")
    else:
        res.warn("ethernet link is DOWN - is the cable plugged in to a live port?")

    speed = C.read_text(f"{base}/speed")
    if speed and speed.lstrip("-").isdigit() and int(speed) > 0:
        res.info(f"link speed: {speed} Mbps")

    # IP address
    ip_tool = C.which("ip")
    if ip_tool:
        rc, out = C.run([ip_tool, "-4", "-o", "addr", "show", iface])
        if rc == 0 and "inet " in out:
            for part in out.split():
                if part.count(".") == 3:
                    res.ok(f"has IPv4 address: {part}")
                    break
        else:
            res.info("no IPv4 address assigned (DHCP not leased?)")

    # Connectivity ping (best effort)
    host = cfg.get("ping_host", "8.8.8.8")
    ping = C.which("ping")
    if ping and (carrier == "1" or operstate == "up"):
        rc, _ = C.run([ping, "-I", iface, "-c", "2", "-W", "2", host], timeout=12)
        if rc == 0:
            res.ok(f"ping to {host} via {iface} succeeded")
        else:
            res.warn(f"ping to {host} via {iface} failed (link up but no route/internet)")

    return res.finalize()


# ── 8b. Extra USB ports ─────────────────────────────────────
def _list_usb(res):
    lsusb = C.which("lsusb")
    devices = []
    if lsusb:
        rc, out = C.run([lsusb])
        if rc == 0:
            for line in out.splitlines():
                # skip root hubs for the "device" count but still show them
                devices.append(line)
        return out, devices
    # Fallback: count via sysfs
    syspaths = glob.glob("/sys/bus/usb/devices/*/product")
    for p in syspaths:
        name = C.read_text(p)
        if name:
            devices.append(name)
    return "\n".join(devices), devices


def _test_usb(ctx):
    cfg = ctx.cfg("usb_ports")
    res = C.Result("usb_ports", "8b. Extra USB ports")

    out, devices = _list_usb(res)
    if not devices:
        res.warn("could not enumerate USB (lsusb missing and no sysfs entries)")
        return res.finalize()

    non_hub = [d for d in devices if "root hub" not in d.lower() and "hub" not in d.lower()]
    res.info(f"USB devices currently attached: {len(non_hub)} (excluding hubs)")
    for d in devices:
        res.info(f"  {d}")

    expected = cfg.get("expected_extra_ports", 2)

    if ctx.interactive:
        res.info(f"Now we will verify the {expected} extra USB port(s) on the daughter board.")
        baseline = set(_list_usb(res)[1])
        for n in range(1, expected + 1):
            input(f"   {C.CYAN}? Plug a USB device into EXTRA PORT #{n} (or move one there), "
                  f"then press Enter...{C.RESET}")
            time.sleep(1.5)
            now = set(_list_usb(res)[1])
            added = now - baseline
            removed = baseline - now
            if added:
                res.ok(f"port #{n}: detected new device -> {next(iter(added))}")
            elif removed:
                res.ok(f"port #{n}: detected device removal (port is live)")
            elif now != baseline:
                res.ok(f"port #{n}: USB topology changed (port is live)")
            else:
                res.warn(f"port #{n}: no change detected - port may be dead or device not seated")
            baseline = now
    else:
        res.info("non-interactive: listed devices only; cannot verify individual ports")
        res.warn(f"manual check needed: confirm both {expected} extra USB ports enumerate a device")

    return res.finalize()


# ── 8c. Power cable ─────────────────────────────────────────
def _test_power_cable(ctx):
    res = C.Result("power_cable", "8c. Power cable")
    cmd = C.which("vcgencmd")
    if not cmd:
        res.warn("vcgencmd not available; cannot read power/voltage status")
        return res.finalize()

    rc, out = C.run([cmd, "get_throttled"])
    if rc == 0 and "=" in out:
        try:
            val = int(out.split("=")[1], 16)
        except ValueError:
            val = -1
        if val == 0:
            res.ok("no under-voltage/throttle flags - power delivery is solid")
        elif val > 0:
            if val & 0x1:
                res.fail(f"UNDER-VOLTAGE NOW ({out}) - suspect the power cable/supply")
            elif val & 0x10000:
                res.warn(f"under-voltage occurred since boot ({out}) - intermittent power?")
            else:
                res.info(f"throttle status: {out}")
    # Core voltage reading for reference
    rc, volts = C.run([cmd, "measure_volts", "core"])
    if rc == 0 and "=" in volts:
        res.info(f"core voltage: {volts.split('=')[1]}")

    return res.finalize()


# ── Orchestrating the daughter board (returns a list) ───────
def test_daughterboard(ctx):
    results = []

    eth = _test_ethernet(ctx) if ctx.cfg("ethernet").get("enabled", True) else None
    usb = _test_usb(ctx) if ctx.cfg("usb_ports").get("enabled", True) else None
    pwr = _test_power_cable(ctx) if ctx.cfg("power_cable").get("enabled", True) else None

    # 8 / ribbon: derived from whether the daughter-board functions work.
    ribbon = C.Result("daughter_ribbon", "8. Daughter board ribbon cable")
    sub = [r for r in (eth, usb, pwr) if r is not None]
    fails = [r for r in sub if r.status == C.FAIL]
    if not sub:
        ribbon.skip("all daughter-board sub-tests disabled")
    elif fails:
        ribbon.fail("one or more daughter-board functions failed ("
                    + ", ".join(r.label for r in fails)
                    + ") - check the ribbon cable seating/orientation")
    else:
        ribbon.ok("daughter-board functions responded - ribbon cable is conducting")
    results.append(ribbon.finalize())

    for r in (eth, usb, pwr):
        if r is not None:
            results.append(r)
    return results
