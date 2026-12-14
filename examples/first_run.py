"""First run: compile a requirement, check the bundle, and assess a runtime's receipt against it.

Reads data/requirements.json and data/receipt.json (a synthetic fixture, not a real runtime's output) and
prints each result with the field names the docs explain in "Install and first run".
"""

import json
from pathlib import Path

import dhrithi

requirements = json.loads(Path("data/requirements.json").read_text(encoding="utf-8"))
receipt = json.loads(Path("data/receipt.json").read_text(encoding="utf-8"))

# 1. Compile the requirement set into a contract bundle for release guide-r7.
bundle = dhrithi.compile_contract(requirements, "guide-r7")
print("bundle_sha256:", bundle.bundle_sha256)
rule = bundle.bundle["rules"][0]
print("rule:", rule["rule_id"], "limit_inclusive =", rule["limit_inclusive"])

# 2. The bundle is a valid dhrithi.contract/1 record.
report = dhrithi.validate(bundle.bundle)
print("valid:", report.valid, "| kind:", report.kind, "| issues:", list(report.codes))

# 3. Does the runtime's receipt claim every rule of exactly this bundle, at this deployment?
coverage = dhrithi.assess_coverage(bundle.bundle, receipt, "guide-canary-01")
print("coverage status:", coverage.status)
print("preventive:", coverage.preventive)
print("observational:", coverage.observational)
for r in coverage.rules:
    print("rule", r.rule_id, "->", r.assessment)
print("evidence:", dict(sorted(coverage.evidence.items())))
