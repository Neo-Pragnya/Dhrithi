"""The shipped observation-window schemas agree with the Rust core.

Requests: every accepted example passes both the schema and the core; every negative control is
rejected by both. Results: real outputs pass the schema; mutated outputs fail it.
"""

from __future__ import annotations

import copy
from typing import Any

import dhrithi
from tests.schema_agreement import check_agreement, mutate, raises_validation, shape_negatives
from tests.signals_fixtures import obs_events, obs_series, obs_window

# ── observation windows ──────────────────────────────────────────────────────────────────────────


def _window_requests() -> list[dict[str, Any]]:
    no_reset_key = obs_window()
    del no_reset_key["requests"]["reset"]
    start_missing = obs_window()
    start_missing["errors"]["start"] = None
    return [
        obs_window(),  # measured, reset present as null
        no_reset_key,  # measured, reset absent
        obs_window(requests_end=15, reset={"value_before_reset": 1090}),  # detailed reset
        obs_window(as_of="2026-01-01T00:06:00Z"),  # stale
        obs_window(requests_end=1000, errors_end=50),  # zero traffic
        obs_window(requests_end=1000, errors_end=50, as_of="2026-01-01T00:06:00Z"),  # stale, 0
        obs_window(requests_end=15),  # undetailed reset: incomplete
        obs_window(requests_end=15, reset={"value_before_reset": 500}),  # inconsistent detail
        obs_window(requests_end=1001, errors_end=60),  # errors exceed requests
        obs_window(requests_end=None),  # missing end reading: unknown
        start_missing,  # missing start reading: unknown
        obs_window(as_of="2026-01-01T00:04:00Z"),  # observed after as_of: unknown
    ]


def test_obs_window_request_schema_agrees_with_the_core() -> None:
    base = obs_window()
    rejected = [
        *shape_negatives(base, required="window_id", typed="signal"),
        mutate(base, "requests.extra", 1),
        mutate(base, "freshness.extra", 1),
        mutate(base, "requests.start.extra", 1),
        mutate(base, "requests.reset", {"value_before_reset": 1, "extra": 1}),
        mutate(base, "requests.end", delete=True),
        mutate(base, "errors", delete=True),
        mutate(base, "requests", None),
        mutate(base, "requests.start.observed_at", delete=True),
        mutate(base, "requests.start.value", -1),
        mutate(base, "requests.start.value", "1000"),
        mutate(base, "freshness.version", 0),
        mutate(base, "window_id", "-not-an-identifier"),
        mutate(base, "as_of", "2026-01-01T00:05:10+00:00"),
        mutate(base, "requests.reset", {"value_before_reset": "1090"}),
    ]
    check_agreement(
        "dhrithi.obs-window/1",
        _window_requests(),
        rejected,
        raises_validation(dhrithi.project_window),
    )


def test_obs_projection_result_schema_describes_the_core_output() -> None:
    outputs = [dict(dhrithi.project_window(r).raw) for r in _window_requests()]
    states = {o["consumer"]["state"] for o in outputs}
    assert states == {"measured", "stale", "zero_traffic", "incomplete", "unknown"}
    issue_codes = {i["code"] for o in outputs for i in o["issues"]}
    assert issue_codes == {
        "missing_reading",
        "observed_after_as_of",
        "stale_reading",
        "counter_reset_without_details",
        "reset_detail_inconsistent",
        "errors_exceed_requests",
    }
    measured = outputs[0]
    stale = outputs[3]
    unknown = outputs[9]
    rejected = [
        *shape_negatives(measured, required="consumer", typed="counters"),
        mutate(measured, "status", "fresh"),
        mutate(measured, "error_fraction.extra", 1),
        mutate(measured, "error_fraction.reduced", 0.02),
        mutate(measured, "counters.requests.end.extra", 1),
        mutate(measured, "counters.requests.reset", "maybe"),
        mutate(measured, "counters.errors", delete=True),
        mutate(measured, "freshness_profile.limit", "exclusive"),
        mutate(measured, "consumer.value", None),
        mutate(measured, "interval", "closed"),
        mutate(stale, "consumer.extra", 1),
        mutate(stale, "issues.0.code", "too_old"),
        mutate(stale, "issues.0.extra", 1),
        mutate(unknown, "consumer.reasons.0", "something_else"),
        mutate(unknown, "counters.requests.end", "missing"),
    ]
    check_agreement("dhrithi.obs-projection/1", outputs, rejected, None)


# ── events ───────────────────────────────────────────────────────────────────────────────────────


