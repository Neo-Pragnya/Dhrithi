"""The shipped SLO schemas agree with the Rust core: requests accept what the core accepts and
reject the same shape errors; results describe every output of the public API."""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

import dhrithi
from dhrithi._signals import call
from tests.schema_agreement import check_agreement, mutate, raises_validation, shape_negatives
from tests.signals_fixtures import slo_alert, slo_experiment, slo_series, slo_window

Doc = dict[str, Any]


def _with(doc: Doc, path: str, value: Any) -> Doc:
    return mutate(doc, path, value)  # type: ignore[no-any-return]


def _without(doc: Doc, path: str) -> Doc:
    return mutate(doc, path, delete=True)  # type: ignore[no-any-return]


def _extra(doc: Doc, path: str) -> Doc:
    """A copy with an unknown field added to the object at dotted ``path``."""
    out = copy.deepcopy(doc)
    cur: Any = out
    for p in path.split("."):
        cur = cur[int(p)] if isinstance(cur, list) else cur[p]
    cur["unexpected_field"] = 1
    return out


def _negatives(doc: Doc, *, required: str, typed: str) -> list[Doc]:
    return shape_negatives(doc, required=required, typed=typed)


# ── request examples ────────────────────────────────────────────────────────────────────────────


def window_requests() -> list[Doc]:
    fine_objective = slo_window(10, 0)
    fine_objective["objective"] = "0.999999999999999999"
    long_ids = slo_window(1000, 1000)
    long_ids["window"]["window_id"] = "w@prod/eu-1_5m." + "x" * 100
    long_ids["definition"]["eligibility"] = ""
    return [
        slo_window(1000, 6),  # evaluated
        slo_window(0, 0),  # zero traffic
        slo_window(1000, 6, version=1),  # definition version mismatch
        fine_objective,  # 18 fractional digits
        long_ids,
    ]


def alert_requests() -> list[Doc]:
    either_insufficient = slo_alert("either", (0, 0), (1000, 1))
    integer_threshold = slo_alert("both", (10000, 144), (10000, 144))
    integer_threshold["policy"]["short_threshold"] = "6"
    integer_threshold["policy"]["long_threshold"] = "0"
    mismatch = slo_alert("both", (1000, 20), (1000, 20))
    mismatch["short"]["sli_version"] = 7
    return [
        slo_alert("both", (1000, 1), (1000, 20)),  # clear
        slo_alert("either", (1000, 1), (1000, 20)),  # firing
        slo_alert("both", (1000, 20), (1000, 20)),  # firing
        slo_alert("both", (0, 0), (1000, 20)),  # insufficient traffic under both
        either_insufficient,  # insufficient traffic under either
        integer_threshold,
        mismatch,
    ]


def experiment_requests() -> list[Doc]:
    aborted = slo_experiment()
    incomplete = slo_experiment()
    incomplete["observations"] = [o for o in incomplete["observations"] if o["outcome"] == "good"]
    completed = slo_experiment()
    completed["stop"] = {"max_misses": 100}
    completed["cohorts"] = [
        {"cohort_id": "treatment", "requests": ["t1", "t2"]},
        {"cohort_id": "control", "requests": ["c1"]},
        {"cohort_id": "empty", "requests": []},
    ]
    completed["observations"] = [
        {"request_id": "t1", "outcome": "miss"},
        {"request_id": "c1", "outcome": "good"},
        {"request_id": "t2", "outcome": "good"},
    ]
    after_stop = slo_experiment()
    after_stop["stop"] = {"max_misses": 1}
    nothing_observed = slo_experiment()
    nothing_observed["observations"] = []
    return [aborted, incomplete, completed, after_stop, nothing_observed]


def fixture_requests() -> list[Doc]:
    def req(*cases: tuple[str, str]) -> Doc:
        return {
            "schema": "dhrithi.slo-fixtures/1",
            "suite_id": "guide-ci",
            "revision": "rel-7",
            "cases": [{"case_id": c, "verdict": v} for c, v in cases],
        }

    return [
        req(("recovered", "pass"), ("late", "fail")),  # fail
        req(("recovered", "pass")),  # pass
        req(("recovered", "pass"), ("flaky", "unknown")),  # inconclusive
        req(("a", "fail"), ("b", "unknown"), ("c", "pass")),
    ]


