# Dhrithi

[![PyPI](https://img.shields.io/pypi/v/dhrithi)](https://pypi.org/project/dhrithi/)
[![Python](https://img.shields.io/pypi/pyversions/dhrithi)](https://pypi.org/project/dhrithi/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

**Prove that the limit you wrote down is the limit that ran.**

A requirement says "no more than three retrieval attempts per run". Somewhere an agent runtime enforces some
limit. Dhrithi connects the two with records you can check:

- **compile** a requirement set into a canonical, digest-addressed **contract bundle**;
- **check a target**: can this runtime enforce each rule before dispatch, only observe it, or not at all?
- **assess coverage**: does a runtime's **receipt** claim every rule of exactly this bundle, release and
  deployment?
- **decide admission** at the inclusive boundary (`current + increment <= limit` admits, nothing else does);
- **import decision events** idempotently into a scoped evidence store: a redelivered event is a duplicate,
  a changed one is a conflict that keeps both versions;
- **aggregate hard checks** into `pass`, `fail` or `inconclusive`, where no advisory score can outrank a failure.

Every record is strict JSON with a closed schema and a stable reason code for every rejection. The core is Rust;
the Python package is a thin, typed layer over it, with no runtime dependencies.

```bash
pip install dhrithi
dhrithi digest contract.json      # canonical bytes and SHA-256 of a contract bundle
dhrithi admission --current 2 --increment 1 --limit 2   # exit 1: reject_before_dispatch
```

```python
import dhrithi

bundle = dhrithi.compile_contract(requirements, "guide-r7")
report = dhrithi.assess_coverage(bundle.bundle, receipt, "guide-canary-01")
report.status            # CoverageStatus.SUPPORTED
report.preventive        # Ratio(covered=1, total=1)

with dhrithi.EvidenceStore.open("evidence.db", "acme") as store:
    dhrithi.record_event(store, event, bundle=bundle.bundle).status   # ImportStatus.ACCEPTED
    dhrithi.record_event(store, event).status                         # ImportStatus.DUPLICATE
```

## What you get

| Piece | What it does |
| --- | --- |
| Strict reader | Rejects duplicate keys, floats, non-ASCII, unsafe integers, oversize and over-deep input, each with its own code |
| Wire profile v1 | Closed validators for `dhrithi.contract/1`, `dhrithi.receipt/1` and `dhrithi.decision/1`; unknown majors are refused first |
| Canonical digest | Sorted keys, no whitespace, ASCII: the same bytes in every binding |
| Compiler | Requirement set → contract bundle; `< n` becomes inclusive `n - 1`; ambiguity is an error, never a guess |
| Coverage | Preventive and observational ratios with their denominators; claimed, exercised and complete kept apart |
| Evidence store | In-memory or SQLite; one transaction per import; duplicates, conflicts and rejections all recorded |
| Verdict | Hard-gate precedence `fail` > `unknown` > `pass`; the release decision stays with you |
| CLI and adapter | `dhrithi …` for every operation, and `dhrithi conformance-adapter` for the specification's runner |

Dhrithi says what the records prove and what they don't. A receipt is a **claim**: coverage reports
`supported: claimed_by_receipt`, and `exercised`/`complete` stay `not_assessed` unless events show them.

## Documentation

- [Getting started](docs/guides/getting-started.md) · [Python API](docs/reference/python-api.md) ·
  [CLI](docs/reference/cli.md) · [Reason codes](docs/reference/reason-codes.md) ·
  [Wire profile](docs/reference/wire-profile.md)
- [Architecture](docs/concepts/architecture.md) · [Why a Rust core](docs/adr/0001-rust-core.md) ·
  [Open questions](docs/open-questions.md) · [Traceability](docs/traceability.md) ·
  [Benchmarks](benchmarks/RESULTS.md)

<!-- --- signals (Stage B) --- -->
## Signals (in development)

Unreleased work adds observed evidence beside the claimed kind: [observation windows](docs/reference/observation-windows.md),
[SLO evaluation](docs/reference/slo.md), [capability binding](docs/reference/capability-binding.md) and
[regression cases](docs/reference/regression-cases.md), with CLI commands `obs`, `slo`, `bind` and `regress`, a
[guide-agent example](docs/guides/guide-agent-example.md) and [benchmarks](benchmarks/signals-RESULTS.md).
<!-- --- end signals (Stage B) --- -->

## Status

0.1.0 is alpha. It covers the wire profile, compilation, receipts, import and verdict aggregation. Budget
reservation, an append-only evidence ledger and release gating are next: see [ROADMAP.md](ROADMAP.md).

MIT licensed. See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).
