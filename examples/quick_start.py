"""Quick start: the main parts of Dhrithi in one short script.

Compiles a requirement into a contract bundle, checks a runtime's receipt against it, decides one admission,
keeps a decision event (twice, to show a redelivery is harmless) and combines the checks into a verdict. Reads the
synthetic fixture in examples/data/. Run from the examples/ folder.
"""

import json
from pathlib import Path

import dhrithi

data = Path("data")
requirements = json.loads((data / "requirements.json").read_text(encoding="utf-8"))
receipt = json.loads((data / "receipt.json").read_text(encoding="utf-8"))
decision = json.loads((data / "decision.json").read_text(encoding="utf-8"))

# 1. The rule as people wrote it becomes a contract bundle, named by its digest.
bundle = dhrithi.compile_contract(requirements, "guide-r7")
print("bundle:", bundle.bundle_sha256)

# 2. Does the runtime's receipt claim every rule of this bundle, at this deployment?
coverage = dhrithi.assess_coverage(bundle.bundle, receipt, "guide-canary-01", [decision])
print("coverage:", coverage.status)
print("rules enforced as required:", coverage.preventive.covered, "of", coverage.preventive.total)

# 3. May a fourth attempt go ahead under "at most 3"?
admission = dhrithi.evaluate_admission(current=3, increment=1, limit_inclusive=3)
print("admission:", admission.action)

# 4. Keep the runtime's decision event. The same delivery again is recognised as a duplicate.
store = dhrithi.EvidenceStore.memory("tenant-a", "guide-canary-01")
print("import:", dhrithi.record_event(store, decision, bundle=bundle.bundle).status)
print("again:", dhrithi.record_event(store, decision, bundle=bundle.bundle).status)

# 5. Combine mandatory checks: any fail is a fail, any unknown is inconclusive.
verdict = dhrithi.aggregate_verdict(
    [dhrithi.CheckResult("coverage", "pass"), dhrithi.CheckResult("task-result", "unknown")]
)
print("verdict:", verdict.status, "| missing:", list(verdict.missing))
