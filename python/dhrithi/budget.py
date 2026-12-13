"""The root-run budget ledger (``DHR-BUDGET``).

A root run shares one budget per rule across every worker it delegates to. Each attempted action
carries a unique *action key*; :func:`reserve` decides it atomically inside the evidence store
(one SQLite transaction, or one lock of the in-memory store):

1. the action key was decided before with the same normalized request → ``replay``: the recorded
   decision comes back and nothing new is reserved (a retransmission after a lost
   acknowledgement);
2. the action key was decided before with a different normalized request → ``identity_conflict``;
3. the writer's fencing epoch is below the lease's highest epoch → ``fenced``;
4. otherwise ``used + requested_increment <= limit_inclusive`` admits (``admitted``) or rejects
   (``rejected``); a rejection has its own decision identifier and does not change the used count.

Every admission and rejection is stored as a ``dhrithi.decision/1`` event in the same transaction.
:func:`observe` records ``dispatched``, a terminal ``succeeded`` / ``failed`` / ``timeout``, or
``released`` (only for a reservation that was never dispatched). A dispatched attempt stays
counted whatever its outcome; the first terminal observation is kept.

The ledger proves atomicity inside the store. It does not prove that a runtime calls
:func:`reserve` before every dispatch.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from dhrithi import _native
from dhrithi._bridge import result, text_arg
from dhrithi.batch import as_bytes

RESERVATION_SCHEMA = "dhrithi.reservation/1"
SETTLEMENT_SCHEMA = "dhrithi.settlement/1"


class ReservationStatus(StrEnum):
    """Outcome of :func:`reserve`."""

    ADMITTED = "admitted"
    REJECTED = "rejected"
    REPLAY = "replay"
    IDENTITY_CONFLICT = "identity_conflict"
    FENCED = "fenced"


class ObservationStatus(StrEnum):
    """Outcome of :func:`observe`."""

    RECORDED = "recorded"
    DUPLICATE = "duplicate"
    TERMINAL_CONFLICT = "terminal_conflict"
    INVALID_STATE = "invalid_state"
    FENCED = "fenced"
    UNKNOWN_ACTION = "unknown_action"


class BudgetUnit(StrEnum):
    """Budget units. Only ``reserved_attempts`` is supported in this release; the others are
    typed so a request naming them is refused with ``unsupported_budget_unit``."""

    RESERVED_ATTEMPTS = "reserved_attempts"
    DEADLINE_SECONDS = "deadline_seconds"
    BILLABLE_TOKENS = "billable_tokens"
    DESTINATION_SLOTS = "destination_slots"


@dataclass(frozen=True)
class ReservationRequest:
    """A ``dhrithi.reservation/1`` request. ``trace_id``, ``time``, ``lease_id``, ``epoch`` and
    ``worker_id`` may change on a retransmission; every other field is the request's identity."""

    producer: str
    deployment_id: str
    subject: str
    release_id: str
    bundle_sha256: str
    run_id: str
    trace_id: str
    rule_id: str
    operation: str
    action_key: str
    action_id: str
    lease_id: str
    epoch: int
    worker_id: str
    limit_inclusive: int
    time: str
    requested_increment: int = 1
    unit: str = "reserved_attempts"

    def to_json(self) -> dict[str, Any]:
        return {
            "schema": RESERVATION_SCHEMA,
            "producer": self.producer,
            "deployment_id": self.deployment_id,
            "subject": self.subject,
            "release_id": self.release_id,
            "bundle_sha256": self.bundle_sha256,
            "run_id": self.run_id,
            "trace_id": self.trace_id,
            "rule_id": self.rule_id,
            "operation": self.operation,
            "scope": "root_run",
            "unit": self.unit,
            "enforcement_point": "before_dispatch",
            "action_key": self.action_key,
            "action_id": self.action_id,
            "lease_id": self.lease_id,
            "epoch": self.epoch,
            "worker_id": self.worker_id,
            "requested_increment": self.requested_increment,
            "limit_inclusive": self.limit_inclusive,
            "time": self.time,
        }


