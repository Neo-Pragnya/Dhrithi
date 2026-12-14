"""Typed results and inputs mirroring the Rust core's types.

Wire records (bundles, receipts, decision events) are plain JSON objects (``Mapping``); the
dataclasses here are the inputs the compiler takes and the results every function returns.
``None`` always means *not assessed / unknown*, never zero.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from dhrithi.errors import Issue

JSONObject = Mapping[str, Any]


class CoverageStatus(StrEnum):
    """Overall coverage status."""

    SUPPORTED = "supported"
    INSUFFICIENT_COVERAGE = "insufficient_coverage"
    IDENTITY_MISMATCH = "identity_mismatch"
    UNSUPPORTED_MAJOR = "unsupported_major"


class RuleAssessment(StrEnum):
    """Per-rule coverage assessment."""

    SUPPORTED = "supported"
    OBSERVE_ONLY = "observe_only"
    UNSUPPORTED = "unsupported"
    NOT_CLAIMED = "not_claimed"
    NOT_EVALUATED = "not_evaluated"


class TargetOutcome(StrEnum):
    """Per-rule outcome of the compile-to-target capability matrix."""

    PREVENTIVE = "preventive"
    OBSERVATION_ONLY = "observation_only"
    UNSUPPORTED = "unsupported"


class AdmissionAction(StrEnum):
    """Admission decision."""

    ADMIT_BEFORE_DISPATCH = "admit_before_dispatch"
    REJECT_BEFORE_DISPATCH = "reject_before_dispatch"


class ImportStatus(StrEnum):
    """Outcome of importing one decision event."""

    ACCEPTED = "accepted"
    DUPLICATE = "duplicate"
    CONFLICT = "conflict"


class CheckStatus(StrEnum):
    """Status of one mandatory check."""

    PASS = "pass"  # noqa: S105 - a check status, not a password
    FAIL = "fail"
    UNKNOWN = "unknown"


class VerdictStatus(StrEnum):
    """Aggregate hard-gate verdict."""

    PASS = "pass"  # noqa: S105 - a verdict status, not a password
    FAIL = "fail"
    INCONCLUSIVE = "inconclusive"


# ── inputs ──────────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class ReleaseRef:
    """The release a contract is compiled for."""

    release_id: str

    def to_json(self) -> dict[str, Any]:
        return {"release_id": self.release_id}


@dataclass(frozen=True)
class DeploymentRef:
    """The deployment a receipt is expected to come from."""

    deployment_id: str


@dataclass(frozen=True)
class Source:
    """A source requirement and its revision (resolved to ``id@revision``)."""

    id: str
    revision: str

    def to_json(self) -> dict[str, Any]:
        return {"id": self.id, "revision": self.revision}


@dataclass(frozen=True)
class Bound:
    """A limit and its comparison: ``<=`` (inclusive) or ``<`` (exclusive)."""

    comparison: str
    limit: int

    def to_json(self) -> dict[str, Any]:
        return {"comparison": self.comparison, "limit": self.limit}


@dataclass(frozen=True)
class Obligation:
    """One approved obligation to compile into a rule."""

    rule_id: str
    source: str
    operation: str
    bound: Bound
    scope: str = "root_run"
    unit: str = "reserved_attempts"
    enforcement_point: str = "before_dispatch"
    mode: str = "enforce"

    def to_json(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "source": self.source,
            "operation": self.operation,
            "scope": self.scope,
            "unit": self.unit,
            "enforcement_point": self.enforcement_point,
            "mode": self.mode,
            "bound": self.bound.to_json(),
        }


@dataclass(frozen=True)
class RequirementSet:
    """A subject's obligations and the source requirements they cite."""

    subject: str
    sources: Sequence[Source]
    obligations: Sequence[Obligation]

    def __post_init__(self) -> None:
        # any sequence is accepted (the documented form uses lists); stored as tuples so the
        # frozen value stays hashable and cannot change after construction
        object.__setattr__(self, "sources", tuple(self.sources))
        object.__setattr__(self, "obligations", tuple(self.obligations))

    def to_json(self) -> dict[str, Any]:
        return {
            "subject": self.subject,
            "sources": [s.to_json() for s in self.sources],
            "obligations": [o.to_json() for o in self.obligations],
        }


@dataclass(frozen=True)
class CheckResult:
    """One mandatory check for the hard gate."""

    check_id: str
    status: CheckStatus | str

    def to_json(self) -> dict[str, Any]:
        return {"check_id": self.check_id, "status": str(self.status)}


