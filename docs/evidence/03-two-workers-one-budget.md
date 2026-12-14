---
title: "Evidence 3. Two workers, one budget"
description: "Reserve each attempt before sending it, so two workers sharing one run can never go over its ceiling; then settle what happened, and see replay, identity conflicts and fencing."
---

# Evidence 3. Two workers, one budget

A rule says "at most 3 retrieval attempts per run". If one worker makes the attempts, it can count them itself. But
an agent run is often split across workers: worker A and worker B both retrieve for run `guide-17`. Each sees 2
attempts so far, each decides "one more is fine", and the run ends with 4. Counting afterwards only tells you that
the rule was broken.

The **budget ledger** prevents that. Before a worker sends an attempt, it asks the ledger to **reserve** one slot.
The ledger decides in one transaction on the evidence store, so two requests can never both take the last slot.
Time: about 20 minutes. Read [lesson 2](02-first-evidence-store.md) first.

## The words on this page

| Word | Meaning |
| --- | --- |
| **ceiling** (`limit_inclusive`) | The most a run may use. 3 means 3 is allowed and 4 is not. |
| **used** | How many slots the run has taken so far. |
| **reservation** | One slot, taken before the attempt is sent. It has an **action key** that names the attempt, such as `guide-17/retrieve/1`. |
| **lease** | A worker's right to work on a run, with a name such as `lease-a`. |
| **epoch** | A counter on a lease. It goes up when the lease is handed to a replacement worker. A write that carries an old epoch is refused: it is **fenced**. |
| **settlement** | A later report of what happened to a reserved attempt: sent, finished, timed out, or released unsent. |

## In one picture

![Two workers share a ceiling of 3: worker A's attempt 1 is admitted (used 0 to 1), worker B's attempt 2 is admitted (1 to 2), worker A's attempt 3 is admitted (2 to 3), worker B's attempt 4 is rejected because 3 + 1 is more than 3, attempt 1 sent again is a replay, and after the lease passes to epoch 2 the old worker is fenced](../assets/figures/ev-budget-ledger.svg)

## Run it

[`examples/evidence/two_workers_budget.py`](../../examples/evidence/two_workers_budget.py) runs the picture above
against an in-memory store. Synthetic inputs.

