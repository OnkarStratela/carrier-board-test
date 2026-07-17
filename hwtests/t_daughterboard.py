"""Test 12: Daughter cable — dependent on power, ethernet, and USB sub-tests."""

from __future__ import annotations

from . import common as C


def test_daughter_cable(ctx):
    cfg = ctx.cfg("daughter_cable")
    res = C.Result("daughter_cable", "12. Daughter cable")
    depends = cfg.get("depends_on", ["power_switch", "ethernet", "usb_ports"])

    missing = []
    failed = []
    passed = []

    labels = {
        "power_switch": "power adapter (via power switch)",
        "ethernet": "ethernet on daughter board",
        "usb_ports": "USB sockets on daughter board",
    }

    sequential = ctx.config.get("general", {}).get("sequential", False)

    for key in depends:
        prior = ctx.test_results.get(key)
        label = labels.get(key, key)
        if prior is None:
            missing.append(label)
            if sequential:
                res.warn(f"{label}: not run yet — run tests in sequence")
        elif prior.status == C.FAIL:
            failed.append(label)
            if sequential:
                res.fail(f"{label}: prior test FAILED")
        elif prior.status in (C.PASS, C.WARN, C.SKIP):
            passed.append(label)
            res.ok(f"{label}: OK ({prior.status})")

    if missing and sequential:
        res.warn("run power switch, ethernet, and USB tests first")
        if ctx.interactive:
            ans = C.confirm(
                "Some dependency tests were not run. Still confirm daughter cable "
                "(power adapter, ethernet, USB sockets) is seated correctly?",
                ctx.interactive,
            )
            if ans is True:
                res.ok("operator confirmed daughter cable seating")
            elif ans is False:
                res.fail("operator rejected daughter cable")
        return res.finalize()

    if failed and sequential:
        res.fail("daughter cable may be faulty — one or more daughter-board functions failed")
        return res.finalize()

    if missing and not sequential:
        res.info("dependency tests not all run — operator visual check only")

    if passed and not failed:
        res.ok("daughter-board functions OK — ribbon cable is conducting")
    if ctx.interactive:
        C.visual_check(
            res,
            "Confirm the daughter cable is properly seated (power adapter, ethernet, USB sockets)?",
            ctx.interactive,
        )

    return res.finalize()
