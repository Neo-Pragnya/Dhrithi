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
