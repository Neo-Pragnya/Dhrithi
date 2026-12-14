---
title: "Architecture"
description: "How Dhrithi is built: a Rust core that holds every rule, a thin Python layer, and the order every operation checks its input in."
---

# Architecture

Dhrithi is one Rust library that holds every rule, wrapped by a thin Python package. Python turns your values into
JSON text, the Rust core reads that text strictly, decides, and hands back a result, and Python turns the result
into typed objects or a typed exception. No rule is implemented twice, so the command line, the Python API and the
conformance adapter always give the same answers. This page shows the parts, follows one call through them, and
then describes the order of checks, the import path and the evidence store in detail.
[ADR 0001](../adr/0001-rust-core.md) records why the core is in Rust.

![The map of the package: records, contracts, coverage and decisions in the first row; evidence store, budget ledger, proving it later, and signals and cases in the second](../assets/figures/package-map.svg)

## The layers

```
python/dhrithi        typed API, CLI, conformance adapter        (no rules)
        │  JSON text in, JSON envelope out, GIL released
crates/dhrithi-python PyO3 abi3 extension  dhrithi._native        (no rules)
        │
crates/dhrithi-core   every rule, #![forbid(unsafe_code)]
```

### The core, module by module

| Module | Holds |
| --- | --- |
| `json.rs` | The wire profile: strict reader, canonical serializer, content digest |
| `wire.rs` | Closed validators for `dhrithi.contract/1`, `dhrithi.receipt/1` and `dhrithi.decision/1` |
| `compile.rs` | Requirement set → contract bundle; target compatibility |
| `coverage.rs` | A receipt against a bundle: schema major, shape, identity, then rules |
| `admission.rs` | The inclusive admission boundary |
| `verdict.rs` | Hard-gate verdict aggregation |
| `import.rs` | `record_event`: parse → validate → scope → join → store |
| `store/` | The `EvidenceStore` trait; `memory.rs`, `sqlite.rs`, and the ledger rows in `ledger.rs` |
| `budget.rs` | The root-run budget ledger: reservation before dispatch, replay, fencing, settlement |
| `provenance.rs` | The evidence manifest, the offline verifier and semantic diffs of bundles |
| `obs.rs`, `slo.rs`, `bind.rs`, `regress.rs`, `signals.rs` | Observation windows, SLO evaluation, capability binding, regression cases, and their shared helpers |
| `batch.rs`, `parallel.rs` | Bytes-in and batch entry points; the one thread-pool policy |
| `api.rs`, `signals_api.rs` | JSON-text entry points used by every binding |
| `error.rs` | `Code` (the stable reason codes), `Issue`, `Error` |

### The Python package

| Module | Holds |
| --- | --- |
| `api.py`, `batch.py`, `budget.py`, `provenance.py`, `obs.py`, `slo.py`, `bind.py`, `regress.py` | The public functions: convert arguments, call the core, build typed results |
| `types.py` | Frozen dataclasses and string enums that mirror the core's results |
| `errors.py` | `DhrithiError` and its four families |
| `_bridge.py` | Python values ↔ JSON text and result envelopes. No domain rule: even the profile checks happen in the Rust reader |
| `cli.py`, `cli_ledger.py`, `cli_signals.py` | The `dhrithi` command |
| `conformance.py` | The conformance adapter: one request on standard input, one answer on standard output |
| `_schema.py`, `schemas/` | The shipped JSON Schema files |

## One call, end to end

`dhrithi.assess_coverage(bundle, receipt, "guide-canary-01")`:

1. `api.py` turns each argument into JSON text. A mapping is serialized; bytes are decoded as UTF-8; a `str` is
   taken as JSON text. A key that is not a string is refused here, because `json.dumps` would silently turn it
   into one.
2. The native module receives the text and releases the GIL.
3. The core reads both documents with the strict reader, then runs the coverage order: schema major, shape,
   identity, rules.
4. The core returns an envelope: either a result or an error with its code and issues. (From 0.1.1, a single
   `assess_coverage` call receives its report as Python tuples instead of JSON text; the report is the same.)
