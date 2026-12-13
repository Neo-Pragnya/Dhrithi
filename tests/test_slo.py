"""DHR-SLO through the public Python API."""

from __future__ import annotations

import json
from fractions import Fraction

import pytest

import dhrithi
from dhrithi import AlertCondition, ExperimentStatus, SloWindowStatus, VerdictStatus
from tests.signals_fixtures import slo_alert, slo_experiment, slo_series, slo_window


def test_dhr_slo_ac01_six_bad_of_one_thousand_burns_at_six() -> None:
    r = dhrithi.evaluate_slo_window(slo_window(1000, 6))
    assert r.status is SloWindowStatus.EVALUATED
    assert r.burn_rate is not None
    assert r.burn_rate.reduced == "6"
    assert r.burn_rate.fraction() == 6
    assert (r.bad, r.eligible) == (6, 1000)
    assert r.raw["bad_fraction"]["denominator"] == 1000
    assert len(r.definition_sha256) == 64


def test_dhr_slo_ac02_zero_eligible_requests_have_no_burn_rate() -> None:
    r = dhrithi.evaluate_slo_window(slo_window(0, 0))
    assert r.status is SloWindowStatus.INSUFFICIENT_TRAFFIC
    assert r.burn_rate is None
    assert r.eligible == 0


def test_definition_version_is_pinned() -> None:
    r = dhrithi.evaluate_slo_window(slo_window(1000, 6, version=1))
    assert r.status is SloWindowStatus.DEFINITION_MISMATCH
    assert r.burn_rate is None
    with pytest.raises(dhrithi.ValidationError) as info:
        dhrithi.evaluate_slo_window(slo_window(5, 6))
    assert info.value.code == "out_of_range"


def test_dhr_slo_ac03_short_clears_long_breaches_both_policy_clears() -> None:
    d = dhrithi.evaluate_alert(slo_alert("both", (1000, 1), (1000, 20)))
    assert (d.short_breach, d.long_breach) == (False, True)
    assert d.condition is AlertCondition.CLEAR
    assert (d.policy_id, d.policy_version, d.require) == ("page-fast", 3, "both")
    assert d.long.burn_rate is not None and d.long.burn_rate.reduced == "20"
    either = dhrithi.evaluate_alert(slo_alert("either", (1000, 1), (1000, 20)))
    assert either.condition is AlertCondition.FIRING
    assert either.long.raw == d.long.raw  # thresholds move the decision, not the counts
    combos = {
        (s, lo): dhrithi.evaluate_alert(
            slo_alert("both", (1000, 20 if s else 1), (1000, 20 if lo else 1))
        ).condition
        for s in (False, True)
        for lo in (False, True)
    }
    assert combos == {
        (False, False): AlertCondition.CLEAR,
        (False, True): AlertCondition.CLEAR,
        (True, False): AlertCondition.CLEAR,
        (True, True): AlertCondition.FIRING,
    }
    assert d.to_json()["schema"] == "dhrithi.slo-alert-result/1"


def test_alert_breach_is_inclusive_at_the_threshold() -> None:
    """A burn rate equal to the threshold fires (144 bad of 10000 at 99.9% burns at exactly 14.4)."""
    at = dhrithi.evaluate_alert(slo_alert("both", (10000, 144), (10000, 144)))
    assert at.short.burn_rate is not None and at.short.burn_rate.decimal == "14.4"
    assert (at.short_breach, at.long_breach) == (True, True)
    assert at.condition is AlertCondition.FIRING
    assert at.raw["policy"]["breach_rule"] == "threshold <= burn_rate"
    below = dhrithi.evaluate_alert(slo_alert("both", (10000, 143), (10000, 143)))
    assert (below.short_breach, below.long_breach) == (False, False)
    assert below.condition is AlertCondition.CLEAR


def test_dhr_slo_ac04_aborted_experiment_reports_exposed_cohort_and_reason() -> None:
    e = dhrithi.evaluate_experiment(slo_experiment())
    assert e.status is ExperimentStatus.ABORTED
    assert e.abort_reason == "max_misses_reached"
    assert e.abort_at_request == "t3"
    assert (e.planned, e.exposed, e.truncated) == (20, 5, True)
    assert e.cohorts["treatment"].exposed_requests == ("t1", "t2", "t3")
    assert e.cohorts["treatment"].miss == 2
    assert e.cohorts["control"].exposed == 2
    assert len(e.cohorts["control"].not_exposed) == 8
    assert e.to_json()["result_type"] == "experiment_stop_condition"


def test_completed_and_incomplete_experiments() -> None:
    req = slo_experiment()
    req["observations"] = [o for o in req["observations"] if o["outcome"] == "good"]
    e = dhrithi.evaluate_experiment(req)
    assert e.status is ExperimentStatus.INCOMPLETE
    assert e.abort_reason is None


def test_fixture_quality_is_its_own_result_type() -> None:
    q = dhrithi.evaluate_fixture_quality(
        {
            "schema": "dhrithi.slo-fixtures/1",
            "suite_id": "guide-ci",
            "revision": "rel-7",
            "cases": [
                {"case_id": "recovered", "verdict": "pass"},
                {"case_id": "late", "verdict": "fail"},
            ],
        }
    )
    assert q.status is VerdictStatus.FAIL
    assert (q.passed, q.failed, q.unknown, q.total) == (1, 1, 0, 2)
    assert q.failed_cases == ("late",)
    assert q.raw["production_slo"] == "not_measured"


def test_series_burn_rates_match_exact_fractions() -> None:
    windows = [[1000, 6], [0, 0], [3, 1], [10_000, 60]]
    r = dhrithi.evaluate_slo_series(json.dumps(slo_series(windows)).encode())
    allowed = 1 - Fraction("0.999")
    expected = [None if e == 0 else str(Fraction(b, e) / allowed) for e, b in windows]
    assert list(r.burn_rate) == expected
    assert r.insufficient_traffic == 1
    assert r.windows == 4


@pytest.mark.parametrize("objective", ["1", "0", "1.5", "99.9%", "0.9e1"])
def test_objective_must_be_an_exact_fraction_below_one(objective: str) -> None:
    req = slo_window(1000, 6)
    req["objective"] = objective
    with pytest.raises(dhrithi.ValidationError):
        dhrithi.evaluate_slo_window(req)
