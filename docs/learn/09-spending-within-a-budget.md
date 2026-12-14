---
title: "9. Spending within a budget"
description: "The budget ledger: reserve an attempt before you make it, so a run never goes over its limit, even with several workers and retried requests."
---

# 9. Spending within a budget

Admission ([lesson 7](07-decisions-and-verdicts.md)) answers one question with numbers you supply. In a real run,
someone has to keep the count: the run may have several workers, each making attempts, and requests may be sent
twice. The **budget ledger** keeps that count inside the evidence store, so every reservation is decided against
the true total. Time: about 10 minutes. The script is
[`examples/learn/09_budget.py`](../../examples/learn/09_budget.py).

## Reserve before you act

Before an attempt, a worker sends a **reservation request**: the run, the rule, the limit, and an `action_key`
that names this one attempt. The ledger decides in one step (one transaction on SQLite, one lock in memory):

- `admitted` if `used + requested_increment <= limit_inclusive`. The count goes up.
- `rejected` otherwise. The count stays.
- `replay` if this `action_key` was already decided for the run with the same request. The earlier answer comes
  back and nothing new is spent.

Every admission and rejection is also written as a `dhrithi.decision/1` event, the record from lesson 7.

## Run it

<!-- example: learn/09_budget.py -->
```python
"""Lesson 9: spending within a budget.

Reserves retrieval attempts against a limit of 3 for one run: three are admitted, the fourth is rejected, and a
retransmitted request gets its earlier answer back without spending anything. Run from the examples/learn/
folder.
"""

import dhrithi

store = dhrithi.EvidenceStore.memory("tenant-a", "guide-canary-01")
BUNDLE = "259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7"


def request(n: int, worker: str = "worker-a") -> dhrithi.ReservationRequest:
    """The reservation for attempt n of run guide-17 (action_key names the attempt)."""
    return dhrithi.ReservationRequest(
        producer="runtime-1",
        deployment_id="guide-canary-01",
        subject="guide-agent",
        release_id="guide-r7",
        bundle_sha256=BUNDLE,
        run_id="guide-17",
        trace_id=f"trace-17-{n}",
        rule_id="retrieval-attempt-ceiling",
        operation="retrieve",
        action_key=f"guide-17/retrieve/{n}",
        action_id=f"action-{n}",
        lease_id="lease-a",
        epoch=1,
        worker_id=worker,
        limit_inclusive=3,
        time=f"2026-01-01T00:00:0{n}Z",
    )


for n in (1, 2, 3, 4):
    out = dhrithi.reserve(store, request(n))
    print(
        f"attempt {n}: {out.status:9} used {out.used_before} -> {out.used_after} of {out.limit_inclusive}"
    )

# The same attempt sent again (a retry of the message, from another worker) is a replay: nothing new is spent.
out = dhrithi.reserve(store, request(2, worker="worker-b"))
print(f"attempt 2 again: {out.status} | new_reservation: {out.new_reservation} | used: {out.used}")

# Every admission and rejection was also written as a decision event.
actions = [e.payload["action"] for e in store.events()]
print("decision events:", actions)
```

What it prints:

<!-- expected: learn/09_budget.py -->
```text
attempt 1: admitted  used 0 -> 1 of 3
attempt 2: admitted  used 1 -> 2 of 3
attempt 3: admitted  used 2 -> 3 of 3
attempt 4: rejected  used 3 -> 3 of 3
attempt 2 again: replay | new_reservation: False | used: 3
decision events: ['admit_before_dispatch', 'admit_before_dispatch', 'admit_before_dispatch', 'reject_before_dispatch']
```

- Attempts 1 to 3 are admitted; the count goes 0 → 1 → 2 → 3.
- Attempt 4 is rejected; the count stays at 3.
- Attempt 2 sent again, from another worker, is a `replay`: `new_reservation` is false and the count is still 3.
  Retrying a request cannot spend the budget twice.
- The store holds four decision events: three admissions and one rejection.

## There is more

The ledger also handles leases and **epochs**: when a worker is replaced, the new one gets a higher epoch and
writes from the old one are refused (`fenced`). After dispatch, workers report what happened (`observe`). The
[budget ledger reference](../reference/budget-ledger.md) has the full order of checks and every status.

## What you learned

- Reserve each attempt before making it; the ledger keeps the true count for the whole run.
- `admitted`, `rejected` or `replay`: a retried request gets its first answer back.
- Each decision is recorded as a decision event.

**Next:** [10. Proving it later](10-proving-it-later.md).