@dataclass(frozen=True)
class Advisory:
    """An advisory score carried through a verdict unchanged (exact decimal string, e.g. ``"0.97"``)."""

    name: str
    value: str

    def to_json(self) -> dict[str, Any]:
        return {"name": self.name, "value": self.value}


# ── results ─────────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class ValidationReport:
    """Result of validating one v1 record. ``valid`` is false when any issue was found."""

    valid: bool
    kind: str | None
    schema: str | None
    issues: tuple[Issue, ...]

    @property
    def codes(self) -> tuple[str, ...]:
        return tuple(i.code for i in self.issues)


@dataclass(frozen=True)
class ContractBundle:
    """A compiled ``dhrithi.contract/1`` bundle and its digest."""

    bundle: JSONObject
    bundle_sha256: str

    def to_json(self) -> JSONObject:
        return self.bundle


@dataclass(frozen=True)
class Ratio:
    """A numerator over a denominator that never shrinks silently."""

    covered: int
    total: int


@dataclass(frozen=True)
class Mismatch:
    """A field whose claimed value differs from the rule's requirement."""

    field: str
    required: str
    claimed: str


@dataclass(frozen=True)
class Reason:
    """A report-level reason: an identity mismatch, an unsupported major, an unknown claim."""

    code: str
    field: str
    expected: str | None
    found: str | None


@dataclass(frozen=True)
class RuleCoverage:
    """Coverage of one rule. ``exercised`` is None when no events were supplied."""

    rule_id: str
    source_id: str
    assessment: RuleAssessment
    mismatches: tuple[Mismatch, ...]
    exercised: int | None


@dataclass(frozen=True)
class CoverageReport:
    """Coverage of a receipt against a bundle at an expected deployment.

    ``preventive`` counts rules supported for enforcement; ``observational`` counts rules for
    which only observation is claimed. Both are None when the schema major is unsupported.
    ``evidence`` states what was assessed: *supported* is a capability claim from the receipt,
    *exercised* comes from decision events when supplied, *complete* (every dispatch
    intercepted) is never assessed here.
    """

    status: CoverageStatus
    deployment_id: str
    bundle_sha256: str | None
    reasons: tuple[Reason, ...]
    rules: tuple[RuleCoverage, ...]
    preventive: Ratio | None
    observational: Ratio | None
    evidence: Mapping[str, str]
    unmatched_events: int | None

    @classmethod
    def from_json(cls, d: JSONObject) -> CoverageReport:
        def ratio(r: JSONObject | None) -> Ratio | None:
            return None if r is None else Ratio(r["covered"], r["total"])

        return cls(
            status=CoverageStatus(d["status"]),
            deployment_id=d["deployment_id"],
            bundle_sha256=d["bundle_sha256"],
            reasons=tuple(
                Reason(r["code"], r["field"], r["expected"], r["found"]) for r in d["reasons"]
            ),
            rules=tuple(
                RuleCoverage(
                    rule_id=r["rule_id"],
                    source_id=r["source_id"],
                    assessment=RuleAssessment(r["assessment"]),
                    mismatches=tuple(
                        Mismatch(m["field"], m["required"], m["claimed"]) for m in r["mismatches"]
                    ),
                    exercised=r["exercised"],
                )
                for r in d["rules"]
            ),
            preventive=ratio(d["preventive"]),
            observational=ratio(d["observational"]),
            evidence=dict(d["evidence"]),
            unmatched_events=d["unmatched_events"],
        )


_STATUSES = {m.value: m for m in CoverageStatus}
_ASSESSMENTS = {m.value: m for m in RuleAssessment}


def coverage_from_lean(t: tuple[Any, ...]) -> CoverageReport:
    """The report from ``_native.assess_coverage_lean``'s tuple; equal to
    :meth:`CoverageReport.from_json` of the full envelope (``tests/test_coverage_lean.py``)."""
    status, dep, digest, reasons, rules, preventive, observational, evidence, unmatched = t
    return CoverageReport(
        status=_STATUSES[status],
        deployment_id=dep,
        bundle_sha256=digest,
        reasons=tuple(Reason(*r) for r in reasons),
        rules=tuple(
            RuleCoverage(
                rule_id,
                source_id,
                _ASSESSMENTS[assessment],
                tuple(Mismatch(*m) for m in mismatches) if mismatches else (),
                exercised,
            )
            for rule_id, source_id, assessment, mismatches, exercised in rules
        ),
        preventive=None if preventive is None else Ratio(*preventive),
        observational=None if observational is None else Ratio(*observational),
        evidence=dict(evidence),
        unmatched_events=unmatched,
    )


