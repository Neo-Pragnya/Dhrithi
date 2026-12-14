---
title: "7. Decisions and verdicts"
description: "The inclusive admission rule, decision events that must agree with their own numbers, and how mandatory checks combine into one verdict."
---

# 7. Decisions and verdicts

Coverage says what a runtime *claims*. This lesson is about what it *decides*, one action at a time, and how
several checks combine into one answer at the end. Time: about 15 minutes. The script is
[`examples/learn/07_decisions.py`](../../examples/learn/07_decisions.py).

![Admission: 2 used plus 1 within a limit of 3 is admitted; 3 used plus 1 is rejected. Verdict: pass, pass, pass gives pass; an unknown gives inconclusive; a fail gives fail](../assets/figures/decision-verdict.svg)

## Admission: may this action go ahead?

Before an attempt is sent, the runtime asks: with what is already used, does one more stay within the limit?
Dhrithi's rule is exact and **inclusive**:

> admit when `current + increment <= limit_inclusive`

"At most 3 attempts" means the third attempt is allowed and the fourth is not. The word *inclusive* is in the field
name, `limit_inclusive`, so nobody has to guess whether the limit itself counts.

## Decision events: one record per decision

A runtime records each decision as a `dhrithi.decision/1` event. The event carries the numbers it decided with
(`current`, `requested_increment`, `limit_inclusive`) and the `action` it took. Here is the fixture's event, the
fourth retrieval attempt of a run:

<!-- example: data/decision.json -->
```json
{
  "schema": "dhrithi.decision/1",
  "producer": "fixture-runtime",
  "deployment_id": "guide-canary-01",
  "subject": "guide-agent",
  "release_id": "guide-r7",
  "bundle_sha256": "259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7",
  "event_id": "evt-004",
  "run_id": "guide-17",
  "trace_id": "trace-17",
  "rule_id": "retrieval-attempt-ceiling",
  "time": "2026-01-01T00:00:09Z",
  "action_id": "action-004",
  "operation": "retrieve",
  "scope": "root_run",
  "unit": "reserved_attempts",
  "enforcement_point": "before_dispatch",
  "current": 3,
  "requested_increment": 1,
  "limit_inclusive": 3,
  "action": "reject_before_dispatch"
}
```

Dhrithi checks that the action agrees with the numbers. An event that says `admit_before_dispatch` for 3 + 1
against a limit of 3 is invalid, with reason code `action_contradicts_limit`. So a decision record cannot claim an
outcome its own numbers do not support, and anyone can recompute it.

## Verdict: combining checks

At the end of a run, or before a release, several **mandatory checks** have results: coverage passed, a domain
check failed, a trace was incomplete. `aggregate_verdict` combines them with fixed precedence:

1. any `fail` → the verdict is `fail`;
2. otherwise any `unknown` → `inconclusive`;
3. otherwise `pass`.

A failure is never outvoted. An unknown result is never treated as a pass. You can also pass **advisory** values,
such as a similarity score. They are carried into the verdict unchanged and never change its status. Whether to
release is still your decision; the verdict is the evidence for it.

## Run it

