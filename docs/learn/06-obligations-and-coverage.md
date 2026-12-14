---
title: "6. Obligations and coverage"
description: "What was required, what a runtime's receipt claims, and what is missing: reading a coverage report rule by rule."
---

# 6. Obligations and coverage

A contract bundle lists **obligations**: rules a runtime must enforce. A runtime answers with a **receipt** that
claims, rule by rule, what it does. **Coverage** compares the two and says, for each rule, whether the claim meets
the requirement, and for the whole bundle, whether every rule is covered. This lesson works through a receipt that
falls short and fixes it. Time: about 20 minutes.

The script is [`examples/learn/06_coverage.py`](../../examples/learn/06_coverage.py). It uses two files from
`examples/data/`: `requirements-three-rules.json` (three rules for the guide agent) and `receipt-partial.json` (a
receipt that does not claim all of them). Both are a synthetic fixture.

## What is required, what is claimed

The three rules each limit one operation per run: at most 1 `export`, 3 `retrieve` and 5 `search` attempts. All
three must be **enforced before dispatch**: the runtime must refuse the call before it is sent, not notice
afterwards.

The receipt claims less:

![Three rules required by the bundle; the receipt claims export only in observe mode after dispatch, retrieval as required, and search not at all; status insufficient_coverage, preventive 1 of 3, observational 1 of 3](../assets/figures/coverage.svg)

## The checks, in order

Coverage checks in a fixed order, like validation:

1. **Schema major** of both records.
2. **Identity**: the receipt must name the same subject, release and bundle digest as the bundle, and come from
   the deployment you expected. If any of these differ, the receipt is about something else. The status is
   `identity_mismatch` and no rule is compared.
3. **Rules**: each rule of the bundle is looked up in the receipt by `rule_id` and compared field by field:
   operation, scope, unit, enforcement point and mode.
4. **Totals**: two ratios and one status.

Step through five real cases (the full receipt, the partial one, the wrong deployment, a receipt for another
bundle, and one with a decision event):

<!-- explainer: coverage -->

## The four rule assessments

| Assessment | The receipt … | Counts toward |
| --- | --- | --- |
| `supported` | claims the rule exactly as required | `preventive` |
| `observe_only` | claims the same operation, unit and scope in mode `observe`, at any enforcement point | `observational` |
| `unsupported` | claims it any other way that differs: another operation, unit or scope, mode `unsupported`, or `enforce` at another point | neither |
| `not_claimed` | has no claim for this rule | neither |

A fifth value, `not_evaluated`, appears on every rule when identity failed.

`preventive` is the number of `supported` rules out of the rules that must be enforced. `observational` is the
number of `observe_only` rules out of the same total. The status is `supported` only when every rule is
supported, and the receipt claims no rule the bundle does not have. Otherwise it is `insufficient_coverage`.

## Run it on the command line

![dhrithi compile on three rules, dhrithi coverage with the partial receipt (insufficient_coverage, exit 1), then with deployment guide-prod-01 (identity_mismatch, exit 1)](../assets/flows/coverage.svg)

## Find what is missing, then fix it

The script assesses the partial receipt, prints each rule's gaps, then fixes the receipt and assesses again:

<!-- example: learn/06_coverage.py -->
```python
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
```

What it prints:

<!-- expected: learn/06_coverage.py -->
```text
status: insufficient_coverage
preventive: 1 of 3
observational: 1 of 3
  export-attempt-ceiling     observe_only enforcement_point is after_dispatch, before_dispatch required, mode is observe, enforce required
  retrieval-attempt-ceiling  supported    
  search-attempt-ceiling     not_claimed  
after the fix: supported | preventive: 3 of 3
with a stray claim: insufficient_coverage [('unknown_rule_claimed', 'receipt.coverage.upload-attempt-ceiling')]
```

Reading the output:

- `status: insufficient_coverage`, with `preventive: 1 of 3` and `observational: 1 of 3`.
- The export rule is `observe_only`. Its mismatches say exactly what differs: the receipt claims
  `after_dispatch` where `before_dispatch` is required, and `observe` where `enforce` is required.
- The retrieval rule is `supported`; the search rule is `not_claimed`.
- After the fix (enforce export before dispatch, and claim search), the status is `supported`, 3 of 3.
- A claim for a rule the bundle does not have (`upload-attempt-ceiling`) is reported as `unknown_rule_claimed`.
  The status drops back to `insufficient_coverage`, even though every required rule is supported.

## What coverage does not tell you

A receipt is a **claim**. `supported` means the runtime *says* it enforces each rule as required. The report
says so itself, in its `evidence` field:

- `supported: claimed_by_receipt`: the basis is the receipt.
- `exercised`: `not_assessed` unless you pass decision events. With events, each rule gets an `exercised` count:
  how many of the runtime's own decisions applied that rule ([lesson 7](07-decisions-and-verdicts.md)).
- `complete: not_assessed`: whether every call went through the check is never assessed by coverage.

## What you learned

- Coverage compares a bundle's obligations with a receipt's claims, identity first, then rule by rule.
- Each rule is `supported`, `observe_only`, `unsupported` or `not_claimed`, with the mismatched fields named.
- `supported` overall needs every rule supported and no stray claims. It rests on the receipt's claim; decision
  events add what was exercised.

Go deeper: [Coverage](../concepts/coverage.md).

**Next:** [7. Decisions and verdicts](07-decisions-and-verdicts.md).