<!-- example: evidence/two_workers_budget.py -->
```python
"""Two workers, one budget: reservations against one ceiling, a refused fourth attempt, a replay, and fencing.

Two workers of one agent run ("guide-17") share the rule "at most 3 retrieval attempts per run". Each attempt is
reserved in the budget ledger before it is sent. Synthetic inputs; an in-memory store.
"""

import dataclasses

import dhrithi
from dhrithi import ReservationRequest, budget_state, grant_epoch, reserve

BUNDLE = "259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7"
store = dhrithi.EvidenceStore.memory("acme")


def attempt(n: int, worker: str, lease: str, epoch: int) -> ReservationRequest:
    """The reservation request for attempt n of run guide-17."""
    return ReservationRequest(
        producer="fixture-runtime",
        deployment_id="guide-canary-01",
        subject="guide-agent",
        release_id="guide-r7",
        bundle_sha256=BUNDLE,
        run_id="guide-17",
        trace_id="trace-17",
        rule_id="retrieval-attempt-ceiling",
        operation="retrieve",
        action_key=f"guide-17/retrieve/{n}",
        action_id=f"action-{n}",
        lease_id=lease,
        epoch=epoch,
        worker_id=worker,
        limit_inclusive=3,
        time=f"2026-01-01T00:00:0{n}Z",
    )


# Each worker holds a lease on the run; granting gives the lease its first fencing epoch.
print("epoch lease-a:", grant_epoch(store, "guide-17", "lease-a"))
print("epoch lease-b:", grant_epoch(store, "guide-17", "lease-b"))

# Four attempts, alternating workers, against one ceiling of 3.
for n, worker, lease in [
    (1, "worker-a", "lease-a"),
    (2, "worker-b", "lease-b"),
    (3, "worker-a", "lease-a"),
    (4, "worker-b", "lease-b"),
]:
    out = reserve(store, attempt(n, worker, lease, 1))
    print(
        f"attempt {n} by {worker}: {out.status:<8} used {out.used_before} -> {out.used_after}"
        f" | new_reservation {out.new_reservation} | {out.decision['action']}"
    )

# Worker A's acknowledgement for attempt 1 was lost, so it sends the same request again.
replay = reserve(
    store, dataclasses.replace(attempt(1, "worker-a", "lease-a", 1), time="2026-01-01T00:00:09Z")
)
print(
    "attempt 1 again:",
    replay.status,
    "| admitted",
    replay.admitted,
    "| used",
    replay.used,
    "| same decision:",
    replay.decision_id,
)

# The same action key with a different request is not a retry: it is refused.
other = dataclasses.replace(attempt(1, "worker-a", "lease-a", 1), operation="search")
print("attempt 1 as 'search':", reserve(store, other).status)

# Worker A stalls; its lease is handed to a replacement, which gets epoch 2.
print("epoch lease-a, replacement:", grant_epoch(store, "guide-17", "lease-a"))
stale = reserve(store, attempt(5, "worker-a", "lease-a", 1))
print("old worker-a, epoch 1:", stale.status, "| reason", stale.reason, "| used", stale.used)

state = budget_state(store, "guide-17")
print(
    "ledger:",
    state.ledgers[0]["rule_id"],
    "used",
    state.used("retrieval-attempt-ceiling"),
    "of",
    state.ledgers[0]["limit_inclusive"],
)
print("reservations:", [(r["action_key"].split("/")[-1], r["state"]) for r in state.reservations])
print("audit log entries:", len(state.events))
print("decision events stored:", len(store.events()))
```

<!-- expected: evidence/two_workers_budget.py -->
```text
epoch lease-a: 1
epoch lease-b: 1
attempt 1 by worker-a: admitted used 0 -> 1 | new_reservation True | admit_before_dispatch
attempt 2 by worker-b: admitted used 1 -> 2 | new_reservation True | admit_before_dispatch
attempt 3 by worker-a: admitted used 2 -> 3 | new_reservation True | admit_before_dispatch
attempt 4 by worker-b: rejected used 3 -> 3 | new_reservation False | reject_before_dispatch
attempt 1 again: replay | admitted True | used 3 | same decision: rsv-9db1990e9e8ed83608d306fbc1b23864
attempt 1 as 'search': identity_conflict
epoch lease-a, replacement: 2
old worker-a, epoch 1: fenced | reason stale_epoch | used 3
ledger: retrieval-attempt-ceiling used 3 of 3
reservations: [('1', 'reserved'), ('2', 'reserved'), ('3', 'reserved'), ('4', 'rejected')]
audit log entries: 10
decision events stored: 4
```

## What each line tells you

1. **`epoch lease-a: 1`, `epoch lease-b: 1`.** `grant_epoch` gives each lease its first epoch. Each worker sends
   that epoch with every request.
2. **Attempts 1 to 3: `admitted`.** Each one passes the test `used + 1 <= 3`, so `used` goes up by one. It does not
   matter which worker asks: the count belongs to the run, not to the worker. `new_reservation True` means a slot
   was really taken. The decision's `action` is `admit_before_dispatch`: the worker may send the attempt.
3. **Attempt 4: `rejected`.** `3 + 1 <= 3` is false. `used` stays 3, nothing is reserved, and the decision is
   `reject_before_dispatch`: the worker must not send the attempt.
4. **`attempt 1 again: replay`.** Worker A sent attempt 1, but the answer was lost on the way back, so it asks
   again. The ledger recognises the action key with the same request and returns the decision it already made: the
   same `decision_id`, `admitted True`, and `used` still 3. A retry never takes a second slot. Only `time` changed;
   the fields that may change on a retry are `trace_id`, `time`, `lease_id`, `epoch` and `worker_id`.
