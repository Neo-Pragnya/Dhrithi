"""The public functions. Each one converts its arguments to JSON text, calls the Rust core and
converts the result back; no rule is evaluated in Python."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping, Sequence
from typing import Any

from dhrithi import _native
from dhrithi._bridge import error_from, result, text_arg, to_text
from dhrithi.errors import Issue
from dhrithi.types import (
    AdmissionAction,
    AdmissionDecision,
    Advisory,
    CheckResult,
    CompatibilityReport,
    ConflictRecord,
    ContractBundle,
    CoverageReport,
    DeploymentRef,
    ImportOutcome,
    ImportReceipt,
    ImportStatus,
    Rejection,
    ReleaseRef,
    RequirementSet,
    StoredEvent,
    ValidationReport,
    Verdict,
    VerdictStatus,
    coverage_from_lean,
)

Document = Mapping[str, Any] | ContractBundle | str | bytes


def loads_strict(text: str | bytes) -> Any:
    """Parse JSON text under the v1 wire profile.

    Raises :class:`~dhrithi.ValidationError` with code ``duplicate_key``, ``float_not_allowed``,
    ``non_ascii_string``, ``unsafe_integer``, ``input_too_large``, ``nesting_too_deep`` or
    ``invalid_json``. Object keys come back sorted.
    """
    return result(_native.loads_strict(to_text(text)))


def _canonical(obj: Any) -> dict[str, str]:
    out: dict[str, str] = result(_native.canonical(to_text(obj, str_is_text=False)))
    return out


def _canonical_pair(obj: Any) -> tuple[bytes, str]:
    """Canonical bytes and digest through the lean one-pass native path.

    ``bytes`` go to Rust unchanged; anything else is serialized as before. On any error the
    general path runs instead, so the exception raised is exactly the one it raises.
    """
    if isinstance(obj, bytes):
        canonical, digest, err = _native.canonical_bytes(obj)
    else:
        canonical, digest, err = _native.canonical_text(to_text(obj, str_is_text=False))
    if err is not None or canonical is None or digest is None:
        d = _canonical(obj)
        return d["canonical"].encode("ascii"), d["sha256"]
    return canonical, digest


def canonical_bytes(obj: Any) -> bytes:
    """Canonical bytes of a JSON value: compact, sorted keys, ASCII, safe integers only.

    ``obj`` is a Python value (a ``str`` is a JSON string). Pass JSON *text* as ``bytes``; it is
    parsed strictly first, so duplicate keys and out-of-profile values are rejected.
    """
    return _canonical_pair(obj)[0]


def content_digest(obj: Any) -> str:
    """Lowercase hex SHA-256 of :func:`canonical_bytes` (same argument rules)."""
    return _canonical_pair(obj)[1]


def validate(record: Document, kind: str | None = None) -> ValidationReport:
    """Validate a v1 record (``contract``, ``receipt`` or ``decision``; inferred from ``schema``
    when ``kind`` is None). An invalid record is a report with ``valid=False``, not an exception."""
    if isinstance(record, bytes) and not record.isascii():
        # Non-ASCII bytes: the general path decides (and words) the UTF-8 and profile errors.
        k = text_arg(kind or "", "kind", "invalid_value")
        d = result(_native.validate(to_text(record), k))
        return ValidationReport(
            valid=d["valid"],
            kind=d["kind"],
            schema=d["schema"],
            issues=tuple(Issue(i["code"], i["path"], i["message"]) for i in d["issues"]),
        )
    # Lean native result: the issue list crosses as JSON only when invalid.
    data = record if isinstance(record, bytes) else to_text(record).encode("utf-8")
    checked, err = _native.check_bytes(data, text_arg(kind or "", "kind", "invalid_value"), False)
    if checked is None:
        raise error_from(json.loads(err or "{}"))
    valid, k, _digest, issues_json = checked
    issues = () if issues_json is None else json.loads(issues_json)
    return ValidationReport(
        valid=valid,
        kind=k,
        schema=_SCHEMAS.get(k) if k else None,
        issues=tuple(Issue(i["code"], i["path"], i["message"]) for i in issues),
    )


_SCHEMAS = {
    "contract": "dhrithi.contract/1",
    "receipt": "dhrithi.receipt/1",
    "decision": "dhrithi.decision/1",
}


def compile_contract(
    requirements: RequirementSet | Mapping[str, Any] | str | bytes, release: ReleaseRef | str
) -> ContractBundle:
    """Compile a requirement set into a ``dhrithi.contract/1`` bundle for ``release``.

    Raises :class:`~dhrithi.CompileError` for an ambiguity that would change the decision
    (``ambiguous_boundary``, ``unresolved_source``, ``ambiguous_source``) or a rule the v1 profile
    cannot express (``unsupported_unit``, ``unsupported_scope``, ...), and
    :class:`~dhrithi.ValidationError` with ``duplicate_rule_id`` before anything is canonicalized.
    """
    rel = ReleaseRef(release) if isinstance(release, str) else release
    d = result(_native.compile_contract(to_text(requirements), to_text(rel)))
    return ContractBundle(bundle=d["bundle"], bundle_sha256=d["bundle_sha256"])


def check_target(bundle: Document, target: Mapping[str, Any]) -> CompatibilityReport:
    """Compare a bundle with a target's declared capabilities (the compile-to-target matrix)."""
    d = result(_native.compatibility(to_text(bundle), to_text(target)))
    return CompatibilityReport.from_json(d)


