---
title: "An agent proves it did its task"
description: "An orchestrator accepts an agent's work only when the runtime's receipt covers the contract, its decisions are valid, and the task result passed."
---

# An agent must show it did what its task required

## The situation

An orchestrator hands tasks to agents that run inside some runtime. Each task comes with rules: here, at most 3
retrieval attempts per run, enforced before each call is sent. When an agent hands its work back, the
orchestrator has to decide whether to accept it. "The answer looks right" is not enough: it also needs to know
that the runtime was set up to enforce the task's rules, and that the decisions the runtime reports are
consistent with them.

## What Dhrithi gives the orchestrator

- The task's rules compiled into a **contract bundle** with a digest, kept with the task.
- **Coverage**: the runtime's receipt must claim every rule of exactly that bundle, for the deployment the task
  ran on.
- **Decision events**, imported against the bundle: each must be valid, agree with its own numbers, and use the
  bundle's limit.
- A **verdict** over these checks plus the task's own result check, where a failure cannot be outvoted and a
  missing result is not a pass.

What Dhrithi does not do here: judge the agent's answer. The task-result check is the orchestrator's own; the
script below takes its outcome as an input.

## The checks

| Mandatory check | Passes when | Dhrithi call |
| --- | --- | --- |
| `coverage` | The receipt's status is `supported` | `assess_coverage(bundle, receipt, deployment, events)` |
| `decisions` | Every decision event is `accepted` into the store, joined to the bundle | `record_events(store, events, bundle=bundle)` |
| `task-result` | The orchestrator's own check passed | (input) |

The work is accepted only on a `pass` verdict.

## The script

[`examples/applications/agent_proves_its_task.py`](../../examples/applications/agent_proves_its_task.py) runs the
checks on three hand-ins, using the synthetic fixture in `examples/data/`:

<!-- example: applications/agent_proves_its_task.py -->
```python
"""Application: an agent must show it did what its task required before its work is accepted.

An orchestrator hands a task to an agent runtime under a contract: at most 3 retrieval attempts per run, enforced
before dispatch. When the runtime reports back, the orchestrator accepts the work only if three mandatory checks
pass: the runtime's receipt covers the contract, every decision event it sent is valid and joins to the contract,
and the task's own result check passed. The domain result is an input here (a stand-in for the orchestrator's own
check); Dhrithi does not judge answers. Three hand-ins are assessed: a complete one, one whose receipt only
observes the rule, and one whose result is not known yet. All inputs are synthetic. Run from the examples/applications/
folder.
"""

import copy
import json
from pathlib import Path

import dhrithi

DATA = Path("../data")
requirements = json.loads((DATA / "requirements.json").read_text(encoding="utf-8"))
receipt = json.loads((DATA / "receipt.json").read_text(encoding="utf-8"))
decision = json.loads((DATA / "decision.json").read_text(encoding="utf-8"))

# The orchestrator compiles the contract once and keeps its digest with the task.
bundle = dhrithi.compile_contract(requirements, "guide-r7")
print("task contract:", bundle.bundle_sha256[:16] + "...")


def accept(name, receipt, events, domain_result):
    """Run the three mandatory checks on one hand-in and print the verdict."""
    print(f"\n== {name}")
    coverage = dhrithi.assess_coverage(bundle.bundle, receipt, "guide-canary-01", events)
    print("coverage:", coverage.status, "| exercised:", [r.exercised for r in coverage.rules])

    store = dhrithi.EvidenceStore.memory("orchestrator", "guide-canary-01")
    imported = dhrithi.record_events(store, events, bundle=bundle.bundle)
    print("events:", imported.statuses)

    checks = [
        dhrithi.CheckResult("coverage", "pass" if coverage.status == "supported" else "fail"),
        dhrithi.CheckResult(
            "decisions", "pass" if all(s == "accepted" for s in imported.statuses) else "fail"
        ),
        dhrithi.CheckResult("task-result", domain_result),
    ]
    verdict = dhrithi.aggregate_verdict(checks)
    print(
        "verdict:",
        verdict.status,
        "| failed:",
        list(verdict.failed),
        "| missing:",
        list(verdict.missing),
    )
    print("accepted:", verdict.status == "pass")


# 1. A complete hand-in: the receipt enforces the rule, one valid decision event, the task result passed.
accept("complete hand-in", receipt, [decision], "pass")

# 2. The receipt only observes the rule after dispatch: the runtime could not have stopped a fourth attempt.
observing = copy.deepcopy(receipt)
observing["coverage"][0].update(mode="observe", enforcement_point="after_dispatch")
accept("receipt only observes", observing, [decision], "pass")

# 3. The task result is not known yet: the work is neither accepted nor failed.
accept("result not checked yet", receipt, [decision], "unknown")
```

What it prints:

<!-- expected: applications/agent_proves_its_task.py -->
```text
task contract: 259b66771e8aa8cc...

== complete hand-in
coverage: supported | exercised: [1]
events: ('accepted',)
verdict: pass | failed: [] | missing: []
accepted: True

== receipt only observes
coverage: insufficient_coverage | exercised: [1]
events: ('accepted',)
verdict: fail | failed: ['coverage'] | missing: []
accepted: False

== result not checked yet
coverage: supported | exercised: [1]
events: ('accepted',)
verdict: inconclusive | failed: [] | missing: ['task-result']
accepted: False
```

## Reading the result

- **Complete hand-in.** The receipt covers the contract (`supported`), the one decision event is accepted and
  counts as one exercised case of the rule, and the task result passed. Verdict `pass`: accepted.
- **Receipt only observes.** The runtime claimed to watch the rule after dispatch, not to stop the call before.
  Coverage is `insufficient_coverage`, so the `coverage` check fails and the verdict is `fail`, even though the
  answer passed. A runtime that can only notice a fourth attempt after it happened did not meet the task's rule.
- **Result not checked yet.** Everything Dhrithi checks is in order, but the task result is `unknown`. The verdict
  is `inconclusive` and lists `task-result` as missing. The work is not accepted, and it is not marked failed
  either.

## Keeping the proof

To make the acceptance checkable later, keep the bundle, the receipt, the decision events and a manifest of them
in one folder; `dhrithi verify` checks it offline ([lesson 10](../learn/10-proving-it-later.md)).

## Related

- [Coverage](../concepts/coverage.md) and [Decisions and verdicts](../concepts/decisions-and-verdicts.md)
- The [guide-agent example](../guides/guide-agent-example.md), which joins coverage, a decision and a domain check
  into one evidence record per case