5. **`attempt 1 as 'search': identity_conflict`.** The same action key with a different `operation` is not a retry
   but a different request using a name already taken. It is refused and nothing changes.
6. **`epoch lease-a, replacement: 2`.** Worker A has stalled. Its lease is given to a replacement by granting the
   next epoch, 2.
7. **`old worker-a, epoch 1: fenced | reason stale_epoch`.** The old worker wakes up and asks with epoch 1. That
   epoch is now below 2, so it is refused, and `used` stays 3. Without fencing, a worker that was thought dead could
   still spend the run's budget.
8. **The last four lines** read the ledger back with `budget_state`: used 3 of 3, three reservations and one
   rejection, ten audit log entries (three grants, four reservations, the replay, the identity conflict and the
   fenced call: every call is logged, refused ones included), and four decision events, one for each admission
   or rejection, stored in the evidence store like any decision.

## Step through it

<!-- explainer: ev/budget-ledger -->

## The order of checks

Every `reserve` call runs these checks, in this order, in one transaction:

| Order | Check | If it fails |
| --- | --- | --- |
| 1 | A pinned store accepts only its own deployment. | `out_of_scope` (raised as an error) |
| 2 | Was this action key decided before? Same request: return that decision. Different request: refuse. | `replay` / `identity_conflict` |
| 3 | Is the request's epoch below the lease's highest epoch? | `fenced`, reason `stale_epoch` |
| 4 | Is `limit_inclusive` the same as when the run's ledger was opened? | `budget_limit_mismatch` (raised) |
| 5 | Is `used + requested_increment <= limit_inclusive`? | `rejected` |

Replay comes before fencing on purpose: a stale worker can still read the answer to a request it made before it was
replaced. It just cannot make a new one.

## Settling: saying what happened

A reservation starts in state `reserved`. The worker then reports, with a **settlement**, what happened:

```mermaid
stateDiagram-v2
    [*] --> reserved: reserve admitted
    reserved --> dispatched: dispatched
    reserved --> released: released (slot refunded)
    dispatched --> settled: succeeded / failed / timeout
    settled --> settled: same terminal again (duplicate)
```

[`examples/evidence/settle_attempts.py`](../../examples/evidence/settle_attempts.py) reserves three attempts and then
sends every kind of report, including the ones that are refused:

<!-- example: evidence/settle_attempts.py -->
```python
"""Settling reservations: dispatched, a terminal outcome, a release that refunds, and what is refused.

After a reservation is admitted, the runtime reports what happened to it with dhrithi.settlement/1 commands.
Synthetic inputs; an in-memory store.
"""

import dhrithi
from dhrithi import ReservationRequest, observe, reserve, settlement

BUNDLE = "259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7"
store = dhrithi.EvidenceStore.memory("acme")


def attempt(n: int) -> ReservationRequest:
    return ReservationRequest(
        producer="fixture-runtime",
        deployment_id="guide-canary-01",
        subject="guide-agent",
        release_id="guide-r7",
        bundle_sha256=BUNDLE,
        run_id="guide-17",
        trace_id="trace-17",
        rule_id="retrieval-attempt-ceiling",
        operation="retrieve",
        action_key=f"guide-17/retrieve/{n}",
        action_id=f"action-{n}",
        lease_id="lease-a",
        epoch=1,
        worker_id="worker-a",
        limit_inclusive=3,
        time=f"2026-01-01T00:00:0{n}Z",
    )


def report(n: int, observation: str, lease: str = "lease-a") -> None:
    out = observe(
        store,
        settlement(
            "guide-17",
            f"guide-17/retrieve/{n}",
            observation,
            lease_id=lease,
            epoch=1,
            time="2026-01-01T00:00:30Z",
        ),
    )
    print(
        f"attempt {n} {observation:<10} -> {out.status:<17} state {out.state!s:<10} "
        f"used {out.used} refunded {out.refunded} reason {out.reason}"
    )


for n in (1, 2, 3):
    print(f"reserve attempt {n}:", reserve(store, attempt(n)).status)
print()

report(1, "dispatched")  # the call was sent
report(1, "timeout")  # it timed out: the attempt stays counted
report(1, "timeout")  # the same terminal again: a duplicate, nothing changes
report(1, "succeeded")  # a different terminal: refused, the first one is kept
report(2, "succeeded")  # never dispatched: an outcome cannot come first
report(2, "released")  # never dispatched, so released: the slot comes back
report(3, "dispatched")
report(3, "released")  # already sent: a dispatched attempt cannot be refunded
report(3, "dispatched", lease="lease-b")  # another lease may not write
report(9, "dispatched")  # no such reservation
print()

print("attempt 4 after the refund:", reserve(store, attempt(4)).status)
```

