---
title: "13. Where to go next"
description: "A map of the package and of these docs: what each part is for and which page to read next."
---

# 13. Where to go next

You have seen every main part of Dhrithi once. This page is the map: what each part of the package is for, and
where in these docs to read more about it.

![The map of the package: records, contracts, coverage and decisions in the first row; evidence store, budget ledger, proving it later, and signals and cases in the second](../assets/figures/package-map.svg)

## By part of the package

| Part | What it is for | Lesson | Concept | Reference |
| --- | --- | --- | --- | --- |
| Records | Read and check the three records | [3](03-a-document-on-the-wire.md), [4](04-the-same-bytes-everywhere.md), [5](05-validating-and-reason-codes.md) | [Wire and canonical bytes](../concepts/wire-and-canonical-bytes.md), [Validation and reason codes](../concepts/validation-and-reason-codes.md) | [Wire profile](../reference/wire-profile.md), [Schemas](../reference/schemas.md), [Reason codes](../reference/reason-codes.md) |
| Contracts | Turn requirements into a bundle | [2](02-first-run.md) | [Architecture](../concepts/architecture.md) | [Python API](../reference/python-api.md) |
| Coverage | Does a receipt claim every rule? | [6](06-obligations-and-coverage.md) | [Coverage](../concepts/coverage.md) | [Python API](../reference/python-api.md) |
| Decisions | Admission and verdicts | [7](07-decisions-and-verdicts.md) | [Decisions and verdicts](../concepts/decisions-and-verdicts.md) | [Python API](../reference/python-api.md) |
| Evidence store | Keep events; redelivery is safe | [8](08-keeping-evidence.md) | — | [Batch API](../reference/batch-api.md) |
| Budget ledger | Reserve within one ceiling | [9](09-spending-within-a-budget.md) | — | [Budget ledger](../reference/budget-ledger.md) |
| Proving it later | A manifest anyone can verify | [10](10-proving-it-later.md) | — | [Provenance](../reference/provenance.md) |
| Signals and cases | Windows, SLOs, binding, regressions | — | — | [Observation windows](../reference/observation-windows.md), [SLO](../reference/slo.md), [Capability binding](../reference/capability-binding.md), [Regression cases](../reference/regression-cases.md) |

## By what you want to do

- **See a whole example run end to end.** The [guide-agent example](../guides/guide-agent-example.md) joins
  coverage, a decision and a domain check into one evidence record per case.
- **See where it applies.** The [applications](../applications/agent-proves-its-task.md) work through concrete
  situations, each with a checked script.
- **Look something up.** The [glossary](glossary.md) defines every term these lessons used;
  [FAQ](faq.md) and [troubleshooting](troubleshooting.md) answer common questions and errors.
- **Check what is proven.** [Traceability](../traceability.md) lists each acceptance criterion with its test;
  [open questions](../open-questions.md) lists what is still undecided.

## What Dhrithi does not do

It checks records. It does not watch a runtime: a receipt is the runtime's own claim, and decision events are the
runtime's own report. The `evidence` field of a coverage report says what each conclusion rests on. Dhrithi also
does not decide whether to release; a verdict is the evidence for that decision.

**Back to the start:** [1. What Dhrithi is](01-what-dhrithi-is.md).
