# Dhrithi documentation

Dhrithi checks that a limit written in a requirement is the limit an agent runtime claims to enforce and the
limit its decisions applied. It does this with three strict JSON records and a few pure operations over them.

## The three records

| Record | Written by | Says |
| --- | --- | --- |
| Contract bundle (`dhrithi.contract/1`) | `compile_contract` | These rules, from these sources, for this subject and release |
| Receipt (`dhrithi.receipt/1`) | a runtime adapter | For bundle `<sha256>` in deployment `<id>`, I claim each rule in this mode at this point |
| Decision (`dhrithi.decision/1`) | a runtime adapter | For this action, with this much used, I admitted or rejected before dispatch |

The bundle is addressed by the SHA-256 of its canonical bytes. Receipts and decisions name that digest, so a
receipt for a different bundle, release or deployment is an identity mismatch, never partial coverage.

## Start here

New to Dhrithi? The **Learn** track takes you from nothing to using every main part, one short lesson at a time.
Every command and output in it is checked against a real run on each docs build.

![Three records: a requirement compiled into a contract bundle, a runtime's receipt naming the bundle by digest, and a decision event](assets/figures/three-records.svg)

| Lesson | You will |
| --- | --- |
| [1. What Dhrithi is](learn/01-what-dhrithi-is.md) | See the problem and the three records, and decide whether Dhrithi fits |
| [2. Install and first run](learn/02-first-run.md) | Compile a requirement, digest, validate and check coverage |
| [3. A document on the wire](learn/03-a-document-on-the-wire.md) | Learn the strict JSON rules, closed schemas and versions |
| [4. The same bytes everywhere](learn/04-the-same-bytes-everywhere.md) | Compute a digest any program can reproduce |
| [5. Validating, and reading a reason code](learn/05-validating-and-reason-codes.md) | Read an issue and find any of the 39 codes |
| [6. Obligations and coverage](learn/06-obligations-and-coverage.md) | Find what a receipt is missing, and fix it |
| [7. Decisions and verdicts](learn/07-decisions-and-verdicts.md) | Apply the admission rule and combine checks |
| [8. Keeping evidence](learn/08-keeping-evidence.md) | See why a repeated delivery does no harm |
| [9. Spending within a budget](learn/09-spending-within-a-budget.md) | Reserve attempts against a run's limit |
| [10. Proving it later](learn/10-proving-it-later.md) | Write a manifest and verify a folder offline |
| [11. Using the command line](learn/11-using-the-command-line.md) | Use exit statuses in scripts and CI |
| [12. Using it from a service](learn/12-using-it-from-a-service.md) | Batch calls, errors, limits and measured speed |
| [13. Where to go next](learn/13-where-to-go-next.md) | The map of the package and of these docs |

After the Learn track, the **Evidence** track goes deeper into the evidence side in nine lessons: the same
message twice, an evidence store, two workers on one budget, capability binding, observation windows, SLOs,
regression cases, a folder for an auditor, and batch calls. Start with
[Evidence 1. The same message twice](evidence/01-the-same-message-twice.md).

Stuck? [Troubleshooting](learn/troubleshooting.md) starts from the code or status you see; the
[FAQ](learn/faq.md) and [glossary](learn/glossary.md) answer the rest.

## Where to go

- **Understand it**: [Wire and canonical bytes](concepts/wire-and-canonical-bytes.md),
  [Validation and reason codes](concepts/validation-and-reason-codes.md), [Coverage](concepts/coverage.md),
  [Decisions and verdicts](concepts/decisions-and-verdicts.md), [Architecture](concepts/architecture.md),
  [Evidence store and redelivery](concepts/evidence-store-and-redelivery.md), [Budget ledger](concepts/budget-ledger.md),
  [Capability binding](concepts/capability-binding.md),
  [Observation windows and SLO](concepts/observation-windows-and-slo.md),
  [Regression cases](concepts/regression-cases.md), [Provenance](concepts/provenance.md),
  [ADR 0001: a Rust core](adr/0001-rust-core.md), [Open questions](open-questions.md).
- **See where it applies**: [an agent proves it did its task](applications/agent-proves-its-task.md),
  [an auditor recomputes decisions](applications/auditor-recomputes-decisions.md),
  [a pipeline receives the same event twice](applications/pipeline-same-event-twice.md),
  [a retrying agent within its attempts](applications/retrying-agent-attempts.md),
  [an audit hand-over across releases](applications/audit-handover.md),
  [Dhrithi inside Ananke Plexus](applications/with-ananke-plexus.md).
- **Use it**: [Getting started](guides/getting-started.md), [Python API](reference/python-api.md),
  [CLI](reference/cli.md), [Reason codes](reference/reason-codes.md), [Wire profile](reference/wire-profile.md).
- **Check it**: [Traceability](traceability.md) maps every acceptance criterion to its named tests and says what
  each does not prove. [Benchmarks](../benchmarks/README.md) are measured, including where Dhrithi is slower.
- **Release it**: [Release guide](guides/release.md), [Security findings](guides/security-findings.md).

## What Dhrithi does not decide

Dhrithi reports. Whether a release ships is the consumer's decision: `aggregate_verdict` gives the hard-gate
semantics (`fail` > `unknown` > `pass`) for conformance, and the caller applies its own policy to the result.

## Evidence and runtime semantics

- **Budget and provenance.** The [budget ledger](reference/budget-ledger.md) reserves attempts atomically
  against a root-run ceiling. The [evidence manifest and offline verifier](reference/provenance.md) join
  bundles, receipts and decisions by digest.
- **Observed evidence**, kept apart from what was claimed:
  - [observation windows](reference/observation-windows.md): counter deltas with denominators, freshness,
    resets, and capture time kept apart from receive time;
  - [SLO evaluation](reference/slo.md): burn rates under a pinned definition, multi-window alerts, offline
    experiment stop conditions and fixture quality;
  - [capability binding](reference/capability-binding.md): a binding for each grant with every rejection
    reason, and results kept by run ID, in memory or in the evidence store;
  - [regression cases](reference/regression-cases.md): an incident becomes a sanitized case with reviewed oracle
    revisions and a causal-recovery check.
- **Speed and records.** The [bytes and batch API](reference/batch-api.md) covers many-record entry points
  and the thread policy. [JSON Schemas](reference/schemas.md) covers the shipped schema files.
- **Worked example.** The [guide-agent example](guides/guide-agent-example.md) puts forecast, claimed coverage
  and observed verdict side by side, as a synthetic executed fixture.

