"""DHR-COMPILE through the public Python API."""

from __future__ import annotations

from typing import Any

import pytest

import dhrithi
from tests.fixtures import FIXTURE_DIGEST, wire

DEPLOYMENT = dhrithi.DeploymentRef("guide-canary-01")
CEILING = dhrithi.Obligation(
    rule_id="retrieval-attempt-ceiling",
    source="GUIDE-17",
    operation="retrieve",
    bound=dhrithi.Bound("<=", 3),
)
GUIDE = dhrithi.RequirementSet("guide-agent", (dhrithi.Source("GUIDE-17", "r7"),), (CEILING,))


def target(**over: Any) -> dict[str, Any]:
    cap = {
        "operation": "retrieve",
        "scope": "root_run",
        "unit": "reserved_attempts",
        "enforcement_point": "before_dispatch",
        "modes": ["enforce", "observe"],
    }
    cap.update(over)
    return {"target_id": "mock-runtime", "version": "1.0.0", "capabilities": [cap]}


def test_compiled_fixture_requirement_equals_the_wire_bundle() -> None:
    bundle = dhrithi.compile_contract(GUIDE, dhrithi.ReleaseRef("guide-r7"))
    assert bundle.bundle == wire("contract")
    assert bundle.bundle_sha256 == FIXTURE_DIGEST
    assert dhrithi.content_digest(bundle) == FIXTURE_DIGEST


def test_dhr_compile_ac01_third_reservation_is_admissible_at_the_compiled_ceiling() -> None:
    """DHR-COMPILE-AC01: ceiling 3 compiled for a root-run pre-dispatch hook; used 2, request 1 → admit.

    The ceiling comes from the compiled bundle (an exclusive `< 4` resolves to the same inclusive 3).
    """
    for bound in (dhrithi.Bound("<=", 3), dhrithi.Bound("<", 4)):
        reqs = dhrithi.RequirementSet(
            GUIDE.subject,
            GUIDE.sources,
            (dhrithi.Obligation(**{**CEILING.__dict__, "bound": bound}),),
        )
        rule = dhrithi.compile_contract(reqs, "guide-r7").bundle["rules"][0]
        assert (rule["scope"], rule["enforcement_point"]) == ("root_run", "before_dispatch")
        d = dhrithi.evaluate_admission(2, 1, rule["limit_inclusive"])
        assert d.action is dhrithi.AdmissionAction.ADMIT_BEFORE_DISPATCH
        assert d.used_after == 3


def test_dhr_compile_ac02_completed_calls_target_is_unsupported_with_the_unit_named() -> None:
    """DHR-COMPILE-AC02: a target counting completed responses cannot enforce a reserved-attempt rule.

    Both views name the unit: the compile-to-target matrix and the coverage report (R04).
    """
    report = dhrithi.check_target(wire("contract"), target(unit="completed_calls"))
    assert not report.compatible
    row = report.rules[0]
    assert row.outcome is dhrithi.TargetOutcome.UNSUPPORTED
    assert row.mismatches == (
        dhrithi.TargetMismatch("unit", "reserved_attempts", "completed_calls"),
    )
    assert report.preventive == dhrithi.Ratio(0, 1)
    receipt = wire("receipt")
    receipt["coverage"][0]["unit"] = "completed_calls"
    cov = dhrithi.assess_coverage(wire("contract"), receipt, DEPLOYMENT)
    assert cov.status is dhrithi.CoverageStatus.INSUFFICIENT_COVERAGE
    assert cov.rules[0].mismatches == (
        dhrithi.Mismatch("unit", "reserved_attempts", "completed_calls"),
    )
    # R05: a worker-scoped counter is named as the scope mismatch.
    receipt = wire("receipt")
    receipt["coverage"][0]["scope"] = "worker"
    cov = dhrithi.assess_coverage(wire("contract"), receipt, DEPLOYMENT)
    assert [m.field for m in cov.rules[0].mismatches] == ["scope"]


def test_dhr_compile_ac03_duplicate_rule_ids_rejected_before_canonicalization() -> None:
    """DHR-COMPILE-AC03: two obligations with one rule ID → rejected before anything is emitted.

    The duplicate leads even when the second obligation also has a unit the profile cannot express.
    """
    second = dhrithi.Obligation(**{**CEILING.__dict__, "unit": "completed_calls"})
    reqs = dhrithi.RequirementSet(GUIDE.subject, GUIDE.sources, (CEILING, second))
    with pytest.raises(dhrithi.ValidationError) as exc:
        dhrithi.compile_contract(reqs, "guide-r7")
    assert exc.value.code == "duplicate_rule_id"
    assert {i.code for i in exc.value.issues} == {"duplicate_rule_id"}
    # The same applies to a bundle presented for validation or coverage.
    bundle = wire("contract")
    bundle["rules"].append(dict(bundle["rules"][0]))
    assert dhrithi.validate(bundle).codes == ("duplicate_rule_id",)


