"""Request builders for the Stage B signal tests (synthetic data only)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from tests.fixtures import FIXTURE_DIGEST, REPO

GUIDE_CASES = REPO / "examples" / "guide-agent" / "cases"
CAP_SHA = "1" * 64

FRESHNESS = {"profile_id": "replay-small", "version": 1, "max_age_s": 30}
DEFINITION = {
    "sli_id": "guide-good",
    "version": 2,
    "eligibility": "authorized query in the supported corpus",
    "good_event": "timely complete response with a current section reference",
}


def reading(value: int, at: str) -> dict[str, Any]:
    return {"value": value, "observed_at": at}


def obs_window(
    requests_end: int | None = 1100,
    errors_end: int = 52,
    as_of: str = "2026-01-01T00:05:10Z",
    reset: dict[str, int] | None = None,
) -> dict[str, Any]:
    end = "2026-01-01T00:05:00Z"
    return {
        "schema": "dhrithi.obs-window/1",
        "window_id": "w1",
        "signal": "guide-search",
        "start": "2026-01-01T00:00:00Z",
        "end": end,
        "as_of": as_of,
        "freshness": dict(FRESHNESS),
        "requests": {
            "start": reading(1000, "2026-01-01T00:00:00Z"),
            "end": None if requests_end is None else reading(requests_end, end),
            "reset": reset,
        },
        "errors": {
            "start": reading(50, "2026-01-01T00:00:00Z"),
            "end": reading(errors_end, end),
        },
    }


def obs_events() -> dict[str, Any]:
    return {
        "schema": "dhrithi.obs-events/1",
        "source": "guide-adapter",
        "deployments": [
            {"deployment_id": "rel-1", "active_from": "2026-01-01T00:00:00Z"},
            {"deployment_id": "rel-2", "active_from": "2026-01-01T00:10:00Z"},
        ],
        "window": {"start": "2026-01-01T00:05:00Z", "end": "2026-01-01T00:10:00Z"},
        "events": [
            {
                "event_id": "before-rollout",
                "captured_at": "2026-01-01T00:09:58Z",
                "received_at": "2026-01-01T00:10:04Z",
            },
            {"event_id": "no-time", "received_at": "2026-01-01T00:10:05Z"},
            {
                "event_id": "bad-time",
                "captured_at": "2026-02-30T00:00:00Z",
                "received_at": "2026-01-01T00:10:06Z",
            },
            {
                "event_id": "after-rollout",
                "captured_at": "2026-01-01T00:10:01Z",
                "received_at": "2026-01-01T00:10:07Z",
            },
        ],
    }


def obs_series(n: int) -> dict[str, Any]:
    """``n`` samples, one per minute, with a reset every 97 samples and flat traffic every 89."""
    t0 = datetime(2026, 1, 1, tzinfo=UTC)

    def stamp(i: int) -> str:
        return (t0 + timedelta(minutes=i)).strftime("%Y-%m-%dT%H:%M:%SZ")

    samples: list[list[Any]] = []
    req, err = 1000, 50
    for i in range(n):
        if i and i % 97 == 0:
            req, err = 3, 0
        elif i and i % 89 != 0:
            req += 100 + i % 7
            err += i % 3
        samples.append([stamp(i), req, err])
    return {
        "schema": "dhrithi.obs-series/1",
        "signal": "guide-search",
        "as_of": (t0 + timedelta(minutes=n - 1, seconds=20)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "freshness": dict(FRESHNESS),
        "samples": samples,
    }


def slo_window_counts(
    eligible: int, bad: int, window_id: str = "w", version: int = 2
) -> dict[str, Any]:
    return {
        "window_id": window_id,
        "start": "2026-01-01T00:00:00Z",
        "end": "2026-01-01T01:00:00Z",
        "revision": "rel-7",
        "sli_id": "guide-good",
        "sli_version": version,
        "eligible": eligible,
        "bad": bad,
    }


def slo_window(eligible: int, bad: int, version: int = 2) -> dict[str, Any]:
    return {
        "schema": "dhrithi.slo-window/1",
        "definition": DEFINITION,
        "objective": "0.999",
        "window": slo_window_counts(eligible, bad, version=version),
    }


def slo_alert(require: str, short: tuple[int, int], long: tuple[int, int]) -> dict[str, Any]:
    return {
        "schema": "dhrithi.slo-alert/1",
        "definition": DEFINITION,
        "objective": "0.999",
        "policy": {
            "policy_id": "page-fast",
            "version": 3,
            "require": require,
            "short_threshold": "14.4",
            "long_threshold": "14.4",
        },
        "short": slo_window_counts(*short, window_id="short-5m"),
        "long": slo_window_counts(*long, window_id="long-1h"),
    }


def slo_experiment() -> dict[str, Any]:
    order = [("c1", "good"), ("t1", "good"), ("t2", "miss"), ("c2", "good"), ("t3", "miss")]
    return {
        "schema": "dhrithi.slo-experiment/1",
        "experiment_id": "exp-timeout-1",
        "environment": "offline_fixture",
        "revision": "rel-7",
        "clock": "synthetic",
        "stop": {"max_misses": 2},
        "cohorts": [
            {"cohort_id": "treatment", "requests": [f"t{i}" for i in range(1, 11)]},
            {"cohort_id": "control", "requests": [f"c{i}" for i in range(1, 11)]},
        ],
        "observations": [{"request_id": r, "outcome": o} for r, o in order],
    }


def slo_series(windows: list[list[int]]) -> dict[str, Any]:
    return {
        "schema": "dhrithi.slo-series/1",
        "definition": DEFINITION,
        "objective": "0.999",
        "windows": windows,
    }


def bind_request(major: int = 1, grants: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "schema": "dhrithi.bind-request/1",
        "host": {"supported_protocol_majors": [1]},
        "pins": {
            "capability_id": "guide-retrieval",
            "capability_sha256": CAP_SHA,
            "protocol_major": 1,
            "bundle_sha256": FIXTURE_DIGEST,
        },
        "artifact": {
            "capability_id": "guide-retrieval",
            "capability_sha256": CAP_SHA,
            "protocol_major": major,
            "operations": [
                {
                    "operation_id": "read-section",
                    "requires_scopes": ["corpus.read", "feedback.read"],
                    "mandatory": True,
                },
                {
                    "operation_id": "rate-answer",
                    "requires_scopes": ["feedback.write"],
                    "mandatory": False,
                },
            ],
        },
        "runtime": {
            "deployment_id": "dep-b",
            "loaded_bundle_sha256": FIXTURE_DIGEST,
            "operations": ["read-section", "rate-answer"],
        },
        "grants": grants
        or [
            {"grant_id": "grant-a", "scopes": ["corpus.read", "feedback.read"]},
            {"grant_id": "grant-b", "scopes": ["corpus.read"]},
        ],
    }


def lab_case(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((GUIDE_CASES / f"{name}.json").read_text(encoding="utf-8"))
    return data


def candidate(name: str, raw: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "schema": "dhrithi.regression-candidate/1",
        "candidate_id": name,
        "synthetic_request": "Find guide section G-17",
        "incident": {
            "incident_ids": [f"inc-{name}"],
            "run_id": f"run-{name}",
            "release_id": "rel-7",
            "bundle_sha256": FIXTURE_DIGEST,
        },
        "raw": lab_case(name) if raw is None else raw,
    }


def tool(eid: str, name: str, result: str, second: int, **extra: Any) -> dict[str, Any]:
    return {"id": eid, "kind": "tool", "tool": name, "result": result, "second": second, **extra}


def response(eid: str, outcome: str, second: int, **extra: Any) -> dict[str, Any]:
    return {"id": eid, "kind": "response", "outcome": outcome, "second": second, **extra}
