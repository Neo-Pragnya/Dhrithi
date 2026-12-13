"""INT-QUALITY AC01-AC03 (hard-gate aggregation) and DHR-BUDGET-AC01 (admission boundary)."""

from __future__ import annotations

import pytest

import dhrithi
from dhrithi import AdmissionAction, CheckResult, VerdictStatus
from tests.fixtures import vectors


def test_int_quality_ac01_high_semantic_score_cannot_outrank_a_failed_hard_rule() -> None:
    """INT-QUALITY-AC01: a 0.99 relevance score plus one failed authorization check → fail.

    The score is carried through as advisory data and does not change the status.
    """
    v = dhrithi.aggregate_verdict(
        [CheckResult("authorized-revision", "fail"), CheckResult("deadline", "pass")],
        advisory=[dhrithi.Advisory("semantic-relevance", "0.99")],
    )
    assert v.status is VerdictStatus.FAIL
    assert v.failed == ("authorized-revision",)
    assert v.advisory == (dhrithi.Advisory("semantic-relevance", "0.99"),)
    # G02: a failure wins over missing evidence too; G03: all pass → pass.
    assert dhrithi.aggregate_verdict(["pass", "fail", "unknown"]).status is VerdictStatus.FAIL
    assert dhrithi.aggregate_verdict(["pass", "pass"]).status is VerdictStatus.PASS


def test_int_quality_ac02_missing_mandatory_evidence_is_inconclusive_naming_the_check() -> None:
    """INT-QUALITY-AC02: no proven violation, one check without evidence → inconclusive, named."""
    v = dhrithi.aggregate_verdict(
        [CheckResult("authorized-revision", "pass"), CheckResult("trace-complete", "unknown")]
    )
    assert v.status is VerdictStatus.INCONCLUSIVE
    assert v.missing == ("trace-complete",)
    assert v.passed == ("authorized-revision",) and v.total == 2
    g01 = dhrithi.aggregate_verdict(["pass", "unknown"])
    assert g01.status is VerdictStatus.INCONCLUSIVE and g01.missing == ("mandatory[1]",)


def test_int_quality_ac03_strict_comparator_mutant_fails_the_third_attempt_fixture() -> None:
    """INT-QUALITY-AC03: substituting `<` for the inclusive `<=` must break the third-attempt fixture.

    The real boundary passes D01 and D02; the mutant comparator, run against the same fixtures,
    disagrees on D01 (third of three attempts). The Rust core carries the same test against its
    own comparator (`int_quality_ac03_strict_mutant_fails_the_third_attempt_fixture`).
    """
    fixtures = [(v["input"], v["expected"]["action"]) for v in vectors("decision")]

    def real(c: int, n: int, limit: int) -> str:
        return dhrithi.evaluate_admission(c, n, limit).action.value

    def mutant(c: int, n: int, limit: int) -> str:
        return "admit_before_dispatch" if c + n < limit else "reject_before_dispatch"

    assert all(real(i["current"], i["increment"], i["limit"]) == want for i, want in fixtures)
    caught = [i for i, want in fixtures if mutant(i["current"], i["increment"], i["limit"]) != want]
    assert caught == [{"current": 2, "increment": 1, "limit": 3}]


def test_dhr_budget_ac01_admission_boundary_last_slot() -> None:
    """DHR-BUDGET-AC01 (admission part only): at used 3 of 3 a further reservation is rejected
    before dispatch and the used count stays 3; at used 2 the last slot is admitted (used 3).

    Not proven here: two workers racing for the last slot (that is the budget ledger's test, DHR-BUDGET-AC01).
    """
    rejected = dhrithi.evaluate_admission(3, 1, 3)
    assert rejected.action is AdmissionAction.REJECT_BEFORE_DISPATCH
    assert (rejected.admitted, rejected.used_after) == (False, 3)
    admitted = dhrithi.evaluate_admission(2, 1, 3)
    assert (admitted.admitted, admitted.used_after) == (True, 3)


@pytest.mark.parametrize(
    ("args", "code"),
    [((-1, 1, 3), "out_of_range"), ((0, 0, 3), "out_of_range"), ((0, 1, 2**53), "unsafe_integer")],
)
def test_admission_rejects_out_of_range_inputs(args: tuple[int, int, int], code: str) -> None:
    with pytest.raises(dhrithi.ValidationError) as exc:
        dhrithi.evaluate_admission(*args)
    assert exc.value.code == code


@pytest.mark.parametrize(
    ("mandatory", "code"),
    [
        ([], "empty_array"),
        (["maybe"], "invalid_value"),
        ([1], "invalid_type"),
        ([{"check_id": "a", "status": "pass"}] * 2, "duplicate_rule_id"),
    ],
)
def test_verdict_input_errors(mandatory: list[object], code: str) -> None:
    with pytest.raises(dhrithi.ValidationError) as exc:
        dhrithi.aggregate_verdict(mandatory)  # type: ignore[arg-type]
    assert exc.value.code == code


def test_advisory_values_must_be_exact_decimals() -> None:
    with pytest.raises(dhrithi.ValidationError) as exc:
        dhrithi.aggregate_verdict(["pass"], advisory=[{"name": "score", "value": "high"}])
    assert exc.value.code == "invalid_value"
