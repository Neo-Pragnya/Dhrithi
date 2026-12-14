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