<!-- expected: evidence/settle_attempts.py -->
```text
reserve attempt 1: admitted
reserve attempt 2: admitted
reserve attempt 3: admitted

attempt 1 dispatched -> recorded          state dispatched used 3 refunded False reason None
attempt 1 timeout    -> recorded          state settled    used 3 refunded False reason None
attempt 1 timeout    -> duplicate         state settled    used 3 refunded False reason already_settled
attempt 1 succeeded  -> terminal_conflict state settled    used 3 refunded False reason terminal_observation_kept
attempt 2 succeeded  -> invalid_state     state reserved   used 3 refunded False reason not_dispatched
attempt 2 released   -> recorded          state released   used 2 refunded True reason None
attempt 3 dispatched -> recorded          state dispatched used 2 refunded False reason None
attempt 3 released   -> invalid_state     state dispatched used 2 refunded False reason dispatched_attempt_is_consumed
attempt 3 dispatched -> fenced            state dispatched used 2 refunded False reason lease_mismatch
attempt 9 dispatched -> unknown_action    state None       used None refunded False reason unknown_action

attempt 4 after the refund: admitted
```

| Line | Why |
| --- | --- |
| attempt 1 `dispatched` → `recorded` | The call was sent. The state becomes `dispatched`. |
| attempt 1 `timeout` → `recorded` | A terminal outcome. State `settled`; the attempt stays counted, because it was sent. |
| attempt 1 `timeout` again → `duplicate` | The same report twice (a redelivery). Nothing changes; reason `already_settled`. |
| attempt 1 `succeeded` → `terminal_conflict` | A different terminal after one is recorded. The first one, `timeout`, is kept; reason `terminal_observation_kept`. |
| attempt 2 `succeeded` → `invalid_state` | It was never dispatched, so it cannot have finished; reason `not_dispatched`. |
| attempt 2 `released` → `recorded` | The worker decided not to send it. The slot is given back: `used` 3 → 2, `refunded True`. |
| attempt 3 `released` after `dispatched` → `invalid_state` | It was sent, so it cannot be given back; reason `dispatched_attempt_is_consumed`. |
| attempt 3 from `lease-b` → `fenced` | Only the lease that reserved an attempt may report on it; reason `lease_mismatch`. |
| attempt 9 → `unknown_action` | No reservation has that action key. |
| attempt 4 after the refund → `admitted` | The released slot is free again. |

A timeout is the case that matters most. A timed-out call may still have reached the other side, so it must count.
Dhrithi counts it exactly once, and a late `succeeded` for the same attempt cannot change that.

## The same on the command line

![Reserve and settle on the command line: grant lease-a epoch 1, three reservations fill the ceiling of 3, the fourth is rejected with exit 1, attempt 1 is dispatched and then succeeds, and the ledger reads used 3 of 3](../assets/flows/ev-reserve-settle.svg)