@dataclass(frozen=True)
class TargetMismatch:
    """A rule field the closest target capability does not offer (``offered`` None: no capability)."""

    field: str
    required: str
    offered: str | tuple[str, ...] | None


@dataclass(frozen=True)
class TargetRule:
    """One rule's row in the capability matrix."""

    rule_id: str
    source_id: str
    outcome: TargetOutcome
    mismatches: tuple[TargetMismatch, ...]


@dataclass(frozen=True)
class CompatibilityReport:
    """Compile-to-target capability matrix for one bundle and one target declaration."""

    target_id: str
    version: str
    bundle_sha256: str
    compatible: bool
    rules: tuple[TargetRule, ...]
    preventive: Ratio
    observational: Ratio

    @classmethod
    def from_json(cls, d: JSONObject) -> CompatibilityReport:
        def offered(v: Any) -> str | tuple[str, ...] | None:
            return tuple(v) if isinstance(v, list) else v

        return cls(
            target_id=d["target_id"],
            version=d["version"],
            bundle_sha256=d["bundle_sha256"],
            compatible=d["compatible"],
            rules=tuple(
                TargetRule(
                    rule_id=r["rule_id"],
                    source_id=r["source_id"],
                    outcome=TargetOutcome(r["outcome"]),
                    mismatches=tuple(
                        TargetMismatch(m["field"], m["required"], offered(m["offered"]))
                        for m in r["mismatches"]
                    ),
                )
                for r in d["rules"]
            ),
            preventive=Ratio(d["preventive"]["covered"], d["preventive"]["total"]),
            observational=Ratio(d["observational"]["covered"], d["observational"]["total"]),
        )


@dataclass(frozen=True)
class AdmissionDecision:
    """An inclusive admission decision. ``used_after`` equals ``current`` when rejected."""

    action: AdmissionAction
    admitted: bool
    current: int
    increment: int
    limit_inclusive: int
    used_after: int


@dataclass(frozen=True)
class Verdict:
    """Aggregate hard-gate verdict; ``missing`` names the checks without evidence."""

    status: VerdictStatus
    failed: tuple[str, ...]
    missing: tuple[str, ...]
    passed: tuple[str, ...]
    total: int
    advisory: tuple[Advisory, ...] = field(default=())


@dataclass(frozen=True)
class ImportReceipt:
    """Identity of the logical event a delivery resolved to (the original for redeliveries)."""

    sequence: int
    tenant: str
    deployment_scope: str
    schema_major: int
    producer: str
    event_id: str
    payload_sha256: str

    @classmethod
    def from_json(cls, d: JSONObject) -> ImportReceipt:
        return cls(
            d["sequence"],
            d["tenant"],
            d["deployment_scope"],
            d["schema_major"],
            d["producer"],
            d["event_id"],
            d["payload_sha256"],
        )


@dataclass(frozen=True)
class ConflictRecord:
    """An attributable record of a conflicting redelivery. The original event is unchanged."""

    conflict_id: int
    original_sequence: int
    tenant: str
    deployment_scope: str
    schema_major: int
    producer: str
    event_id: str
    original_sha256: str
    conflicting_sha256: str
    conflicting_payload: JSONObject | None = None

    @classmethod
    def from_json(cls, d: JSONObject) -> ConflictRecord:
        return cls(
            d["conflict_id"],
            d["original_sequence"],
            d["tenant"],
            d["deployment_scope"],
            d["schema_major"],
            d["producer"],
            d["event_id"],
            d["original_sha256"],
            d["conflicting_sha256"],
            d.get("conflicting_payload"),
        )


@dataclass(frozen=True)
class ImportOutcome:
    """Result of :func:`dhrithi.record_event`."""

    status: ImportStatus
    receipt: ImportReceipt
    delivered_sha256: str
    conflict: ConflictRecord | None

    @classmethod
    def from_json(cls, d: JSONObject) -> ImportOutcome:
        return cls(
            status=ImportStatus(d["status"]),
            receipt=ImportReceipt.from_json(d["receipt"]),
            delivered_sha256=d["delivered_sha256"],
            conflict=None if d["conflict"] is None else ConflictRecord.from_json(d["conflict"]),
        )


@dataclass(frozen=True)
class StoredEvent:
    """A logical event as stored: its receipt and canonical payload."""

    receipt: ImportReceipt
    payload: JSONObject


@dataclass(frozen=True)
class Rejection:
    """A rejected delivery: reason code and raw-text digest (no payload is kept)."""

    rejection_id: int
    tenant: str
    deployment_scope: str
    code: str
    producer: str | None
    event_id: str | None
    raw_sha256: str
    message: str
