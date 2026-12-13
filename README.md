# Dhrithi

[![PyPI](https://img.shields.io/pypi/v/dhrithi)](https://pypi.org/project/dhrithi/)
[![Python](https://img.shields.io/pypi/pyversions/dhrithi)](https://pypi.org/project/dhrithi/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](https://github.com/Neo-Pragnya/Dhrithi/blob/main/LICENSE)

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
- **aggregate hard checks** into `pass`, `fail` or `inconclusive`, where no advisory score can outrank a failure;
- **reserve budget** atomically against a root-run ceiling, with idempotent retries, worker fencing and
  settlement (`reserve`, `observe`);
- **verify evidence offline**: a manifest of bundles, receipts and decisions, joined by digest, with missing,
  invalid and contradictory evidence kept apart;
- **project observation windows and SLO burn rates** from counter readings as exact ratios with their
  denominators, using a clock you pass in;
- **bind a pinned capability** per grant, listing every rejection reason, with results kept by run ID;
- **turn an incident into a regression case**: an allowlist sanitizer, a reviewed oracle with revisions, and
  an evaluation manifest.

Every record is strict JSON with a closed schema, shipped as a JSON Schema file, and a stable reason code for
every rejection. The core is Rust; the Python package is a thin, typed layer over it, with no runtime
dependencies.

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
| Canonical digest | Sorted keys, no whitespace, ASCII: the same bytes in every binding; one pass from raw bytes |
| Compiler | Requirement set → contract bundle; `< n` becomes inclusive `n - 1`; ambiguity is an error, never a guess |
| Coverage | Preventive and observational ratios with their denominators; claimed, exercised and complete kept apart |
| Evidence store | In-memory or SQLite; one transaction per import or per batch; duplicates, conflicts and rejections all recorded |
| Budget ledger | Atomic reserve (two workers racing for the last slot: exactly one wins), replay, identity conflict, fencing by epoch, settlement |
| Evidence verifier | `dhrithi verify DIR`: resolves the exact bundle for an old deployment, detects a changed rule under a kept digest |
| Observation and SLO | Counter deltas, freshness, resets, burn rates, multi-window alerts and offline experiments, all exact |
| Capability binding | Pinned capability digest + grants + protocol major + bundle digest → bound, rejected (all reasons) or unresolved |
| Regression cases | Sanitized cases graded by reviewed oracles; distinct oracle revisions are kept |
| Verdict | Hard-gate precedence `fail` > `unknown` > `pass`; the release decision stays with you |
| JSON Schemas | Draft 2020-12 files for all 35 versioned records: `dhrithi schema NAME` |
| Batch paths | Bytes-in and many-records entry points that cross into Rust once; threads set by `DHRITHI_THREADS` |
| CLI and adapter | `dhrithi …` for every operation, and `dhrithi conformance-adapter` for the specification's runner |

## What Dhrithi does not do

- **It does not intercept or enforce anything inside a runtime.** It has no hook in any agent runtime, no
  network transport and no telemetry client. A runtime keeps its own enforcement points. Dhrithi defines what
  they must honor and checks the records they produce.
- **A matching receipt is a capability claim, not proof of interception.** Coverage reports
  `supported: claimed_by_receipt`. `exercised` is reported only when decision events show a case, and
  `complete` (every dispatch intercepted) is never assessed.
- **It does not make the release decision.** Verdicts and evidence reports are inputs to whoever decides.
- **It does not forecast capacity.** The guide-agent example takes its forecast column from a separate,
  optional numerical package.

Every example and acceptance scenario in this repository is a synthetic executed fixture. None is a
measurement of a production system.

## Documentation

The documentation site is at <https://neo-pragnya.github.io/Dhrithi/>; it renders the same files as `docs/`.

- [Getting started](https://github.com/Neo-Pragnya/Dhrithi/blob/main/docs/guides/getting-started.md) · [Python API](https://github.com/Neo-Pragnya/Dhrithi/blob/main/docs/reference/python-api.md) ·
  [CLI](https://github.com/Neo-Pragnya/Dhrithi/blob/main/docs/reference/cli.md) · [Reason codes](https://github.com/Neo-Pragnya/Dhrithi/blob/main/docs/reference/reason-codes.md) ·
  [Wire profile](https://github.com/Neo-Pragnya/Dhrithi/blob/main/docs/reference/wire-profile.md) · [JSON Schemas](https://github.com/Neo-Pragnya/Dhrithi/blob/main/docs/reference/schemas.md)
- [Batch API](https://github.com/Neo-Pragnya/Dhrithi/blob/main/docs/reference/batch-api.md) · [Budget ledger](https://github.com/Neo-Pragnya/Dhrithi/blob/main/docs/reference/budget-ledger.md) ·
  [Evidence verifier](https://github.com/Neo-Pragnya/Dhrithi/blob/main/docs/reference/provenance.md) · [Observation windows](https://github.com/Neo-Pragnya/Dhrithi/blob/main/docs/reference/observation-windows.md) ·
  [SLO evaluation](https://github.com/Neo-Pragnya/Dhrithi/blob/main/docs/reference/slo.md) · [Capability binding](https://github.com/Neo-Pragnya/Dhrithi/blob/main/docs/reference/capability-binding.md) ·
  [Regression cases](https://github.com/Neo-Pragnya/Dhrithi/blob/main/docs/reference/regression-cases.md) · [Guide-agent example](https://github.com/Neo-Pragnya/Dhrithi/blob/main/docs/guides/guide-agent-example.md)
- [Architecture](https://github.com/Neo-Pragnya/Dhrithi/blob/main/docs/concepts/architecture.md) · [Why a Rust core](https://github.com/Neo-Pragnya/Dhrithi/blob/main/docs/adr/0001-rust-core.md) ·
  [Open questions](https://github.com/Neo-Pragnya/Dhrithi/blob/main/docs/open-questions.md) · [Traceability](https://github.com/Neo-Pragnya/Dhrithi/blob/main/docs/traceability.md) ·
  [Benchmarks](https://github.com/Neo-Pragnya/Dhrithi/blob/main/benchmarks/README.md)

## Status

0.1.0 is alpha. Every acceptance ID of the eight Dhrithi packets of the specification has a passing named test
(see [Traceability](https://github.com/Neo-Pragnya/Dhrithi/blob/main/docs/traceability.md), which also says what each test does not prove). What remains is in
[ROADMAP.md](https://github.com/Neo-Pragnya/Dhrithi/blob/main/ROADMAP.md): real runtime adapters, importers into other tools' trace models, more rule types
under a new schema version, and manifest signatures.

MIT licensed. See [CONTRIBUTING.md](https://github.com/Neo-Pragnya/Dhrithi/blob/main/CONTRIBUTING.md) and [SECURITY.md](https://github.com/Neo-Pragnya/Dhrithi/blob/main/SECURITY.md).
