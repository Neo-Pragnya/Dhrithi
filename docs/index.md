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
  each does not prove. [Benchmarks](../benchmarks/RESULTS.md) are measured, including where Dhrithi is slower.
- **Release it**: [Release guide](guides/release.md), [Security findings](guides/security-findings.md).

## What Dhrithi does not decide

Dhrithi reports. Whether a release ships is the consumer's decision: `aggregate_verdict` gives the hard-gate
semantics (`fail` > `unknown` > `pass`) for conformance, and the caller applies its own policy to the result.

<!-- --- ledger (Stage B) --- -->

Stage B adds the [bytes and batch API](reference/batch-api.md), the [budget ledger](reference/budget-ledger.md) and
the [evidence manifest and offline verifier](reference/provenance.md). Their measured performance is in
[ledger benchmarks](../benchmarks/ledger-RESULTS.md).
