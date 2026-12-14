"""Application: two services exchange decisions that an auditor can recompute.

A runtime service decides whether each retrieval attempt may go ahead and sends a decision event for every
decision to a billing service. Later an auditor, who has only the contract bundle and the events, checks every
event without trusting either service: is it a valid record, does its action follow from its own numbers, does it
use the contract's limit, and does recomputing the admission give the same answer? One event was edited after the
fact and one was decided with the wrong limit. All inputs are synthetic. Run from the examples/applications/ folder.
"""

import json
from pathlib import Path

import dhrithi

DATA = Path("../data")
bundle = json.loads((DATA / "contract.json").read_text(encoding="utf-8"))
template = json.loads((DATA / "decision.json").read_text(encoding="utf-8"))
rule = bundle["rules"][0]


def event(n, current, action, limit=3):
    """Decision event n of run guide-17, as the runtime service would send it."""
    return dict(
        template,
        event_id=f"evt-00{n}",
        action_id=f"action-00{n}",
        time=f"2026-01-01T00:00:0{n}Z",
        current=current,
        limit_inclusive=limit,
        action=action,
    )


# What the billing service received.
received = [
    event(1, 0, "admit_before_dispatch"),
    event(2, 1, "admit_before_dispatch"),
    event(3, 2, "admit_before_dispatch"),
    event(4, 3, "admit_before_dispatch"),  # edited later: this attempt was really rejected
    # Event 5 was decided against a limit of 4, not the contract's 3.
    event(5, 3, "admit_before_dispatch", limit=4),
]

print("contract rule:", rule["rule_id"], "limit_inclusive", rule["limit_inclusive"])
print("bundle:", dhrithi.content_digest(bundle)[:16] + "...")
for e in received:
    label = f"{e['event_id']} {e['current']}+{e['requested_increment']}<={e['limit_inclusive']} {e['action']}"
    report = dhrithi.validate(e)
    if not report.valid:
        print(f"{label}: invalid {list(report.codes)}")
        continue
    # Recompute the admission with the contract's limit, not the event's.
    redo = dhrithi.evaluate_admission(
        e["current"], e["requested_increment"], rule["limit_inclusive"]
    )
    try:
        dhrithi.record_event(dhrithi.EvidenceStore.memory("audit"), e, bundle=bundle)
        joined = "joins the bundle"
    except dhrithi.DhrithiError as err:
        joined = f"does not join: {err.code}"
    agrees = "agrees" if redo.action == e["action"] else f"contract says {redo.action}"
    print(f"{label}: valid, {joined}, recomputed: {agrees}")

# The digest of each event lets both services prove they hold the same records.
print("event digests:", [dhrithi.content_digest(e)[:8] for e in received[:3]])
