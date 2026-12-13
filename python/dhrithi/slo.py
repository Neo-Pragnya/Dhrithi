"""``DHR-SLO``: SLO evaluation from counts, with separate result types for production window
coverage, the experiment stop condition and offline fixture quality.

Every rule runs in the Rust core; this module converts arguments and results.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from dhrithi import _native
from dhrithi._bridge import error_from, to_text
from dhrithi._signals import ExactRatio, Request, call
from dhrithi.types import VerdictStatus


class SloWindowStatus(StrEnum):
    """Status of one production window."""

    EVALUATED = "evaluated"
    INSUFFICIENT_TRAFFIC = "insufficient_traffic"
    DEFINITION_MISMATCH = "definition_mismatch"


class AlertCondition(StrEnum):
    """Multi-window alert condition under a versioned policy."""

    FIRING = "firing"
    CLEAR = "clear"
    INSUFFICIENT_TRAFFIC = "insufficient_traffic"


class ExperimentStatus(StrEnum):
    """Outcome of an offline fault experiment."""

    COMPLETED = "completed"
    ABORTED = "aborted"
    INCOMPLETE = "incomplete"


@dataclass(frozen=True)
class SloWindowResult:
    """Production window coverage (``dhrithi.slo-window-result/1``).

    ``burn_rate`` is the exact ``(bad / eligible) / (1 - objective)``, or None when there is no
    eligible traffic or the counts were taken under another definition version.
    """

    window_id: str
    status: SloWindowStatus
    eligible: int
    bad: int
    burn_rate: ExactRatio | None
    definition_sha256: str
    _raw: Mapping[str, Any] | str = field(repr=False, compare=False, hash=False)

    @property
    def raw(self) -> Mapping[str, Any]:
        """The window part of the result plus its ``burn_rate`` (parsed on first use)."""
        r = self._raw
        if isinstance(r, str):
            d = json.loads(r)
            r = d["window"] | {"burn_rate": d["burn_rate"]}
            object.__setattr__(self, "_raw", r)
        return r

    def to_json(self) -> Mapping[str, Any]:
        return self.raw

    @classmethod
    def from_window(cls, w: Mapping[str, Any], definition_sha256: str) -> SloWindowResult:
        return cls(
            window_id=w["window_id"],
            status=SloWindowStatus(w["status"]),
            eligible=w["counts"]["eligible"],
            bad=w["counts"]["bad"],
            burn_rate=ExactRatio.from_json(w["burn_rate"]),
            definition_sha256=definition_sha256,
            _raw=w,
        )


@dataclass(frozen=True)
class AlertDecision:
    """Production window coverage under a multi-window policy (``dhrithi.slo-alert-result/1``).

    A breach is ``threshold <= burn_rate``; ``None`` means the window had no defined burn rate.
    """

    condition: AlertCondition
    policy_id: str
    policy_version: int
    require: str
    short: SloWindowResult
    long: SloWindowResult
    short_breach: bool | None
    long_breach: bool | None
    raw: Mapping[str, Any] = field(repr=False, compare=False, hash=False)

    def to_json(self) -> Mapping[str, Any]:
        return self.raw


@dataclass(frozen=True)
class CohortExposure:
    """How much of one planned cohort an experiment actually exposed."""

    planned: int
    exposed: int
    good: int
    miss: int
    exposed_requests: tuple[str, ...]
    not_exposed: tuple[str, ...]


@dataclass(frozen=True)
class ExperimentResult:
    """Experiment stop condition (``dhrithi.slo-experiment-result/1``).

    A stopped experiment discloses its truncated denominator: ``exposed`` of ``planned``.
    """

    experiment_id: str
    status: ExperimentStatus
    planned: int
    exposed: int
    truncated: bool
    abort_reason: str | None
    abort_at_request: str | None
    cohorts: Mapping[str, CohortExposure]
    raw: Mapping[str, Any] = field(repr=False, compare=False, hash=False)

    def to_json(self) -> Mapping[str, Any]:
        return self.raw


@dataclass(frozen=True)
class FixtureQuality:
    """Offline fixture quality (``dhrithi.slo-fixture-quality/1``): a release property, not a
    production SLO."""

    suite_id: str
    status: VerdictStatus
    passed: int
    failed: int
    unknown: int
    total: int
    failed_cases: tuple[str, ...]
    missing_cases: tuple[str, ...]
    raw: Mapping[str, Any] = field(repr=False, compare=False, hash=False)


@dataclass(frozen=True)
class SloSeriesResult:
    """Burn rates of many windows (``dhrithi.slo-series-result/1``), as reduced exact text
    (``"6"``, ``"1000/3"``) or None for a window without eligible traffic."""

    windows: int
    insufficient_traffic: int
    burn_rate: tuple[str | None, ...]
    raw: Mapping[str, Any] = field(repr=False, compare=False, hash=False)


def evaluate_slo_window(request: Request) -> SloWindowResult:
    """Evaluate one ``dhrithi.slo-window/1`` request."""
    lean, err = _native.slo_window_lean(to_text(request))
    if lean is None:
        raise error_from(json.loads(err or "{}"))
    window_id, status, eligible, bad, burn, sha, record = lean
    return SloWindowResult(
        window_id=window_id,
        status=SloWindowStatus(status),
        eligible=eligible,
        bad=bad,
        burn_rate=None if burn is None else ExactRatio(*burn),
        definition_sha256=sha,
        _raw=record,
    )


def evaluate_alert(request: Request) -> AlertDecision:
    """Evaluate a ``dhrithi.slo-alert/1`` multi-window policy."""
    d = call("slo_alert", request)
    sha = d["definition"]["sha256"]
    p = d["policy"]
    return AlertDecision(
        condition=AlertCondition(d["condition"]),
        policy_id=p["policy_id"],
        policy_version=p["version"],
        require=p["require"],
        short=SloWindowResult.from_window(d["short"]["window"], sha),
        long=SloWindowResult.from_window(d["long"]["window"], sha),
        short_breach=d["short"]["breach"],
        long_breach=d["long"]["breach"],
        raw=d,
    )


def evaluate_experiment(request: Request) -> ExperimentResult:
    """Evaluate a ``dhrithi.slo-experiment/1`` offline fault experiment against its stop rule."""
    d = call("slo_experiment", request)
    abort = d["abort"]
    return ExperimentResult(
        experiment_id=d["experiment_id"],
        status=ExperimentStatus(d["status"]),
        planned=d["planned"],
        exposed=d["exposed"],
        truncated=d["truncated"],
        abort_reason=None if abort is None else abort["reason"],
        abort_at_request=None if abort is None else abort["at_request"],
        cohorts={
            k: CohortExposure(
                planned=c["planned"],
                exposed=c["exposed"],
                good=c["good"],
                miss=c["miss"],
                exposed_requests=tuple(c["exposed_requests"]),
                not_exposed=tuple(c["not_exposed"]),
            )
            for k, c in d["cohorts"].items()
        },
        raw=d,
    )


def evaluate_fixture_quality(request: Request) -> FixtureQuality:
    """Summarize a ``dhrithi.slo-fixtures/1`` set of CI fixture verdicts."""
    d = call("slo_fixtures", request)
    c = d["counts"]
    return FixtureQuality(
        suite_id=d["suite_id"],
        status=VerdictStatus(d["status"]),
        passed=c["pass"],
        failed=c["fail"],
        unknown=c["unknown"],
        total=c["total"],
        failed_cases=tuple(d["failed"]),
        missing_cases=tuple(d["missing"]),
        raw=d,
    )


def evaluate_slo_series(request: Request) -> SloSeriesResult:
    """Burn rates for a ``dhrithi.slo-series/1`` batch in one call (pass raw ``bytes`` for speed)."""
    d = call("slo_series", request)
    return SloSeriesResult(
        windows=d["windows"],
        insufficient_traffic=d["insufficient_traffic"],
        burn_rate=tuple(d["burn_rate"]),
        raw=d,
    )