def assess_coverage(
    bundle: Document,
    receipt: Document,
    deployment: DeploymentRef | str,
    events: Sequence[Mapping[str, Any]] | None = None,
) -> CoverageReport:
    """Assess a capability receipt against a bundle at the expected deployment.

    Order: schema major, shape, identity (subject, release, bundle digest, deployment), then
    per-rule semantics. A shape-invalid bundle or receipt raises; an unsupported major, an identity
    mismatch or insufficient coverage is a status. ``events`` (decision events), when given, are
    counted per rule as *exercised* cases.
    """
    dep = deployment.deployment_id if isinstance(deployment, DeploymentRef) else deployment
    dep = text_arg(dep, "deployment_id")
    ev = "" if events is None else to_text(list(events))
    lean, err = _native.assess_coverage_lean(to_text(bundle), to_text(receipt), dep, ev)
    if lean is None:
        raise error_from(json.loads(err or "{}"))
    return coverage_from_lean(lean)


def evaluate_admission(current: int, increment: int, limit_inclusive: int) -> AdmissionDecision:
    """Inclusive admission: ``current + increment <= limit_inclusive`` admits."""
    req = to_text({"current": current, "increment": increment, "limit_inclusive": limit_inclusive})
    d = result(_native.evaluate_admission(req))
    return AdmissionDecision(
        action=AdmissionAction(d["action"]),
        admitted=d["admitted"],
        current=d["current"],
        increment=d["increment"],
        limit_inclusive=d["limit_inclusive"],
        used_after=d["used_after"],
    )


def aggregate_verdict(
    mandatory: Sequence[CheckResult | Mapping[str, Any] | str],
    advisory: Sequence[Advisory | Mapping[str, Any]] = (),
) -> Verdict:
    """Hard-gate aggregation: any ``fail`` → fail; else any ``unknown`` → inconclusive; else pass.

    A bare status string gets the identifier ``mandatory[i]``. Advisory scores are carried through
    unchanged and never affect the status. The release decision itself belongs to the consumer.
    """
    req: dict[str, Any] = {
        "mandatory": [m.to_json() if isinstance(m, CheckResult) else m for m in mandatory],
    }
    if advisory:
        req["advisory"] = [a.to_json() if isinstance(a, Advisory) else a for a in advisory]
    d = result(_native.aggregate_verdict(to_text(req)))
    return Verdict(
        status=VerdictStatus(d["status"]),
        failed=tuple(d["failed"]),
        missing=tuple(d["missing"]),
        passed=tuple(d["passed"]),
        total=d["total"],
        advisory=tuple(Advisory(a["name"], a["value"]) for a in d["advisory"]),
    )