<!-- example: learn/07_decisions.py -->
```python
"""Lesson 7: decisions and verdicts.

Shows the inclusive admission rule at its edges, a decision event whose action disagrees with its own numbers,
and how mandatory checks combine into one verdict. Run from the examples/learn/ folder.
"""

import json
from pathlib import Path

import dhrithi

# Admission: current + increment <= limit admits. The limit itself is allowed; one past it is not.
for current, increment, limit in ((2, 1, 3), (3, 1, 3), (0, 3, 3), (0, 4, 3), (0, 1, 0)):
    d = dhrithi.evaluate_admission(current, increment, limit)
    print(f"current {current} + {increment} <= {limit}: {d.action:24} used_after {d.used_after}")

# A decision event records one such decision. Its action must agree with its own numbers.
event = json.loads(Path("../data/decision.json").read_text(encoding="utf-8"))
print(
    "decision:",
    event["current"],
    "+",
    event["requested_increment"],
    "<=",
    event["limit_inclusive"],
    "->",
    event["action"],
)
print("valid:", dhrithi.validate(event).valid)
wrong = dict(event, action="admit_before_dispatch")
report = dhrithi.validate(wrong)
print("action flipped:", report.codes, "|", report.issues[0].message)

# A verdict over mandatory checks: any fail -> fail; else any unknown -> inconclusive; else pass.
for checks in (["pass", "pass"], ["pass", "unknown"], ["unknown", "fail"]):
    print(checks, "->", dhrithi.aggregate_verdict(checks).status)

# Named checks and an advisory score. The score is carried along and never changes the status.
verdict = dhrithi.aggregate_verdict(
    [
        dhrithi.CheckResult("coverage", "pass"),
        dhrithi.CheckResult("domain-oracle", "fail"),
        dhrithi.CheckResult("trace-complete", "unknown"),
    ],
    advisory=[dhrithi.Advisory("similarity", "0.98")],
)
print("status:", verdict.status)
print(
    "passed:",
    verdict.passed,
    "| failed:",
    verdict.failed,
    "| missing:",
    verdict.missing,
    "| total:",
    verdict.total,
)
print("advisory:", verdict.advisory)
```

What it prints:

<!-- expected: learn/07_decisions.py -->
```text
current 2 + 1 <= 3: admit_before_dispatch    used_after 3
current 3 + 1 <= 3: reject_before_dispatch   used_after 3
current 0 + 3 <= 3: admit_before_dispatch    used_after 3
current 0 + 4 <= 3: reject_before_dispatch   used_after 0
current 0 + 1 <= 0: reject_before_dispatch   used_after 0
decision: 3 + 1 <= 3 -> reject_before_dispatch
valid: True
action flipped: ('action_contradicts_limit',) | current 3 + increment 1 against inclusive limit 3 gives reject_before_dispatch, not admit_before_dispatch
['pass', 'pass'] -> pass
['pass', 'unknown'] -> inconclusive
['unknown', 'fail'] -> fail
status: fail
passed: ('coverage',) | failed: ('domain-oracle',) | missing: ('trace-complete',) | total: 3
advisory: (Advisory(name='similarity', value='0.98'),)
```

Reading the output:

- The first five lines walk the admission boundary. `2 + 1 <= 3` and `0 + 3 <= 3` are admitted: the limit itself
  is allowed. `3 + 1` and `0 + 4` are rejected. With a limit of `0`, nothing is admitted.
- `used_after` is the count after the decision: it goes up only when the action is admitted.
- `decision: 3 + 1 <= 3 -> reject_before_dispatch` is the fixture event, and it is valid.
- `action flipped:` the same event claiming `admit_before_dispatch` is refused with `action_contradicts_limit`.
  The message gives the arithmetic.
- The three bare verdicts show the precedence: two passes pass, an unknown makes it inconclusive, a fail wins
  over an unknown.
- The named verdict lists each check by its ID: `passed`, `failed`, and `missing` (the checks whose result was
  `unknown`). The advisory score is carried along as text and does not change `status: fail`.

## On the command line

`dhrithi admission` and `dhrithi verdict` do the same; see [lesson 11](11-using-the-command-line.md). Their exit
status carries the answer: `0` admitted or pass, `1` rejected or fail, `3` inconclusive.

## What you learned

- Admission is `current + increment <= limit_inclusive`: the limit itself is allowed.
- A decision event must agree with its own numbers (`action_contradicts_limit` otherwise).
- A verdict is `fail` if any mandatory check fails, `inconclusive` if any is unknown, else `pass`. Advisory scores
  never change it.

Go deeper: [Decisions and verdicts](../concepts/decisions-and-verdicts.md).

**Next:** [8. Keeping evidence](08-keeping-evidence.md).
