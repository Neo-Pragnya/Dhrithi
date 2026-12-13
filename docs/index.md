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

## Where to go

- **Use it**: [Getting started](guides/getting-started.md), [Python API](reference/python-api.md),
  [CLI](reference/cli.md), [Reason codes](reference/reason-codes.md), [Wire profile](reference/wire-profile.md).
- **Understand it**: [Architecture](concepts/architecture.md), [ADR 0001: a Rust core](adr/0001-rust-core.md),
  [Open questions](open-questions.md).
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