def series_requests() -> list[Doc]:
    return [
        slo_series([[1000, 6], [0, 0], [3, 1], [10_000, 60]]),
        slo_series([[0, 0]]),  # zero traffic only
        slo_series([[9007199254740991, 9007199254740991]]),
    ]


# ── requests ────────────────────────────────────────────────────────────────────────────────────


def test_slo_window_request() -> None:
    base = slo_window(1000, 6)
    rejected = [
        *_negatives(base, required="objective", typed="window"),
        _extra(base, "definition"),
        _extra(base, "window"),
        _without(base, "window.bad"),
        _without(base, "definition.good_event"),
        _with(base, "window.eligible", -1),
        _with(base, "window.sli_version", 0),
        _with(base, "window.eligible", "1000"),
        _with(base, "window.start", "2026-01-01 00:00:00Z"),
        _with(base, "window.revision", "-rel"),
        _with(base, "definition.eligibility", None),
        *(_with(base, "objective", o) for o in ["1", "0", "0.0", "1.5", ".9", "0.", "99.9%"]),
        _with(base, "objective", "0." + "9" * 19),
        _with(base, "objective", 0.999),
    ]
    check_agreement(
        "dhrithi.slo-window/1",
        window_requests(),
        rejected,
        raises_validation(dhrithi.evaluate_slo_window),
    )


def test_slo_alert_request() -> None:
    base = slo_alert("both", (1000, 1), (1000, 20))
    rejected = [
        *_negatives(base, required="policy", typed="short"),
        _extra(base, "policy"),
        _extra(base, "long"),
        _without(base, "policy.require"),
        _with(base, "policy.require", "all"),
        _with(base, "policy.short_threshold", "14.4x"),
        _with(base, "policy.long_threshold", 14.4),
        _with(base, "policy.version", 0),
        _with(base, "policy.policy_id", ""),
        _with(base, "objective", "1.000"),
    ]
    check_agreement(
        "dhrithi.slo-alert/1",
        alert_requests(),
        rejected,
        raises_validation(dhrithi.evaluate_alert),
    )


def test_slo_experiment_request() -> None:
    base = slo_experiment()
    rejected = [
        *_negatives(base, required="cohorts", typed="observations"),
        _extra(base, "stop"),
        _extra(base, "cohorts.0"),
        _extra(base, "observations.0"),
        _with(base, "environment", "production"),
        _with(base, "clock", "wall"),
        _with(base, "stop.max_misses", 0),
        _with(base, "cohorts", []),
        _with(base, "cohorts.0.requests", ["t1", "t1"]),
        _with(base, "observations.0.outcome", "timeout"),
        _without(base, "observations.0.request_id"),
        _with(base, "observations.0.request_id", "has space"),
    ]
    check_agreement(
        "dhrithi.slo-experiment/1",
        experiment_requests(),
        rejected,
        raises_validation(dhrithi.evaluate_experiment),
    )


def test_slo_fixtures_request() -> None:
    base = fixture_requests()[0]
    rejected = [
        *_negatives(base, required="suite_id", typed="cases"),
        _extra(base, "cases.0"),
        _with(base, "cases", []),
        _with(base, "cases.0.verdict", "skipped"),
        _without(base, "cases.1.case_id"),
        _with(base, "revision", 7),
    ]
    check_agreement(
        "dhrithi.slo-fixtures/1",
        fixture_requests(),
        rejected,
        raises_validation(dhrithi.evaluate_fixture_quality),
    )


def test_slo_series_request() -> None:
    base = slo_series([[1000, 6], [0, 0]])
    rejected = [
        *_negatives(base, required="windows", typed="definition"),
        _extra(base, "definition"),
        _with(base, "windows", []),
        _with(base, "windows.0", [1000]),
        _with(base, "windows.0", [1000, 6, 1]),
        _with(base, "windows.0", [-1, 0]),
        _with(base, "windows.0", ["1000", "6"]),
        _with(base, "windows.0", {"eligible": 1000, "bad": 6}),
        _with(base, "objective", "0.999.9"),
    ]
    check_agreement(
        "dhrithi.slo-series/1",
        series_requests(),
        rejected,
        raises_validation(dhrithi.evaluate_slo_series),
    )


# ── results ─────────────────────────────────────────────────────────────────────────────────────


def _outputs(fn: Callable[[Doc], Any], requests: list[Doc]) -> list[Doc]:
    return [dict(fn(r).raw) for r in requests]


def _reached(docs: list[Doc], key: str, expected: set[Any]) -> None:
    assert {d[key] for d in docs} == expected