class EvidenceStore:
    """A scoped store for decision events.

    The redelivery key is ``(producer, event_id)`` inside the namespace ``(tenant, deployment
    scope, schema major)``. Pinning ``deployment_id`` rejects events from other deployments with
    ``out_of_scope``; unpinned, every deployment of the tenant shares one namespace. A tenant is used
    either pinned or unpinned in one store, fixed at its first write; a handle of the other mode raises
    :class:`StoreError` with code ``store_scope_mode_mismatch``.

    :meth:`memory` keeps state in this process; :meth:`open` persists it in a SQLite file whose
    uniqueness boundary is atomic across threads, processes and restarts.
    """

    def __init__(
        self, native: _native.Store, path: str | None, tenant: str, deployment_id: str | None
    ) -> None:
        self._native: _native.Store | None = native
        self.path = path
        self.tenant = tenant
        self.deployment_id = deployment_id

    @classmethod
    def _open(cls, path: str | None, tenant: str, deployment_id: str | None) -> EvidenceStore:
        text_arg(tenant, "tenant")
        text_arg(deployment_id, "deployment_id")
        text_arg(path, "path", "invalid_request")
        native, err = _native.Store.open(path, tenant, deployment_id)
        if native is None:
            raise error_from(json.loads(err or "{}"))
        return cls(native, path, tenant, deployment_id)

    @classmethod
    def memory(cls, tenant: str, deployment_id: str | None = None) -> EvidenceStore:
        """An in-memory store (nothing survives the process)."""
        return cls._open(None, tenant, deployment_id)

    @classmethod
    def open(
        cls,
        path: str | os.PathLike[str],
        tenant: str,
        deployment_id: str | None = None,
        *,
        durability: str = "full",
    ) -> EvidenceStore:
        """Open, creating and migrating if needed, the SQLite store at ``path``.

        ``durability="full"`` (the default) syncs every commit: an ``accepted`` outcome survives
        a process crash and a power loss. ``"normal"`` is an explicit opt-in that survives a
        process crash but may lose the last commits on a power loss or operating-system crash.
        """
        if durability == "full":
            return cls._open(os.fspath(path), tenant, deployment_id)
        text_arg(tenant, "tenant")
        text_arg(deployment_id, "deployment_id")
        text_arg(os.fspath(path), "path", "invalid_request")
        native, err = _native.open_store(os.fspath(path), tenant, deployment_id, durability)
        if native is None:
            raise error_from(json.loads(err or "{}"))
        return cls(native, os.fspath(path), tenant, deployment_id)

    @property
    def native(self) -> _native.Store:
        if self._native is None:
            from dhrithi.errors import StoreError

            raise StoreError("store_failure", "the store is closed")
        return self._native

    def close(self) -> None:
        """Release the handle (the connection closes when no reference remains)."""
        self._native = None

    def __enter__(self) -> EvidenceStore:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def get(self, producer: str, event_id: str) -> StoredEvent | None:
        """The logical event for a key, or None."""
        d = result(self.native.get(text_arg(producer, "producer"), text_arg(event_id, "event_id")))
        if d is None:
            return None
        return StoredEvent(ImportReceipt.from_json(d), d["payload"])

    def _dump(self) -> dict[str, Any]:
        out: dict[str, Any] = result(self.native.dump())
        return out

    def events(self) -> tuple[StoredEvent, ...]:
        """Every logical event in this scope, by sequence."""
        return tuple(
            StoredEvent(ImportReceipt.from_json(e), e["payload"]) for e in self._dump()["events"]
        )

    def conflicts(self) -> tuple[ConflictRecord, ...]:
        """Every conflict record in this scope (with the conflicting payload)."""
        return tuple(ConflictRecord.from_json(c) for c in self._dump()["conflicts"])

    def rejections(self) -> tuple[Rejection, ...]:
        """Every rejected delivery in this scope (reason code and raw digest only)."""
        return tuple(Rejection(**r) for r in self._dump()["rejections"])


def record_event(
    store: EvidenceStore, event: Mapping[str, Any] | str | bytes, *, bundle: Document | None = None
) -> ImportOutcome:
    """Validate and import one decision event: ``accepted``, ``duplicate`` or ``conflict``.

    A duplicate (same key, same canonical digest) returns the original receipt. A conflict keeps
    the first payload and writes an attributable conflict record. With ``bundle``, the event must
    also join to it.

    An invalid event raises. When the strict reader or the validator refuses it (bad JSON text, a
    profile violation such as a float or a duplicate key, an invalid field, an event outside the
    store's scope, an event that does not join ``bundle``), the store also logs a rejection with the
    reason code and raw digest. An event that cannot be turned into JSON text at all raises
    *without* a log entry: ``bytes`` that are not UTF-8 or a ``str`` holding a lone surrogate
    (``invalid_json``), and a mapping that cannot be serialized (``invalid_type``,
    ``nesting_too_deep``). An invalid ``bundle`` also raises without a log entry.
    :func:`dhrithi.record_events` does log a non-UTF-8 delivery (see open question 9).
    """
    b = "" if bundle is None else to_text(bundle)
    # Lean native return (a tuple instead of a JSON envelope); same outcome and errors.
    fields, err = _native.record_one(store.native, to_text(event), b)
    if fields is None:
        raise error_from(json.loads(err or "{}"))
    status, seq, tenant, dep, major, producer, event_id, payload_sha, delivered, conflict = fields
    return ImportOutcome(
        status=ImportStatus(status),
        receipt=ImportReceipt(seq, tenant, dep, major, producer, event_id, payload_sha),
        delivered_sha256=delivered,
        conflict=None if conflict is None else ConflictRecord.from_json(json.loads(conflict)),
    )