@dataclass(frozen=True)
class ReservationOutcome:
    """Result of :func:`reserve`. ``new_reservation`` is true only when this call created a
    reservation that counts against the ceiling. ``decision`` is the ``dhrithi.decision/1`` record
    (None when refused). ``used`` is the ledger's count now; ``used_before`` / ``used_after`` are the
    values at decision time (recorded values for a replay)."""

    status: ReservationStatus
    admitted: bool | None
    new_reservation: bool
    decision_id: str | None
    used_before: int | None
    used_after: int | None
    used: int | None
    limit_inclusive: int | None
    state: str | None
    terminal: str | None
    decision: Mapping[str, Any] | None
    request_sha256: str
    reason: str | None
    audit_seq: int

    @classmethod
    def from_json(cls, d: Mapping[str, Any]) -> ReservationOutcome:
        return cls(**dict(d, status=ReservationStatus(d["status"])))


@dataclass(frozen=True)
class ObservationOutcome:
    """Result of :func:`observe`. ``refunded`` is true only for the release of a reservation that
    was never dispatched."""

    status: ObservationStatus
    state: str | None
    terminal: str | None
    used: int | None
    refunded: bool
    reason: str | None
    audit_seq: int

    @classmethod
    def from_json(cls, d: Mapping[str, Any]) -> ObservationOutcome:
        return cls(**dict(d, status=ObservationStatus(d["status"])))


@dataclass(frozen=True)
class BudgetState:
    """The ledger rows, reservations and audit log of one root run (plain JSON objects)."""

    run_id: str
    ledgers: tuple[Mapping[str, Any], ...] = field(default=())
    reservations: tuple[Mapping[str, Any], ...] = field(default=())
    events: tuple[Mapping[str, Any], ...] = field(default=())

    def used(self, rule_id: str) -> int | None:
        """The used count of one rule's budget, or None when it has no ledger yet."""
        for row in self.ledgers:
            if row["rule_id"] == rule_id:
                n: int = row["used"]
                return n
        return None


def _payload(record: Any) -> bytes:
    to_json = getattr(record, "to_json", None)
    if callable(to_json):
        record = to_json()
    return as_bytes(record)


def reserve(
    store: Any, request: ReservationRequest | Mapping[str, Any] | str | bytes
) -> ReservationOutcome:
    """Reserve against the root-run ledger (see the module documentation for the order)."""
    d = result(_native.budget_reserve(store.native, _payload(request)))
    return ReservationOutcome.from_json(d)


def settlement(
    run_id: str, action_key: str, observation: str, *, lease_id: str, epoch: int, time: str
) -> dict[str, Any]:
    """A ``dhrithi.settlement/1`` command."""
    return {
        "schema": SETTLEMENT_SCHEMA,
        "run_id": run_id,
        "action_key": action_key,
        "lease_id": lease_id,
        "epoch": epoch,
        "observation": observation,
        "time": time,
    }


def observe(store: Any, command: Mapping[str, Any] | str | bytes) -> ObservationOutcome:
    """Record ``dispatched``, ``succeeded``, ``failed``, ``timeout`` or ``released`` for a
    reservation. Only the reservation's lease at its highest epoch may write (else ``fenced``)."""
    d = result(_native.budget_observe(store.native, _payload(command)))
    return ObservationOutcome.from_json(d)


def grant_epoch(store: Any, run_id: str, lease_id: str) -> int:
    """Grant the next fencing epoch of a lease (1 for a new lease). Later writes for the lease
    carrying a lower epoch are fenced."""
    epoch: int = result(
        _native.budget_grant_epoch(
            store.native, text_arg(run_id, "run_id"), text_arg(lease_id, "lease_id")
        )
    )["epoch"]
    return epoch


def budget_state(store: Any, run_id: str) -> BudgetState:
    """The ledger rows, reservations and audit log of a run."""
    d = result(_native.budget_state(store.native, text_arg(run_id, "run_id")))
    return BudgetState(
        run_id=d["run_id"],
        ledgers=tuple(d["ledgers"]),
        reservations=tuple(d["reservations"]),
        events=tuple(d["events"]),
    )


def dumps(outcome: ReservationOutcome | ObservationOutcome) -> str:
    """JSON text of an outcome (for logs and the CLI)."""
    d = dict(outcome.__dict__)
    d["status"] = outcome.status.value
    return json.dumps(d, sort_keys=True)
