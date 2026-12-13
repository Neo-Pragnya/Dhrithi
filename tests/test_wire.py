"""DHR-WIRE through the public Python API."""

from __future__ import annotations

import dhrithi
from tests.fixtures import wire


def test_dhr_wire_ac02_observe_only_receipt_passes_shape_but_fails_preventive_coverage() -> None:
    """DHR-WIRE-AC02: a shape-valid observe-only receipt for a mandatory preventive rule."""
    receipt = wire("receipt")
    receipt["coverage"][0]["mode"] = "observe"
    assert dhrithi.validate(receipt).valid
    report = dhrithi.assess_coverage(wire("contract"), receipt, dhrithi.DeploymentRef("guide-canary-01"))
    assert report.status is dhrithi.CoverageStatus.INSUFFICIENT_COVERAGE
    assert report.preventive is not None and (report.preventive.covered, report.preventive.total) == (0, 1)