Each command reads one JSON file from `examples/evidence/data/`. The full output of each is a record like the
`ReservationOutcome` above; `grep` keeps the status lines:

<!-- console: evidence -->
```console
$ dhrithi budget grant-epoch --run guide-17 --lease lease-a --store e.db --tenant acme
{
  "epoch": 1,
  "lease_id": "lease-a",
  "run_id": "guide-17"
}
$ dhrithi budget reserve data/reserve-1.json --store e.db --tenant acme | grep '"status"'
  "status": "admitted",
$ dhrithi budget reserve data/reserve-2.json --store e.db --tenant acme | grep '"status"'
  "status": "admitted",
$ dhrithi budget reserve data/reserve-3.json --store e.db --tenant acme | grep '"status"'
  "status": "admitted",
$ dhrithi budget reserve data/reserve-4.json --store e.db --tenant acme > out.json; echo "exit $?"
exit 1
$ grep -E '"(status|used)"' out.json
  "status": "rejected",
  "used": 3,
$ dhrithi budget observe data/settle-1-dispatched.json --store e.db --tenant acme | grep '"state"'
  "state": "dispatched",
$ dhrithi budget observe data/settle-1-succeeded.json --store e.db --tenant acme | grep '"state"'
  "state": "settled",
```

`dhrithi budget reserve` exits `0` only when the attempt may be sent (`admitted`, or a `replay` of an admission),
and `1` otherwise, so a shell script can use it directly as a gate.

## Every field of the outcome

`reserve` returns a `ReservationOutcome`:

| Field | Meaning |
| --- | --- |
| `status` | `admitted`, `rejected`, `replay`, `identity_conflict` or `fenced`. |
| `admitted` | Whether the attempt may be sent. For a replay, the answer of the original decision. |
| `new_reservation` | True only when this call took a slot. |
| `decision_id` | `rsv-` and 32 hex digits, fixed for the run and action key. |
| `used_before`, `used_after` | The count before and after the decision, as recorded when it was made. |
| `used` | The ledger's count now (it can differ from `used_after` on a replay). |
| `limit_inclusive` | The ceiling. |
| `state`, `terminal` | The reservation's state (`reserved`, `dispatched`, `settled`, `released`, `rejected`) and its terminal outcome, if any. |
| `decision` | The `dhrithi.decision/1` record stored for it. |
| `request_sha256` | SHA-256 of the request without the fields that may change on a retry. |
| `reason` | Why it was refused: `identity_conflict`, `stale_epoch`, or `null`. |
| `audit_seq` | This call's position in the run's audit log. |

`observe` returns a `SettlementOutcome` with `status` (`recorded`, `duplicate`, `terminal_conflict`,
`invalid_state`, `fenced`, `unknown_action`), `state`, `terminal`, `used`, `refunded`, `reason` and `audit_seq`.

## Common mistakes

- **Reserving after sending.** The ledger can only stop an attempt that has not been sent. Reserve first; send only
  if `admitted` is true.
- **A fresh action key for a retry.** A new key is a new attempt and takes a new slot. Use the same key when you
  retry the *reservation call*; use a new key for a new *attempt*.
- **Never settling.** A reserved slot that is never released stays counted. Report `released` if you decide not to
  send.
- **One limit in one worker, another in the next.** The ceiling is fixed when the run's ledger opens; a different
  `limit_inclusive` raises `budget_limit_mismatch`.

## What you learned

- Reserve before sending; the ledger decides in one transaction, so workers sharing a run cannot overspend.
- A retry of the same request is a `replay` and takes nothing; the same key with a different request is refused.
- Epochs fence off a replaced worker. Settlements record what happened; only `released` before dispatch refunds.

**Next:** [4. Who may do what](04-who-may-do-what.md). The full design is in
[Budget ledger](../concepts/budget-ledger.md) and the exact rules in the [reference](../reference/budget-ledger.md).
