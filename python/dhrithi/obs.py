"""``DHR-OBS``: observation windows over captured counters and events.

Every rule runs in the Rust core; this module converts arguments and results. The core never
reads a clock: ages are computed from the request's ``as_of``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from dhrithi._signals import ExactRatio, Request, call


class WindowStatus(StrEnum):
    """Status of one observation window (first applicable wins, in this order)."""

    UNKNOWN = "unknown"
    INCOMPLETE = "incomplete"
    STALE = "stale"
    ZERO_TRAFFIC = "zero_traffic"
    MEASURED = "measured"


@dataclass(frozen=True)
class WindowProjection:
    """A ``dhrithi.obs-projection/1`` result.

    ``error_fraction`` keeps the measured denominator; it is None when the interval is incomplete,
    a reading is missing, or there was no traffic (never coerced to zero). ``consumer_state`` is
    what a numerical consumer may use: ``measured`` (``consumer_value`` set), ``stale`` (last value
    kept in ``raw["consumer"]["last_value"]``), ``zero_traffic``, ``incomplete`` or ``unknown``.
    """

    window_id: str
    signal: str
    status: WindowStatus
    requests_delta: int | None
    errors_delta: int | None
    error_fraction: ExactRatio | None
    request_rate_per_s: ExactRatio | None
    consumer_state: str
    consumer_value: ExactRatio | None
    issues: tuple[str, ...]
    raw: Mapping[str, Any] = field(repr=False, compare=False, hash=False)

    def to_json(self) -> Mapping[str, Any]:
        return self.raw

    @classmethod
    def from_json(cls, d: Mapping[str, Any]) -> WindowProjection:
        c = d["counters"]
        return cls(
            window_id=d["window_id"],
            signal=d["signal"],
            status=WindowStatus(d["status"]),
            requests_delta=c["requests"]["delta"],
            errors_delta=c["errors"]["delta"],
            error_fraction=ExactRatio.from_json(d["error_fraction"]),
            request_rate_per_s=ExactRatio.from_json(d["request_rate_per_s"]),
            consumer_state=d["consumer"]["state"],
            consumer_value=ExactRatio.from_json(d["consumer"]["value"]),
            issues=tuple(i["code"] for i in d["issues"]),
            raw=d,
        )


@dataclass(frozen=True)
class NormalizedEvent:
    """One received event: capture and receive times kept apart.

    ``event_time`` is the capture time when it is a valid UTC instant no later than the receive
    time, else None (``ordering`` is then ``unusable``); it is never filled from ``received_at``.
    ``deployment_id`` is the deployment active at the capture time.
    """

    event_id: str
    captured_at: str | None
    event_time: str | None
    received_at: str
    ordering: str
    deployment_id: str | None
    attribution: str
    window: str | None
    quality: tuple[str, ...]


@dataclass(frozen=True)
class EventNormalization:
    """A ``dhrithi.obs-event-normalization/1`` result with its received-count denominator."""

    source: str
    received: int
    usable_for_ordering: int
    unusable_for_ordering: int
    events: tuple[NormalizedEvent, ...]
    raw: Mapping[str, Any] = field(repr=False, compare=False, hash=False)

    def to_json(self) -> Mapping[str, Any]:
        return self.raw


@dataclass(frozen=True)
class SeriesProjection:
    """A ``dhrithi.obs-series-projection/1`` result (the batch path).

    ``status`` has one letter per window: ``m`` measured, ``z`` zero traffic, ``i`` incomplete
    (a counter went down with no reset details, or errors grew faster than requests); the deltas of
    an incomplete window are None.
    """

    signal: str
    windows: int
    status: str
    requests: tuple[int | None, ...]
    errors: tuple[int | None, ...]
    measured: int
    zero_traffic: int
    incomplete: int
    latest_freshness: str
    raw: Mapping[str, Any] = field(repr=False, compare=False, hash=False)


def project_window(request: Request) -> WindowProjection:
    """Project one ``dhrithi.obs-window/1`` request (counter deltas, freshness, consumer state)."""
    return WindowProjection.from_json(call("obs_window", request))


def normalize_events(request: Request) -> EventNormalization:
    """Normalize a ``dhrithi.obs-events/1`` batch (timestamp quality, deployment attribution)."""
    d = call("obs_events", request)
    c = d["counts"]
    return EventNormalization(
        source=d["source"],
        received=c["received"],
        usable_for_ordering=c["usable_for_ordering"],
        unusable_for_ordering=c["unusable_for_ordering"],
        events=tuple(
            NormalizedEvent(
                event_id=e["event_id"],
                captured_at=e["captured_at"],
                event_time=e["event_time"],
                received_at=e["received_at"],
                ordering=e["ordering"],
                deployment_id=e["deployment_id"],
                attribution=e["attribution"],
                window=e["window"],
                quality=tuple(q["code"] for q in e["quality"]),
            )
            for e in d["events"]
        ),
        raw=d,
    )


def project_series(request: Request) -> SeriesProjection:
    """Project a ``dhrithi.obs-series/1`` sample series into consecutive windows in one call.

    Pass the raw JSON ``bytes`` as received for the fastest path.
    """
    d = call("obs_series", request)
    c = d["counts"]
    return SeriesProjection(
        signal=d["signal"],
        windows=d["windows"],
        status=d["status"],
        requests=tuple(d["requests"]),
        errors=tuple(d["errors"]),
        measured=c["measured"],
        zero_traffic=c["zero_traffic"],
        incomplete=c["incomplete"],
        latest_freshness=d["latest"]["freshness"],
        raw=d,
    )
