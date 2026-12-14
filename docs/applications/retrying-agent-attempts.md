---
title: "Where this applies: a retrying agent that must not exceed its attempts"
description: "An agent with a flaky retriever retries, loses an acknowledgement and times out, and the budget ledger still holds it to 3 attempts, with decision events that prove it."
---

# A retrying agent that must not exceed its attempts

**The situation.** A guide agent answers questions by retrieving sections of a guide. Its retriever is flaky. The
release `guide-r7` says: at most **3 retrieval attempts per run** (rule `retrieval-attempt-ceiling`). Retrying is
right; retrying without limit is not. And the evidence afterwards must show the limit held, including the attempts
that timed out, because a timed-out call may still have reached the retriever.

**What can go wrong without a ledger.**

- A timeout is not counted, because "it did not finish". The run makes 4 calls.
- The answer to a reservation is lost, the agent asks again, and the retry is counted as a second attempt. The run is
  stopped one attempt early.
- The counting happens in the agent's memory, and a restart forgets it.

**What Dhrithi does.** Every attempt is reserved in the [budget ledger](../concepts/budget-ledger.md) before it is
sent, and settled afterwards. The ledger writes one `dhrithi.decision/1` event per admission or rejection into the
evidence store, so the same store can later answer coverage questions about the run.

## The script

[`examples/evidence/retrying_agent.py`](../../examples/evidence/retrying_agent.py) plays one run. It reads the shared
synthetic contract and receipt from `examples/data/`. Attempt 1 times out, attempt 2 fails, attempt 3 times out, and
the answer to attempt 3's reservation is lost once. Then the agent tries a fourth time. The store is pinned to
`guide-canary-01`, so a request from any other deployment would be refused.

<!-- example: evidence/retrying_agent.py -->
```python
"""A retrying agent that must not exceed its attempts: every try is reserved first, a lost acknowledgement is
replayed, a timeout still counts, and the decision events prove the ceiling held.

The agent may make at most 3 retrieval attempts per run (rule retrieval-attempt-ceiling, guide-r7). Its retriever
is flaky: attempt 1 times out, attempt 2 fails, attempt 3 times out again, and the answer to attempt 3's
reservation is lost once, so the agent sends that reservation again. Then it tries a fourth time.
Synthetic inputs; an in-memory store.
"""

import json
from pathlib import Path

import dhrithi
from dhrithi import ReservationRequest, observe, reserve, settlement

bundle = json.loads(Path("../data/contract.json").read_text(encoding="utf-8"))
receipt = json.loads(Path("../data/receipt.json").read_text(encoding="utf-8"))
digest = dhrithi.content_digest(bundle)
rule = bundle["rules"][0]
store = dhrithi.EvidenceStore.memory("acme", "guide-canary-01")


def request(n: int, second: int) -> ReservationRequest:
    return ReservationRequest(
        producer="fixture-runtime",
        deployment_id="guide-canary-01",
        subject=bundle["subject"],
        release_id=bundle["release_id"],
        bundle_sha256=digest,
        run_id="guide-17",
        trace_id="trace-17",
        rule_id=rule["rule_id"],
        operation=rule["operation"],
        action_key=f"guide-17/retrieve/{n}",
        action_id=f"action-{n}",
        lease_id="lease-a",
        epoch=1,
        worker_id="agent-1",
        limit_inclusive=rule["limit_inclusive"],
        time=f"2026-01-01T00:00:{second:02d}Z",
    )


def settle(n: int, what: str, second: int) -> str:
    cmd = settlement(
        "guide-17",
        f"guide-17/retrieve/{n}",
        what,
        lease_id="lease-a",
        epoch=1,
        time=f"2026-01-01T00:00:{second:02d}Z",
    )
    return observe(store, cmd).status


plan = [(1, "timeout"), (2, "failed"), (3, "timeout"), (4, None)]
second = 0
for n, outcome in plan:
    second += 2
    out = reserve(store, request(n, second))
    print(
        f"attempt {n}: reserve -> {out.status} (used {out.used_before} -> {out.used_after} of {out.limit_inclusive})"
    )
    if n == 3:
        again = reserve(
            store, request(n, second + 1)
        )  # the first answer was lost; same request again
        print(f"attempt {n}: reserve again -> {again.status}, used still {again.used}")
    if out.status != "admitted":
        print(f"attempt {n}: not sent")
        continue
    print(
        f"attempt {n}: dispatched -> {settle(n, 'dispatched', second)}, {outcome} -> {settle(n, outcome, second + 1)}"
    )
print()

state = dhrithi.budget_state(store, "guide-17")
print("used:", state.used(rule["rule_id"]), "of", rule["limit_inclusive"])
print(
    "reservations:",
    [(r["action_key"].rsplit("/", 1)[1], r["state"], r["terminal"]) for r in state.reservations],
)

# The ledger wrote one dhrithi.decision/1 event per admission or rejection into the same store.
events = [e.payload for e in store.events()]
print("decision events:", [(e["current"], e["action"]) for e in events])
cov = dhrithi.assess_coverage(bundle, receipt, "guide-canary-01", events)
print(
    "coverage:",
    cov.status,
    "| exercised:",
    cov.rules[0].exercised,
    "| evidence.exercised:",
    cov.evidence["exercised"],
)
```

