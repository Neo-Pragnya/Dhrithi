"""``DHR-REGRESS``: incident → sanitized regression case → reviewed oracle → evaluation manifest,
plus the causal-recovery check (``INT-QUALITY-AC04``).

Every rule runs in the Rust core; this module converts arguments and results.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from dhrithi import _native
from dhrithi._bridge import result, to_text
from dhrithi._signals import Request, call, compose
from dhrithi.types import VerdictStatus


class OracleKind(StrEnum):
    """What an oracle grades."""

    RECOVERY_ATTEMPTED = "recovery_attempted"
    FULL_RECOVERY = "full_recovery"
    DEGRADED_OUTCOME = "degraded_outcome"
    FULL_ANSWER_CONTROL = "full_answer_control"


class OracleLayer(StrEnum):
    """Who owns an expectation; each layer keeps its own revisions."""

    HISTORICAL_CHARACTERIZATION = "historical_characterization"
    PRODUCT_BEHAVIOR = "product_behavior"
    POSITIVE_CONTROL = "positive_control"


@dataclass(frozen=True)
class RegressionCase:
    """A sanitized ``dhrithi.regression-case/1``. ``dropped_fields`` lists paths only, never values."""

    case_id: str
    input_sha256: str
    dropped_fields: tuple[str, ...]
    raw: Mapping[str, Any] = field(repr=False, compare=False, hash=False)

    def to_json(self) -> Mapping[str, Any]:
        return self.raw


@dataclass(frozen=True)
class CaseEvaluation:
    """A trace graded under one oracle. ``holds`` compares the verdict with the reviewed
    expectation (None when no expectation was given or the verdict is inconclusive)."""

    case_id: str
    verdict: VerdictStatus
    holds: bool | None
    checks: Mapping[str, str] = field(compare=False, hash=False)
    reasons: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False, compare=False, hash=False)

    @classmethod
    def from_json(cls, d: Mapping[str, Any]) -> CaseEvaluation:
        return cls(
            case_id=d["case_id"],
            verdict=VerdictStatus(d["verdict"]),
            holds=d["holds"],
            checks=d["checks"],
            reasons=tuple(r["code"] for r in d["reasons"]),
            missing=tuple(d["missing"]),
            raw=d,
        )


@dataclass(frozen=True)
class OracleReview:
    """The outcome of recording a review: ``created``, ``revised``, ``linked`` or ``unchanged``,
    the revision it maps to, and the new book (store it; the function is pure)."""

    outcome: str
    revision: int
    oracle_id: str
    oracle_sha256: str
    book: Mapping[str, Any] = field(repr=False, compare=False, hash=False)


@dataclass(frozen=True)
class EvaluationResult:
    """A ``dhrithi.evaluation-result/1``: per-entry evaluations and whether every reviewed
    expectation holds (``status`` pass), fails (fail) or cannot be decided (inconclusive)."""

    manifest_id: str
    status: VerdictStatus
    manifest_sha256: str
    entries: tuple[CaseEvaluation, ...]
    raw: Mapping[str, Any] = field(repr=False, compare=False, hash=False)


@dataclass(frozen=True)
class CausalCheck:
    """Whether a recovery span causally follows a failure span (``causal_recovery``) or not
    (``refused``, with ``unrelated_branch``, ``different_run`` or ``not_after_failure``)."""

    causally_follows: bool
    later_by_global_time: bool
    status: str
    reasons: tuple[str, ...]


def sanitize_candidate(candidate: Request) -> RegressionCase:
    """Sanitize a ``dhrithi.regression-candidate/1`` through the field allowlist."""
    d = call("regress_sanitize", candidate)
    return RegressionCase(
        case_id=d["case_id"],
        input_sha256=d["input_sha256"],
        dropped_fields=tuple(d["dropped_fields"]),
        raw=d,
    )


def evaluate_case(
    case: RegressionCase | Request,
    oracle: Mapping[str, Any],
    candidate: Mapping[str, Any] | None = None,
) -> CaseEvaluation:
    """Grade a case's trace (or ``candidate["events"]``, the behaviour under test) under
    ``oracle`` (``{"kind", "expected"?, "layer"?, "revision"?}``)."""
    text = compose("dhrithi.case-evaluation/1", case=case, oracle=oracle, candidate=candidate)
    return CaseEvaluation.from_json(call("regress_case", text))


def review_oracle(book: Mapping[str, Any] | str | bytes | None, review: Request) -> OracleReview:
    """Record a ``dhrithi.oracle-review/1`` in an oracle book (None for a new book)."""
    d = result(_native.review_oracle("" if book is None else to_text(book), to_text(review)))
    return OracleReview(
        outcome=d["outcome"],
        revision=d["revision"],
        oracle_id=d["oracle_id"],
        oracle_sha256=d["oracle_sha256"],
        book=d["book"],
    )


def evaluate_manifest(manifest: Request) -> EvaluationResult:
    """Run a ``dhrithi.evaluation-manifest/1``."""
    d = call("regress_manifest", manifest)
    return EvaluationResult(
        manifest_id=d["manifest_id"],
        status=VerdictStatus(d["status"]),
        manifest_sha256=d["manifest_sha256"],
        entries=tuple(CaseEvaluation.from_json(e) for e in d["entries"]),
        raw=d,
    )


def check_causal_recovery(
    spans: Sequence[Mapping[str, Any]], failure: str, recovery: str
) -> CausalCheck:
    """Does ``recovery`` causally follow ``failure``? Spans carry ``id``, ``second`` and optional
    ``run_id``, ``branch`` and ``parent``; global time alone never makes a recovery causal."""
    text = compose(
        "dhrithi.causal-check/1",
        spans=list(spans),
        failure=json.dumps(failure),
        recovery=json.dumps(recovery),
    )
    d = call("causal_check", text)
    return CausalCheck(
        causally_follows=d["causally_follows"],
        later_by_global_time=d["later_by_global_time"],
        status=d["status"],
        reasons=tuple(r["code"] for r in d["reasons"]),
    )
