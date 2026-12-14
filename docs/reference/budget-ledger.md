# Budget ledger

> **In plain words.** Before a worker sends an attempt, it asks the ledger for one slot of the run's budget. The
> ledger answers in one transaction, so two workers can never both take the last slot. Later the worker reports what
> happened to the attempt. The design is explained in [Budget ledger](../concepts/budget-ledger.md) and taught step by
> step in [Evidence lesson 3](../evidence/03-two-workers-one-budget.md).

A root run shares one budget per rule across every worker it delegates to. The ledger keeps that budget inside the
evidence store, so a reservation is decided atomically: in one `BEGIN IMMEDIATE` transaction for SQLite, under one
lock for the in-memory store. It covers DHR-BUDGET AC01–AC04.

The ledger proves atomicity inside the store. It does not prove that a runtime calls it before every dispatch, or
that the runtime reports dispatch and outcomes truthfully. See [Traceability](../traceability.md).

## Reserving: `dhrithi.reservation/1`

```python
from dhrithi import EvidenceStore, ReservationRequest, reserve

store = EvidenceStore.open("evidence.db", "tenant-a")
out = reserve(store, ReservationRequest(
    producer="runtime-1", deployment_id="guide-canary-01", subject="guide-agent", release_id="guide-r7",
    bundle_sha256="259b6677…e1ae7", run_id="guide-17", trace_id="trace-17",
    rule_id="retrieval-attempt-ceiling", operation="retrieve",
    action_key="guide-17/retrieve/3", action_id="action-3",
    lease_id="lease-a", epoch=1, worker_id="worker-a",
    limit_inclusive=3, time="2026-01-01T00:00:09Z",
))
```

The request is a closed record. Its fields are those above plus `schema`, `scope` (`root_run`), `unit`,
`enforcement_point` (`before_dispatch`) and `requested_increment` (default 1, at least 1). `reserve` also takes a
mapping, JSON text or bytes.

| Field | Meaning |
| --- | --- |
| `producer` | Who sends the request (the runtime). |
| `deployment_id` | The deployment making the attempt. A pinned store refuses any other (`out_of_scope`). |
| `subject`, `release_id`, `bundle_sha256` | The release whose rule is being enforced. |
| `run_id` | The root run that owns the budget. |
| `trace_id` | A trace reference; may change on a retry. |
| `rule_id` | The rule, such as `retrieval-attempt-ceiling`. One ledger per run and rule. |
| `operation` | The operation the attempt performs, such as `retrieve`. |
| `action_key` | The worker's name for this attempt, unique within the run. Reuse it to retry the same request. |
| `action_id` | The action's ID, copied into the decision record. |
| `lease_id`, `epoch`, `worker_id` | Who is asking, under which lease and epoch (see *Epochs*). May change on a retry. |
| `limit_inclusive` | The ceiling. Must match the ledger's (`budget_limit_mismatch`). |
| `time` | When the request was made, as a UTC wire time; may change on a retry. |
| `scope`, `unit`, `enforcement_point` | `root_run`, `reserved_attempts`, `before_dispatch` (the only supported values). |
| `requested_increment` | How many slots, default 1. |

**Identity.** The *normalized request* is every field except `trace_id`, `time`, `lease_id`, `epoch` and
`worker_id`, which may change when a request is retransmitted. Its SHA-256 is `request_sha256`.

**Order of checks**, all in one transaction:

1. The store's pinned deployment, if any, must match (`out_of_scope`).

   The ledger lives in the handle's namespace. A tenant is used either pinned or unpinned in one store,
   fixed at its first write; a handle of the other mode is refused with `store_scope_mode_mismatch`, so
   two differently opened workers cannot each get a ledger for the same run (see
   [open question 2](../open-questions.md)).
2. **Replay or identity conflict.** If the action key was decided before for this run, the result is:
   - `replay` when the normalized request is the same. The recorded decision comes back and nothing new is
     reserved.
   - `identity_conflict` when the normalized request differs.

   This check comes before fencing, so a stale worker can still read its own earlier decision.
3. **Fencing.** If the request's `epoch` is below the highest epoch granted or seen for its `(run_id, lease_id)`,
   the result is `fenced` (reason `stale_epoch`).
4. The rule's `limit_inclusive` must equal the one this run's ledger was opened with (`budget_limit_mismatch`).
5. **Admission.** The request is `admitted` if `used + requested_increment <= limit_inclusive`. Otherwise it is
   `rejected` and `used` is unchanged.

| Status | `new_reservation` | Count changes |
| --- | --- | --- |
| `admitted` | true | `used += requested_increment` |
| `rejected` | false | no |
| `replay` | false | no |
| `identity_conflict` | false | no |
| `fenced` | false | no |

**Decision records.** Every admission and every rejection is stored as a `dhrithi.decision/1` event in
`decision_events`, in the same transaction:
- the `event_id` is the decision ID `rsv-` followed by the first 32 hex digits of SHA-256 over tenant, deployment
  scope, run and action key;
- `current` is the used count before the decision;
- `action` is `admit_before_dispatch` or `reject_before_dispatch`.

A rejection gets its own decision ID, as every action key does.

A run of [`examples/evidence/two_workers_budget.py`](../../examples/evidence/two_workers_budget.py) with a ceiling
of 3 printed:

