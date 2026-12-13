"""DHR-OBS through the public Python API."""

from __future__ import annotations

import json
from fractions import Fraction

import pytest

import dhrithi
from dhrithi import WindowStatus
from tests.signals_fixtures import obs_events, obs_series, obs_window


def test_dhr_obs_ac01_error_fraction_two_over_one_hundred() -> None:
    p = dhrithi.project_window(obs_window())
    assert p.status is WindowStatus.MEASURED
    assert p.error_fraction is not None
    assert (p.error_fraction.numerator, p.error_fraction.denominator) == (2, 100)
    assert p.error_fraction.decimal == "0.02"
    assert p.error_fraction.fraction() == Fraction(2, 100)
    assert (p.requests_delta, p.errors_delta) == (100, 2)
    assert p.consumer_state == "measured"
    assert p.consumer_value == p.error_fraction
    assert p.to_json()["schema"] == "dhrithi.obs-projection/1"


def test_dhr_obs_ac02_inclusive_freshness_with_an_injected_clock() -> None:
    fresh = dhrithi.project_window(obs_window(as_of="2026-01-01T00:05:30Z"))
    stale = dhrithi.project_window(obs_window(as_of="2026-01-01T00:05:31Z"))
    assert fresh.status is WindowStatus.MEASURED
    assert fresh.raw["counters"]["requests"]["end"]["age_s"] == 30
    assert stale.status is WindowStatus.STALE
    assert stale.consumer_value is None
    assert stale.raw["consumer"]["last_value"]["decimal"] == "0.02"
    assert stale.raw["consumer"]["age_s"] == 31
    assert "stale_reading" in stale.issues
    # the same request evaluated twice gives the same bytes: no wall clock is read
    assert dhrithi.canonical_bytes(fresh.raw) == dhrithi.canonical_bytes(
        dhrithi.project_window(obs_window(as_of="2026-01-01T00:05:30Z")).raw
    )


def test_dhr_obs_ac03_reset_without_details_withholds_the_rate() -> None:
    p = dhrithi.project_window(obs_window(requests_end=15))
    assert p.status is WindowStatus.INCOMPLETE
    assert p.error_fraction is None
    assert p.request_rate_per_s is None
    assert p.requests_delta is None
    assert p.issues[0] == "counter_reset_without_details"
    detailed = dhrithi.project_window(
        obs_window(requests_end=15, reset={"value_before_reset": 1090})
    )
    assert detailed.status is WindowStatus.MEASURED
    assert detailed.requests_delta == 105


def test_a_delta_beyond_the_safe_integer_range_is_withheld_not_emitted() -> None:
    """A detailed reset can add up past 2**53 - 1; the delta is then null, never out of profile."""
    big = 9_007_199_254_740_991
    p = dhrithi.project_window(obs_window(requests_end=big, reset={"value_before_reset": big}))
    assert p.raw["counters"]["requests"]["delta"] is None
    assert all(v is None or (isinstance(v, int) and abs(v) <= big) for v in _ints(p.raw))


def _ints(node: object) -> list[object]:
    if isinstance(node, dict):
        return [x for v in node.values() for x in _ints(v)]
    if isinstance(node, list):
        return [x for v in node for x in _ints(v)]
    return [node] if isinstance(node, int) and not isinstance(node, bool) else []


def test_dhr_obs_ac04_missing_or_invalid_capture_time_is_typed_and_never_filled() -> None:
    n = dhrithi.normalize_events(obs_events())
    by_id = {e.event_id: e for e in n.events}
    assert by_id["no-time"].event_time is None
    assert by_id["no-time"].quality == ("missing_event_time",)
    assert by_id["bad-time"].event_time is None
    assert by_id["bad-time"].captured_at == "2026-02-30T00:00:00Z"
    assert by_id["bad-time"].quality == ("invalid_event_time",)
    for e in (by_id["no-time"], by_id["bad-time"]):
        assert e.ordering == "unusable"
        assert e.deployment_id is None
        assert e.received_at.startswith("2026-01-01T00:10:0")
    assert (n.received, n.usable_for_ordering, n.unusable_for_ordering) == (4, 2, 2)


def test_capture_before_rollout_received_after_attaches_to_the_earlier_deployment() -> None:
    n = dhrithi.normalize_events(json.dumps(obs_events()).encode())
    before = n.events[0]
    assert before.captured_at == "2026-01-01T00:09:58Z"
    assert before.received_at == "2026-01-01T00:10:04Z"
    assert before.deployment_id == "rel-1"
    assert before.window == "inside"
    after = n.events[3]
    assert after.deployment_id == "rel-2"
    assert after.window == "outside"
    assert n.to_json()["counts"]["attributed"] == 2


def test_unknown_zero_stale_and_incomplete_stay_distinguishable() -> None:
    states = {
        dhrithi.project_window(obs_window(requests_end=None)).consumer_state,
        dhrithi.project_window(obs_window(requests_end=1000, errors_end=50)).consumer_state,
        dhrithi.project_window(obs_window(as_of="2026-01-01T00:06:00Z")).consumer_state,
        dhrithi.project_window(obs_window(requests_end=15)).consumer_state,
        dhrithi.project_window(obs_window()).consumer_state,
    }
    assert states == {"unknown", "zero_traffic", "stale", "incomplete", "measured"}
    errors_ahead = dhrithi.project_window(obs_window(requests_end=1001, errors_end=60))
    assert errors_ahead.status is WindowStatus.INCOMPLETE
    assert "errors_exceed_requests" in errors_ahead.issues


def test_series_matches_window_by_window_projection() -> None:
    req = obs_series(500)
    s = dhrithi.project_series(json.dumps(req).encode())
    assert s.windows == 499
    assert s.measured + s.zero_traffic + s.incomplete == 499
    assert s.latest_freshness == "fresh"
    samples = req["samples"]
    for k in (0, 88, 95, 96, 200):
        (_, r0, e0), (_, r1, e1) = samples[k], samples[k + 1]
        if r1 < r0 or e1 < e0 or e1 - e0 > r1 - r0:
            assert s.status[k] == "i"
            assert s.requests[k] is None
        else:
            assert s.requests[k] == r1 - r0
            assert s.errors[k] == e1 - e0
            assert s.status[k] == ("z" if r1 == r0 else "m")


@pytest.mark.parametrize(
    ("mutate", "code"),
    [
        (lambda r: r.update(schema="dhrithi.obs-window/2"), "unsupported_major"),
        (lambda r: r.update(extra=1), "unknown_field"),
        (lambda r: r.update(end="2026-01-01T00:00:00Z"), "invalid_value"),
        (lambda r: r.update(as_of="2026-01-01T00:05:10+00:00"), "invalid_time"),
        (lambda r: r["freshness"].pop("max_age_s"), "missing_field"),
    ],
)
def test_invalid_window_requests_raise_typed_errors(mutate: object, code: str) -> None:
    req = obs_window()
    mutate(req)  # type: ignore[operator]
    with pytest.raises(dhrithi.DhrithiError) as info:
        dhrithi.project_window(req)
    assert info.value.code == code
