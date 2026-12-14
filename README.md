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

![Install and first run: dhrithi --version, compile, digest, validate and coverage, each with its real output](https://raw.githubusercontent.com/Neo-Pragnya/Dhrithi/main/docs/assets/flows/first-run.svg)

*A real session, replayed: check the install, compile a requirement, digest it, validate it, and check a runtime's receipt.*

## How it works, in one minute

![Three records tied together by one digest: a requirement compiled into a contract bundle, a receipt and a decision event naming that digest](https://raw.githubusercontent.com/Neo-Pragnya/Dhrithi/main/docs/assets/figures/three-records.svg)

1. People write a rule: *at most 3 retrieval attempts per run, stopped before dispatch*. `compile` turns it into a
   **contract bundle**, named by the SHA-256 of its canonical bytes.
2. The runtime that runs the agent writes a **receipt** that names the bundle by that digest and claims how it
   handles each rule. **Coverage** checks the claim, rule by rule, for the deployment you expect.
3. For each attempt, the runtime writes a **decision event** with its numbers. Dhrithi checks that the action
   follows from them (`3 + 1 <= 3` can never be "admitted"), keeps the events, and counts how often each rule was
   exercised.

![Coverage: three rules required, one claimed as required, one only observed, one not claimed; status insufficient_coverage](https://raw.githubusercontent.com/Neo-Pragnya/Dhrithi/main/docs/assets/figures/coverage.svg)

## Quick start

```bash
pip install dhrithi
```

[`examples/quick_start.py`](https://github.com/Neo-Pragnya/Dhrithi/blob/main/examples/quick_start.py) uses the synthetic fixture in
[`examples/data/`](https://github.com/Neo-Pragnya/Dhrithi/blob/main/examples/data/requirements.json):

<!-- example: quick_start.py -->
```python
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
```

It prints:

<!-- expected: quick_start.py -->
```text
bundle: 259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7
coverage: supported
rules enforced as required: 1 of 1
admission: reject_before_dispatch
import: accepted
again: duplicate
verdict: inconclusive | missing: ['task-result']
```

Both blocks are checked against a real run on every docs build.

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

The documentation site is at <https://neo-pragnya.github.io/Dhrithi/>; it renders the same files as [`docs/`](https://github.com/Neo-Pragnya/Dhrithi/blob/main/docs/index.md).

| If you want to | Read |
| --- | --- |
| Learn it from the start, one short lesson at a time | [Learn: 1. What Dhrithi is](https://neo-pragnya.github.io/Dhrithi/docs/learn/01-what-dhrithi-is/) (13 lessons, each with checked examples) |
| Try it in five minutes | [Getting started](https://neo-pragnya.github.io/Dhrithi/docs/guides/getting-started/) |
| Understand the design | [Wire and canonical bytes](https://neo-pragnya.github.io/Dhrithi/docs/concepts/wire-and-canonical-bytes/) · [Validation and reason codes](https://neo-pragnya.github.io/Dhrithi/docs/concepts/validation-and-reason-codes/) · [Coverage](https://neo-pragnya.github.io/Dhrithi/docs/concepts/coverage/) · [Decisions and verdicts](https://neo-pragnya.github.io/Dhrithi/docs/concepts/decisions-and-verdicts/) · [Architecture](https://neo-pragnya.github.io/Dhrithi/docs/concepts/architecture/) |
| See where it applies | [An agent proves its task](https://neo-pragnya.github.io/Dhrithi/docs/applications/agent-proves-its-task/) · [An auditor recomputes decisions](https://neo-pragnya.github.io/Dhrithi/docs/applications/auditor-recomputes-decisions/) · [A pipeline receives the same event twice](https://neo-pragnya.github.io/Dhrithi/docs/applications/pipeline-same-event-twice/) |
| Look something up | [Python API](https://neo-pragnya.github.io/Dhrithi/docs/reference/python-api/) · [CLI](https://neo-pragnya.github.io/Dhrithi/docs/reference/cli/) · [Reason codes](https://neo-pragnya.github.io/Dhrithi/docs/reference/reason-codes/) · [Wire profile](https://neo-pragnya.github.io/Dhrithi/docs/reference/wire-profile/) · [JSON Schemas](https://neo-pragnya.github.io/Dhrithi/docs/reference/schemas/) · [Batch API](https://neo-pragnya.github.io/Dhrithi/docs/reference/batch-api/) |
| Use the evidence side | [Budget ledger](https://neo-pragnya.github.io/Dhrithi/docs/reference/budget-ledger/) · [Evidence verifier](https://neo-pragnya.github.io/Dhrithi/docs/reference/provenance/) · [Observation windows](https://neo-pragnya.github.io/Dhrithi/docs/reference/observation-windows/) · [SLO evaluation](https://neo-pragnya.github.io/Dhrithi/docs/reference/slo/) · [Capability binding](https://neo-pragnya.github.io/Dhrithi/docs/reference/capability-binding/) · [Regression cases](https://neo-pragnya.github.io/Dhrithi/docs/reference/regression-cases/) |
| Fix a problem | [Troubleshooting](https://neo-pragnya.github.io/Dhrithi/docs/learn/troubleshooting/) · [FAQ](https://neo-pragnya.github.io/Dhrithi/docs/learn/faq/) · [Glossary](https://neo-pragnya.github.io/Dhrithi/docs/learn/glossary/) |
| Check what is proven | [Traceability](https://github.com/Neo-Pragnya/Dhrithi/blob/main/docs/traceability.md) · [Open questions](https://github.com/Neo-Pragnya/Dhrithi/blob/main/docs/open-questions.md) · [Benchmarks](https://github.com/Neo-Pragnya/Dhrithi/blob/main/benchmarks/README.md), including the cases where a single call is slower than plain Python |

## Status

Dhrithi is alpha. Every acceptance ID of the eight Dhrithi packets of the specification has a passing named test
(see [Traceability](https://github.com/Neo-Pragnya/Dhrithi/blob/main/docs/traceability.md), which also says what each test does not prove). What remains is in
[ROADMAP.md](https://github.com/Neo-Pragnya/Dhrithi/blob/main/ROADMAP.md): real runtime adapters, importers into other tools' trace models, more rule types
under a new schema version, and manifest signatures.

MIT licensed. See [CONTRIBUTING.md](https://github.com/Neo-Pragnya/Dhrithi/blob/main/CONTRIBUTING.md) and [SECURITY.md](https://github.com/Neo-Pragnya/Dhrithi/blob/main/SECURITY.md).