```text
attempt 1 by worker-a: admitted used 0 -> 1 | new_reservation True | admit_before_dispatch
attempt 2 by worker-b: admitted used 1 -> 2 | new_reservation True | admit_before_dispatch
attempt 3 by worker-a: admitted used 2 -> 3 | new_reservation True | admit_before_dispatch
attempt 4 by worker-b: rejected used 3 -> 3 | new_reservation False | reject_before_dispatch
attempt 1 again: replay | admitted True | used 3 | same decision: rsv-9db1990e9e8ed83608d306fbc1b23864
attempt 1 as 'search': identity_conflict
epoch lease-a, replacement: 2
old worker-a, epoch 1: fenced | reason stale_epoch | used 3
```

`ReservationOutcome` has these fields:
- `status`, `admitted`, `new_reservation`, `decision_id`;
- `used_before` and `used_after`, recorded at decision time;
- `used`, the ledger's count now;
- `limit_inclusive`, `state`, `terminal`;
- `decision`, the decision record;
- `request_sha256`, `reason` and `audit_seq`.

## Settling: `dhrithi.settlement/1`

```python
from dhrithi import observe, settlement

observe(store, settlement("guide-17", "guide-17/retrieve/3", "dispatched", lease_id="lease-a", epoch=1,
                          time="2026-01-01T00:00:10Z"))
```

The observation is one of `dispatched`, `succeeded`, `failed`, `timeout` or `released`. Only the reservation's own
lease, at its highest epoch, may write. A different lease gives `fenced` with reason `lease_mismatch`; a lower epoch
gives `fenced`.

| From | Observation | Result |
| --- | --- | --- |
| reserved | `dispatched` | `recorded`, state `dispatched` |
| reserved | `released` | `recorded`, the slot is refunded (`refunded: true`) |
| reserved | `succeeded` / `failed` / `timeout` | `invalid_state` (`not_dispatched`) |
| dispatched | `succeeded` / `failed` / `timeout` | `recorded`, state `settled`, the attempt stays counted |
| dispatched | `released` | `invalid_state` (`dispatched_attempt_is_consumed`) |
| settled | the same terminal again | `duplicate` |
| settled | another terminal | `terminal_conflict`, the first terminal is kept |
| rejected | anything | `invalid_state` |
| unknown action key | anything | `unknown_action` |

```mermaid
stateDiagram-v2
    [*] --> reserved: admitted
    [*] --> rejected: rejected
    reserved --> dispatched: dispatched
    reserved --> released: released (refunded)
    dispatched --> settled: succeeded / failed / timeout
```

`SettlementOutcome` has `status` (`recorded`, `duplicate`, `terminal_conflict`, `invalid_state`, `fenced`,
`unknown_action`), `state`, `terminal`, `used` (the ledger's count after the call), `refunded`, `reason`
(`already_settled`, `terminal_observation_kept`, `not_dispatched`, `dispatched_attempt_is_consumed`, `released`,
`rejected`, `lease_mismatch`, `stale_epoch`, `unknown_action`, or `null`) and `audit_seq`. Every row of the table
above is run by [`examples/evidence/settle_attempts.py`](../../examples/evidence/settle_attempts.py).

A timeout after a confirmed dispatch therefore counts the attempt exactly once and stays terminal (DHR-BUDGET-AC04).

**Units.** Only `reserved_attempts` can be reserved and settled in this release. `deadline_seconds`,
`billable_tokens` and `destination_slots` are named in `BudgetUnit`, and a request using one is refused with
`unsupported_budget_unit`.

## Epochs

`grant_epoch(store, run_id, lease_id)` returns the next epoch for the lease: 1 for a new lease, then 2, 3 and so on.
Granting is audited. After epoch *n* is granted, every write that carries a lower epoch for that lease is `fenced`.
A request that carries a higher epoch than any granted raises the lease's epoch to it.

## Reading the ledger

`budget_state(store, run_id)` returns a `BudgetState` with:
- `ledgers`: rule, unit, limit and used count;
- `reservations`: every action key with its state, decision and request;
- `events`: the audit log of reserve, observe and grant calls, refusals included.

`BudgetState.used(rule_id)` returns one rule's count.

## Store format 2

The SQLite store's migration 2 adds `budget_ledgers`, `budget_leases`, `budget_reservations` (unique per tenant,
deployment scope, run and action key) and `budget_events`. Migration 3 adds `binding_runs` (capability-binding
results by run ID) and migration 4 adds `dhrithi_scope_modes` (each tenant's pinned or unpinned mode). Opening a
store creates it only at format 1. The first write of any kind migrates to format 4 inside its own
`BEGIN IMMEDIATE` transaction. A newer format is refused with `store_format_unsupported`. See
[Open questions](../open-questions.md) §17.

## CLI

```console
$ dhrithi budget grant-epoch --run guide-17 --lease lease-a --store evidence.db --tenant tenant-a
$ dhrithi budget reserve request.json --store evidence.db --tenant tenant-a     # exit 1 unless admitted
$ dhrithi budget observe settle.json --store evidence.db --tenant tenant-a      # exit 1 unless recorded/duplicate
$ dhrithi budget state --run guide-17 --store evidence.db --tenant tenant-a
```

`reserve` exits 0 for `admitted`, and for a `replay` of an admission. A reserve or observe file holds the same JSON
as the Python request; the examples use
[`examples/evidence/data/reserve-1.json`](../../examples/evidence/data/reserve-1.json) and
[`settle-1-dispatched.json`](../../examples/evidence/data/settle-1-dispatched.json).
