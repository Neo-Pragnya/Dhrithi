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