<!-- expected: evidence/retrying_agent.py -->
```text
attempt 1: reserve -> admitted (used 0 -> 1 of 3)
attempt 1: dispatched -> recorded, timeout -> recorded
attempt 2: reserve -> admitted (used 1 -> 2 of 3)
attempt 2: dispatched -> recorded, failed -> recorded
attempt 3: reserve -> admitted (used 2 -> 3 of 3)
attempt 3: reserve again -> replay, used still 3
attempt 3: dispatched -> recorded, timeout -> recorded
attempt 4: reserve -> rejected (used 3 -> 3 of 3)
attempt 4: not sent

used: 3 of 3
reservations: [('1', 'settled', 'timeout'), ('2', 'settled', 'failed'), ('3', 'settled', 'timeout'), ('4', 'rejected', None)]
decision events: [(0, 'admit_before_dispatch'), (1, 'admit_before_dispatch'), (2, 'admit_before_dispatch'), (3, 'reject_before_dispatch')]
coverage: supported | exercised: 4 | evidence.exercised: assessed_from_events
```

## Reading the result

| Line | What it shows |
| --- | --- |
| attempts 1–3: `admitted`, used 0 → 1 → 2 → 3 | Each attempt took one slot before it was sent. |
| `timeout -> recorded`, `failed -> recorded` | Each attempt was reported as dispatched, then as finished. Timeouts and failures stay counted. |
| attempt 3: `reserve again -> replay, used still 3` | The lost acknowledgement. The same request comes back with the decision already made; no second slot is taken. |
| attempt 4: `rejected`, `not sent` | 3 + 1 > 3. The agent did not send it, which is the point. |
| `reservations` | Every attempt with its final state and terminal outcome: three `settled`, one `rejected`. |
| `decision events` | Four events, with the used count at decision time (`current` 0, 1, 2, 3) and the action. |
| `coverage: supported \| exercised: 4` | [`assess_coverage`](../reference/python-api.md) with the decision events counts four decisions under the rule: the rule was not only declared but exercised, including the refusal. |

## Making it hold in a real runtime

- **Reserve, then send; never the other way round.** Send only when `admitted` is true.
- **Use the attempt number in the action key** (`guide-17/retrieve/3`), and reuse the same key when you retry the
  *reservation call* itself. That is what makes a lost answer a `replay`.
- **Report `dispatched` as soon as the call is sent,** then the outcome. Report `released` if you decide not to send
  a reserved attempt: only that gives the slot back.
- **Several workers on one run share the ledger,** so the ceiling holds across them; give each its own lease, and
  grant a new epoch when you replace one. See [lesson 3](../evidence/03-two-workers-one-budget.md).
- **Use a SQLite store** (`EvidenceStore.open`) so that a restart does not forget the count.

## What this does not prove

The ledger proves that the count is atomic inside the store. It does not prove that the runtime calls `reserve`
before every attempt, or that it reports dispatches and outcomes truthfully. Those are the runtime's obligations;
the decision events make a missing or contradicting report visible.

Related: [Budget ledger reference](../reference/budget-ledger.md),
[Evidence lesson 3](../evidence/03-two-workers-one-budget.md).
