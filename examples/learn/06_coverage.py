"""Lesson 6: obligations and coverage.

Compiles three rules, assesses a receipt that falls short, prints what is missing, then fixes the receipt and
assesses it again. Run from the examples/learn/ folder.
"""

import copy
import json
from pathlib import Path

import dhrithi

requirements = json.loads(Path("../data/requirements-three-rules.json").read_text(encoding="utf-8"))
receipt = json.loads(Path("../data/receipt-partial.json").read_text(encoding="utf-8"))

bundle = dhrithi.compile_contract(requirements, "guide-r7").bundle
report = dhrithi.assess_coverage(bundle, receipt, "guide-canary-01")

print("status:", report.status)
print("preventive:", report.preventive.covered, "of", report.preventive.total)
print("observational:", report.observational.covered, "of", report.observational.total)
for rule in report.rules:
    gaps = ", ".join(f"{m.field} is {m.claimed}, {m.required} required" for m in rule.mismatches)
    print(f"  {rule.rule_id:26} {rule.assessment:12} {gaps}")

# Fix the receipt: enforce the export rule before dispatch, and claim the search rule.
fixed = copy.deepcopy(receipt)
for claim in fixed["coverage"]:
    if claim["rule_id"] == "export-attempt-ceiling":
        claim.update(enforcement_point="before_dispatch", mode="enforce")
fixed["coverage"].append(
    {
        "rule_id": "search-attempt-ceiling",
        "operation": "search",
        "scope": "root_run",
        "unit": "reserved_attempts",
        "enforcement_point": "before_dispatch",
        "mode": "enforce",
    }
)
again = dhrithi.assess_coverage(bundle, fixed, "guide-canary-01")
print(
    "after the fix:",
    again.status,
    "| preventive:",
    again.preventive.covered,
    "of",
    again.preventive.total,
)

# A claim for a rule the bundle does not have is reported, and keeps the status from being supported.
stray = copy.deepcopy(fixed)
stray["coverage"].append(dict(fixed["coverage"][0], rule_id="upload-attempt-ceiling"))
odd = dhrithi.assess_coverage(bundle, stray, "guide-canary-01")
print("with a stray claim:", odd.status, [(r.code, r.field) for r in odd.reasons])