def test_dhr_compile_ac04_other_bundle_digest_is_incompatible_and_outside_the_numerator() -> None:
    """DHR-COMPILE-AC04: the right rule under another loaded digest (R03) or deployment (R06).

    Status identity_mismatch, every rule not_evaluated, preventive numerator 0 over the full
    denominator 1.
    """
    for field, value in (("bundle_sha256", "0" * 64), ("deployment_id", "guide-canary-02")):
        receipt = dict(wire("receipt"), **{field: value})
        report = dhrithi.assess_coverage(wire("contract"), receipt, DEPLOYMENT)
        assert report.status is dhrithi.CoverageStatus.IDENTITY_MISMATCH
        assert [r.field for r in report.reasons] == [field]
        assert report.preventive == dhrithi.Ratio(0, 1)
        assert all(r.assessment is dhrithi.RuleAssessment.NOT_EVALUATED for r in report.rules)


def test_bundle_changed_under_a_retained_digest_is_detected() -> None:
    """A rule edited after the receipt was issued no longer matches the receipt's loaded digest."""
    bundle = wire("contract")
    bundle["rules"][0]["limit_inclusive"] = 4
    report = dhrithi.assess_coverage(bundle, wire("receipt"), DEPLOYMENT)
    assert report.status is dhrithi.CoverageStatus.IDENTITY_MISMATCH


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"bound": {"limit": 3}}, "ambiguous_boundary"),
        ({"bound": {"comparison": ">=", "limit": 3}}, "unsupported_comparison"),
        ({"bound": {"comparison": "<", "limit": 0}}, "unsatisfiable_bound"),
        ({"source": "GUIDE-99"}, "unresolved_source"),
        ({"unit": "completed_calls"}, "unsupported_unit"),
        ({"scope": "worker"}, "unsupported_scope"),
        ({"enforcement_point": "after_dispatch"}, "unsupported_enforcement_point"),
        ({"mode": "observe"}, "unsupported_mode"),
    ],
)
def test_ambiguity_or_out_of_profile_obligation_fails_compilation(
    change: dict[str, Any], code: str
) -> None:
    obligation = {**CEILING.to_json(), **change}
    reqs = {**GUIDE.to_json(), "obligations": [obligation]}
    with pytest.raises(dhrithi.CompileError) as exc:
        dhrithi.compile_contract(reqs, "guide-r7")
    assert exc.value.code == code


def test_compilation_is_deterministic_and_order_independent() -> None:
    a = dhrithi.Obligation(**{**CEILING.__dict__, "rule_id": "a-rule"})
    b = dhrithi.Obligation(
        **{**CEILING.__dict__, "rule_id": "b-rule", "bound": dhrithi.Bound("<=", 7)}
    )
    one = dhrithi.compile_contract(dhrithi.RequirementSet("s", GUIDE.sources, (a, b)), "r")
    two = dhrithi.compile_contract(dhrithi.RequirementSet("s", GUIDE.sources, (b, a)), "r")
    assert one == two
    assert [r["rule_id"] for r in one.bundle["rules"]] == ["a-rule", "b-rule"]


def test_target_matrix_preventive_and_observation_only() -> None:
    assert dhrithi.check_target(wire("contract"), target()).compatible
    obs = dhrithi.check_target(
        wire("contract"), target(enforcement_point="after_export", modes=["observe"])
    )
    assert obs.rules[0].outcome is dhrithi.TargetOutcome.OBSERVATION_ONLY
    assert obs.observational == dhrithi.Ratio(1, 1)
    other = dhrithi.check_target(wire("contract"), target(operation="search"))
    assert other.rules[0].mismatches[0].field == "operation"


def test_requirement_set_takes_lists_as_documented_and_stays_hashable() -> None:
    """The documented form passes lists; the value is stored as tuples (frozen and hashable)."""
    from dhrithi import Bound, Obligation, ReleaseRef, RequirementSet, Source

    rs = RequirementSet(
        subject="guide-agent",
        sources=[Source("GUIDE-17", "r7")],
        obligations=[
            Obligation("retrieval-attempt-ceiling", "GUIDE-17", "retrieve", Bound("<=", 3))
        ],
    )
    assert isinstance(rs.sources, tuple) and isinstance(rs.obligations, tuple)
    assert hash(rs) == hash(RequirementSet("guide-agent", (rs.sources[0],), (rs.obligations[0],)))
    assert dhrithi.compile_contract(rs, ReleaseRef("guide-r7")).bundle_sha256.startswith("259b")
