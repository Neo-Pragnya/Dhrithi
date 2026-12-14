---
title: "An auditor recomputes decisions"
description: "Two services exchange decision events; an auditor with only the contract and the events checks each one without trusting either service."
---

# Two services exchange decisions that an auditor can recompute

## The situation

A runtime service decides, attempt by attempt, whether an agent may make another retrieval call, and sends a
decision event for each decision to a billing service. The two services are run by different teams. Months later
an auditor is asked: were the limits applied as the contract says? The auditor has the contract bundle and the
events the billing service received, and should not have to trust either service's code.

## What makes the events checkable

Each `dhrithi.decision/1` event carries everything needed to recompute it:

- the numbers: `current`, `requested_increment`, `limit_inclusive`, and the `action` taken;
- what it applied: subject, release, bundle digest, deployment, rule, operation, scope, unit and point.

So the auditor can check four things without any other input:

| Check | How | Catches |
| --- | --- | --- |
| Is it a valid record? | `validate(event)` | Malformed or edited records |
| Does the action follow from its own numbers? | Part of validation | An action changed after the fact (`action_contradicts_limit`) |
| Does it use the contract's rule? | Import against the bundle | A decision made with another limit, operation or rule (`bundle_join_failed`) |
| Does the contract give the same answer? | `evaluate_admission(current, increment, contract_limit)` | A decision that is self-consistent but not what the contract allows |

## The script

[`examples/applications/auditor_recomputes_decisions.py`](../../examples/applications/auditor_recomputes_decisions.py)
builds the five events the billing service received, from the fixture event in `examples/data/`, and audits them:

<!-- example: applications/auditor_recomputes_decisions.py -->
```python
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
```

What it prints:

<!-- expected: applications/auditor_recomputes_decisions.py -->
```text
contract rule: retrieval-attempt-ceiling limit_inclusive 3
bundle: 259b66771e8aa8cc...
evt-001 0+1<=3 admit_before_dispatch: valid, joins the bundle, recomputed: agrees
evt-002 1+1<=3 admit_before_dispatch: valid, joins the bundle, recomputed: agrees
evt-003 2+1<=3 admit_before_dispatch: valid, joins the bundle, recomputed: agrees
evt-004 3+1<=3 admit_before_dispatch: invalid ['action_contradicts_limit']
evt-005 3+1<=4 admit_before_dispatch: valid, does not join: bundle_join_failed, recomputed: contract says reject_before_dispatch
event digests: ['918dd20c', 'f51f5660', 'c0c5cfa9']
```

## Reading the result

- **Events 1 to 3** are valid, join the bundle, and recomputing them with the contract's limit gives the same
  action. Attempts 1, 2 and 3 of at most 3 were admitted.
- **Event 4** says 3 + 1 against a limit of 3 was admitted. That is impossible under the rule, and validation
  says so: `action_contradicts_limit`. An event edited after the fact cannot hide.
- **Event 5** is self-consistent: 3 + 1 against a limit of 4 is an admission. But the contract's limit is 3. The
  import against the bundle refuses it with `bundle_join_failed`, and recomputing with the contract's limit gives
  `reject_before_dispatch`. The runtime applied the wrong limit; the auditor can say exactly which decision and
  by how much.
- **Event digests** are SHA-256 of each event's canonical bytes. Both services can compute them from their own
  copies to show they hold the same records, whatever formatting each one stored.

## In practice

- Keep the events in an evidence store or in files listed in a manifest, so the set itself can be verified
  ([lesson 10](../learn/10-proving-it-later.md)).
- `record_events(store, events, bundle=bundle)` runs the validation and the join for a whole batch in one call;
  see [lesson 12](../learn/12-using-it-from-a-service.md).

## Related

- [Decisions and verdicts](../concepts/decisions-and-verdicts.md)
- [Wire and canonical bytes](../concepts/wire-and-canonical-bytes.md)