5. `_bridge.py` turns a result into a `CoverageReport` and an error into the matching `DhrithiError` subclass.

The command line runs the same function and prints the result as JSON. Because every binding goes through the
same entry points in `api.rs`, there is nothing for the bindings to disagree on.

## Order of checks

Every operation reads strictly first, then checks the schema **major** before anything else: an unsupported
major gives a single `unsupported_major` issue and nothing more, so a v2 record is never reported as a v1 record
with errors. Coverage then checks **identity** (bundle digest, release, deployment) before any rule: a receipt for
another bundle is `identity_mismatch`, never partial coverage.

## Import

`record_event(store, raw, bundle)`:

1. strict parse (record limits: 1 MiB, depth 32);
2. validate as `dhrithi.decision/1`;
3. if the store is pinned to a deployment, reject other deployments (`out_of_scope`);
4. if a bundle is given, join: same digest, release, subject, and the rule exists with the same operation,
   scope, unit, point and limit (`bundle_join_failed`);
5. canonicalize and hash, then `store.import` in one transaction.

Any failure in 1–4 is written to the rejection log with its code and the SHA-256 of the raw delivery; the payload
is never kept. Step 5 classifies by key `(producer, event_id)` within the namespace
`(tenant, deployment_scope, schema_major)`: new key → `accepted`; same canonical bytes → `duplicate`; different
bytes → `conflict`, recorded with both digests and the conflicting payload, while the first event stays.

## The store

`EvidenceStore` (`store/mod.rs`) is a `Send + Sync` trait: `scope`, `import`, `reject`, `get`, `events`,
`conflicts`, `rejections`. `MemoryStore` and `SqliteStore` implement it, and the same test suite runs against both.

### SQLite file layout (format `dhrithi.store`, version 1 at creation, 4 after the first write)

| Table | Contents |
| --- | --- |
| `dhrithi_meta(key, value)` | `format = dhrithi.store`, `format_version = <n>` |
| `decision_events` | `sequence` (autoincrement), `tenant`, `deployment_scope`, `schema_major`, `producer`, `event_id`, `payload_sha256`, `payload` (canonical JSON); `UNIQUE(tenant, deployment_scope, schema_major, producer, event_id)` |
| `decision_conflicts` | `conflict_id`, `original_sequence` → `decision_events.sequence`, the key columns, `original_sha256`, `conflicting_sha256`, `conflicting_payload` |
| `import_rejections` | `rejection_id`, `tenant`, `deployment_scope`, `code`, `producer` and `event_id` when readable, `raw_sha256`, `message` |
| `dhrithi_scope_modes` (format 4) | `tenant` (primary key), `mode` (`pinned` or `unpinned`), recorded at the tenant's first write |

Connections use WAL, `synchronous=FULL`, `foreign_keys=ON` and a 60-second busy timeout. Each import runs in
`BEGIN IMMEDIATE`, so the write lock is held before the key is read; the unique index is the second line of
defence. Tests run 16 threads × 5 rounds and 8 separate processes against one file, plus reopen and a race on
first open.

### Store formats and extension points

- **Migrations.** `MIGRATIONS` in `sqlite.rs` is an ordered list. Index *i* upgrades format *i* to *i + 1*, and
  `FORMAT_VERSION` is its length. Format 1 is created at open. Format 2 (budget-ledger tables), format 3
  (`binding_runs`) and format 4 (`dhrithi_scope_modes`) are applied together by the first write of any
  kind, inside its immediate transaction. A file from a newer build is refused with `store_format_unsupported`.
- **Traits.** The budget ledger runs through `LedgerTx` (`store/ledger.rs`), and binding run results through
  `EvidenceStore::run_get` / `run_execute_once`. Both stores implement them, so import code does not change.
- **Codes.** New behaviour adds new reason codes; existing codes keep their meaning.
- **Bindings.** New operations are added to `api.rs` as JSON-in/JSON-out functions, then exposed by each binding.