def _events_requests() -> list[dict[str, Any]]:
    base = obs_events()
    no_window = copy.deepcopy(base)
    del no_window["window"]
    odd_times = {
        "schema": "dhrithi.obs-events/1",
        "source": "guide-adapter",
        "deployments": [],
        "window": None,
        "events": [
            {"event_id": "null-time", "captured_at": None, "received_at": "2026-01-01T00:10:00Z"},
            {"event_id": "int-time", "captured_at": 5, "received_at": "2026-01-01T00:10:00Z"},
            {
                "event_id": "obj-time",
                "captured_at": {"at": "now"},
                "received_at": "2026-01-01T00:10:00Z",
            },
            {
                "event_id": "future-time",
                "captured_at": "2026-01-01T00:11:00Z",
                "received_at": "2026-01-01T00:10:00Z",
            },
            {
                "event_id": "offset-time",
                "captured_at": "2026-01-01T00:09:00+00:00",
                "received_at": "2026-01-01T00:10:00Z",
            },
            {
                "event_id": "early",
                "captured_at": "2026-01-01T00:09:00Z",
                "received_at": "2026-01-01T00:10:00Z",
            },
        ],
    }
    empty = {
        "schema": "dhrithi.obs-events/1",
        "source": "guide-adapter",
        "deployments": [],
        "events": [],
    }
    return [base, no_window, odd_times, empty]


def test_obs_events_request_schema_agrees_with_the_core() -> None:
    base = obs_events()
    rejected = [
        *shape_negatives(base, required="events", typed="deployments"),
        mutate(base, "events.0.extra", 1),
        mutate(base, "deployments.0.extra", 1),
        mutate(base, "window.extra", 1),
        mutate(base, "window.end", delete=True),
        mutate(base, "events.0.received_at", delete=True),
        mutate(base, "events.0.event_id", delete=True),
        mutate(base, "events.0.event_id", "not an identifier"),
        mutate(base, "events.0.received_at", "2026-01-01 00:10:04"),
        mutate(base, "deployments.0.active_from", 0),
        mutate(base, "events.1", "not-an-event"),
        mutate(base, "source", delete=True),
        mutate(base, "window", "2026-01-01T00:05:00Z"),
    ]
    check_agreement(
        "dhrithi.obs-events/1",
        _events_requests(),
        rejected,
        raises_validation(dhrithi.normalize_events),
    )


def test_obs_event_normalization_result_schema_describes_the_core_output() -> None:
    outputs = [dict(dhrithi.normalize_events(r).raw) for r in _events_requests()]
    quality = {q["code"] for o in outputs for e in o["events"] for q in e["quality"]}
    assert quality == {"missing_event_time", "invalid_event_time", "captured_after_received"}
    first = outputs[0]
    rejected = [
        *shape_negatives(first, required="counts", typed="events"),
        mutate(first, "counts.extra", 1),
        mutate(first, "counts.received", delete=True),
        mutate(first, "events.0.extra", 1),
        mutate(first, "events.0.ordering", "late"),
        mutate(first, "events.0.attribution", "receive_time"),
        mutate(first, "events.0.window", "edge"),
        mutate(first, "events.1.quality.0.code", "no_time"),
        mutate(first, "events.1.quality.0.extra", 1),
        mutate(first, "events.0.deployment_id", 7),
        mutate(first, "counts.in_window", "2"),
    ]
    check_agreement("dhrithi.obs-event-normalization/1", outputs, rejected, None)


# ── series ───────────────────────────────────────────────────────────────────────────────────────


def _series_requests() -> list[dict[str, Any]]:
    stale = obs_series(3)
    stale["as_of"] = "2026-01-01T01:00:00Z"
    future = obs_series(3)
    future["as_of"] = "2026-01-01T00:01:00Z"
    return [obs_series(500), obs_series(1), stale, future]


def test_obs_series_request_schema_agrees_with_the_core() -> None:
    base = obs_series(4)
    rejected = [
        *shape_negatives(base, required="samples", typed="freshness"),
        mutate(base, "freshness.extra", 1),
        mutate(base, "freshness.max_age_s", -1),
        mutate(base, "samples", []),
        mutate(base, "samples.0", ["2026-01-01T00:00:00Z", 1000]),
        mutate(base, "samples.0", ["2026-01-01T00:00:00Z", 1000, 50, 0]),
        mutate(base, "samples.0", ["2026-01-01T00:00:00Z", -1, 50]),
        mutate(base, "samples.0", ["2026-01-01T00:00:00Z", "1000", 50]),
        mutate(base, "samples.0", ["2026-01-01 00:00:00", 1000, 50]),
        mutate(base, "samples.0", {"time": "2026-01-01T00:00:00Z"}),
        mutate(base, "signal", "/bad"),
    ]
    check_agreement(
        "dhrithi.obs-series/1",
        _series_requests(),
        rejected,
        raises_validation(dhrithi.project_series),
    )


def test_obs_series_projection_result_schema_describes_the_core_output() -> None:
    outputs = [dict(dhrithi.project_series(r).raw) for r in _series_requests()]
    letters = set("".join(o["status"] for o in outputs))
    assert letters == {"m", "z", "i"}
    assert {o["latest"]["freshness"] for o in outputs} == {"fresh", "stale", "unknown"}
    big = outputs[0]
    rejected = [
        *shape_negatives(big, required="latest", typed="counts"),
        mutate(big, "counts.extra", 1),
        mutate(big, "latest.extra", 1),
        mutate(big, "latest.freshness", "old"),
        mutate(big, "status", "mzx"),
        mutate(big, "requests.0", -1),
        mutate(big, "freshness_profile.extra", 1),
        mutate(big, "counts.measured", delete=True),
    ]
    check_agreement("dhrithi.obs-series-projection/1", outputs, rejected, None)
