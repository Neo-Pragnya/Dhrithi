"""``DHR-BIND``: pinned capability binding with every rejection reason kept, and run-ID
idempotent result retrieval.

Every rule runs in the Rust core; this module converts arguments and results. Run results live in
memory by default (they end with the process); given an evidence store, they live in that store,
so a SQLite store keeps them across restarts.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from dhrithi import _native
from dhrithi._bridge import result, text_arg, to_text
from dhrithi._signals import Request, call
from dhrithi.api import EvidenceStore


class BindStatus(StrEnum):
    """Status of one binding."""

    BOUND = "bound"
    REJECTED = "rejected"
    UNRESOLVED = "unresolved"


@dataclass(frozen=True)
class BindReason:
    """One reason a binding failed: a stable ``code`` plus its detail fields."""

    code: str
    detail: Mapping[str, Any] = field(compare=False, hash=False)


@dataclass(frozen=True)
class Binding:
    """The binding of the pinned capability under one grant."""

    grant_id: str
    status: BindStatus
    reasons: tuple[BindReason, ...]
    requested_scopes: tuple[str, ...]
    granted_scopes: tuple[str, ...]
    effective_scopes: tuple[str, ...]
    bound_operations: tuple[str, ...]

    @property
    def missing_scopes(self) -> tuple[str, ...]:
        """Scopes named by ``missing_scope`` reasons."""
        return tuple(str(r.detail["scope"]) for r in self.reasons if r.code == "missing_scope")


@dataclass(frozen=True)
class BindResult:
    """A ``dhrithi.bind-result/1`` document: one binding per grant."""

    bindings: tuple[Binding, ...]
    supported_majors: tuple[int, ...]
    deployment_id: str
    request_sha256: str
    raw: Mapping[str, Any] = field(repr=False, compare=False, hash=False)

    def to_json(self) -> Mapping[str, Any]:
        return self.raw

    @classmethod
    def from_json(cls, d: Mapping[str, Any]) -> BindResult:
        return cls(
            bindings=tuple(
                Binding(
                    grant_id=b["grant_id"],
                    status=BindStatus(b["status"]),
                    reasons=tuple(
                        BindReason(r["code"], {k: v for k, v in r.items() if k != "code"})
                        for r in b["reasons"]
                    ),
                    requested_scopes=tuple(b["requested_scopes"]),
                    granted_scopes=tuple(b["granted_scopes"]),
                    effective_scopes=tuple(b["effective_scopes"]),
                    bound_operations=tuple(b["bound_operations"]),
                )
                for b in d["bindings"]
            ),
            supported_majors=tuple(d["supported_majors"]),
            deployment_id=d["deployment_id"],
            request_sha256=d["request_sha256"],
            raw=d,
        )


@dataclass(frozen=True)
class RunOutcome:
    """A run-ID lookup: ``executed`` (this call ran the binding), ``replayed`` (same request,
    stored result), ``run_id_conflict`` (another request was stored under this run ID; its result
    is returned) or ``stored`` (a read-only retrieval)."""

    run_id: str
    outcome: str
    request_sha256: str
    result: BindResult


def bind_capability(request: Request) -> BindResult:
    """Evaluate a ``dhrithi.bind-request/1``: every grant is bound or rejected separately."""
    return BindResult.from_json(call("bind", request))


def _outcome(d: Mapping[str, Any]) -> RunOutcome:
    return RunOutcome(
        run_id=d["run_id"],
        outcome=d["outcome"],
        request_sha256=d["request_sha256"],
        result=BindResult.from_json(d["result"]),
    )


class BindingRegistry:
    """Run-ID idempotent binding. ``bind`` executes at most once per run ID, even under concurrent
    callers; ``result`` is read-only and never executes.

    With no ``store`` the results are kept in this process. With an :class:`EvidenceStore` they are
    kept in that store, in its tenant and deployment scope: for a SQLite store they survive a
    restart and the once-per-run-ID rule holds across processes. The first stored result moves a
    SQLite store to its newest format (as the first budget-ledger call does); ``result`` on a store
    that has never stored one returns None without writing. Closing the store makes later calls
    raise :class:`~dhrithi.errors.StoreError`.
    """

    def __init__(self, store: EvidenceStore | None = None) -> None:
        self._ledger = _native.BindingLedger()
        self._store = store

    def _native_store(self) -> _native.Store | None:
        return None if self._store is None else self._store.native

    def bind(self, run_id: str, request: Request) -> RunOutcome:
        """Bind under ``run_id`` (executes only the first time)."""
        text = to_text(request)
        rid = text_arg(run_id, "run_id")
        return _outcome(result(self._ledger.bind(rid, text, self._native_store())))

    def result(self, run_id: str) -> RunOutcome | None:
        """The stored result for ``run_id``, or None. Never executes a binding."""
        d = result(self._ledger.result(text_arg(run_id, "run_id"), self._native_store()))
        return None if d is None else _outcome(d)

    @property
    def executions(self) -> int:
        """How many bindings this registry has executed (in this process)."""
        return self._ledger.executions