def test_slo_window_result() -> None:
    # The public result's ``raw`` holds the window part only; the record is the native output.
    outs: list[Doc] = [call("slo_window", r) for r in window_requests()]
    _reached(outs, "status", {"evaluated", "insufficient_traffic", "definition_mismatch"})
    assert outs[3]["allowed_fraction"]["denominator"] is None  # 10^18 is beyond the safe range
    base = outs[0]
    rejected = [
        *_negatives(base, required="burn_rate", typed="window"),
        _extra(base, "window"),
        _extra(base, "window.counts"),
        _extra(base, "burn_rate"),
        _extra(outs[1], "window.reasons.0"),
        _without(base, "window.counted_under"),
        _without(base, "objective.reduced"),
        _with(base, "status", "ok"),
        _with(base, "result_type", "experiment_stop_condition"),
        _with(base, "burn_rate", "6"),
        _with(base, "window.counted_under", "guide-good"),
        _with(outs[1], "window.reasons.0.code", "no_traffic"),
        _with(base, "definition.sha256", "ABC"),
    ]
    check_agreement("dhrithi.slo-window-result/1", outs, rejected, None)


def test_slo_alert_result() -> None:
    outs = _outputs(dhrithi.evaluate_alert, alert_requests())
    _reached(outs, "condition", {"firing", "clear", "insufficient_traffic"})
    assert any(o["short"]["breach"] is None for o in outs)
    base = outs[0]
    rejected = [
        *_negatives(base, required="condition", typed="policy"),
        _extra(base, "policy"),
        _extra(base, "short"),
        _extra(base, "long.window"),
        _extra(base, "long.window.burn_rate"),
        _without(base, "short.breach"),
        _with(base, "condition", "pending"),
        _with(base, "policy.require", "any"),
        _with(base, "policy.breach_rule", "threshold < burn_rate"),
        _with(base, "short.breach", "false"),
        _with(base, "long.threshold", 14.4),
        _with(base, "long.window.status", "unknown"),
    ]
    check_agreement("dhrithi.slo-alert-result/1", outs, rejected, None)


def test_slo_experiment_result() -> None:
    outs = _outputs(dhrithi.evaluate_experiment, experiment_requests())
    _reached(outs, "status", {"aborted", "completed", "incomplete"})
    base = outs[0]
    rejected = [
        *_negatives(base, required="cohorts", typed="truncated"),
        _extra(base, "abort"),
        _extra(base, "stop_condition"),
        _extra(base, "cohorts.treatment"),
        _without(base, "cohorts.treatment.not_exposed"),
        _without(base, "abort.at_request"),
        _with(base, "status", "stopped"),
        _with(base, "abort.reason", "timeout"),
        _with(base, "abort", False),
        _with(base, "environment", "production"),
        _with(base, "cohorts.treatment.exposed", -1),
        _with(base, "cohorts", {}),
    ]
    check_agreement("dhrithi.slo-experiment-result/1", outs, rejected, None)


def test_slo_fixture_quality() -> None:
    outs = _outputs(dhrithi.evaluate_fixture_quality, fixture_requests())
    _reached(outs, "status", {"pass", "fail", "inconclusive"})
    base = outs[0]
    rejected = [
        *_negatives(base, required="counts", typed="suite_id"),
        _extra(base, "counts"),
        _without(base, "counts.unknown"),
        _with(base, "status", "passed"),
        _with(base, "measures", "production_slo"),
        _with(base, "production_slo", "measured"),
        _with(base, "counts.total", "2"),
        _with(base, "failed", [1]),
    ]
    check_agreement("dhrithi.slo-fixture-quality/1", outs, rejected, None)


def test_slo_series_result() -> None:
    outs = _outputs(dhrithi.evaluate_slo_series, series_requests())
    assert {b is None for o in outs for b in o["burn_rate"]} == {True, False}
    base = outs[0]
    rejected = [
        *_negatives(base, required="burn_rate", typed="windows"),
        _extra(base, "definition"),
        _extra(base, "allowed_fraction"),
        _without(base, "insufficient_traffic"),
        _with(base, "result_type", "offline_fixture_quality"),
        _with(base, "burn_rate", []),
        _with(base, "burn_rate.0", 6),
        _with(base, "burn_rate.0", "6.0"),
        _with(base, "objective.decimal", 0.999),
    ]
    check_agreement("dhrithi.slo-series-result/1", outs, rejected, None)
