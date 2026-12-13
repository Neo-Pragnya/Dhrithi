# Changelog

All notable changes to Dhrithi are documented here.

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) — [SemVer](https://semver.org/).

---

## [Unreleased]

<!-- --- ledger (Stage B) --- -->

### Added

- **Bytes and batch entry points.** `digest_bytes`, `canonicalize_bytes`, `digest_many`, `validate_bytes`,
  `validate_many`, `assess_coverage_many` and `record_events` (many events in one store transaction, with the same
  accepted / duplicate / conflict rules inside one batch). Results equal the single-record functions.
- **Budget ledger (DHR-BUDGET AC01–AC04).** `reserve`, `observe`, `grant_epoch` and `budget_state` over both
  stores. Reservation is atomic. Identical retries replay. A reused key with a different request is an identity
  conflict. A timeout after dispatch is counted once. Stale epochs are fenced. Every admission and rejection is
  stored as a `dhrithi.decision/1` event. New records `dhrithi.reservation/1` and `dhrithi.settlement/1`. CLI
  `dhrithi budget reserve|observe|grant-epoch|state`.
- **Evidence manifest and offline verifier (DHR-PROVENANCE AC01–AC04, INT-RELEASE AC03–AC04).**
  `dhrithi.manifest/1`, `verify`, `build_manifest`, `semantic_diff` with `dhrithi.migration/1`. CLI
  `dhrithi verify` and `dhrithi diff`.
- **Durability option.** `EvidenceStore.open(..., durability="normal")`. The default stays `full`.
- Reason codes `unsupported_budget_unit`, `budget_limit_mismatch`, `duplicate_artifact`, `unsafe_path`.
- SQLite store format 2 (budget tables), applied on first ledger use.

### Changed

- Canonical digest, validation, coverage and import run faster with byte-identical results. See
  `benchmarks/ledger-RESULTS.md`: the SQLite batch target of 20x was missed (12.2x in the committed run; 10.4x to 12.2x across four runs on the same machine).
- On aarch64, SHA-256 uses the CPU's SHA instructions (`sha2` `asm` feature).

### Fixed

- Concurrent first open of a new SQLite file could fail with `database is locked`: the switch to WAL is now retried
  while another connection holds the file.
<!-- --- signals (Stage B) --- -->
### Added (signals)

- **Observation windows (DHR-OBS).** `project_window` keeps counter deltas with their denominators, judges the
  end reading against an inclusive freshness profile using an injected `as_of`, handles declared counter resets and
  withholds a rate for an undeclared one, and gives consumers distinct measured, stale, zero-traffic, incomplete
  and unknown states. `normalize_events` keeps capture and receive time apart and attributes events to the
  deployment active at capture time. `project_series` is the batch path. Exact integer ratios only.
- **SLO evaluation (DHR-SLO).** Burn rates computed exactly under a pinned, versioned SLI definition
  (`definition_mismatch` for another version); multi-window alert policies with `both`/`either`; offline fault
  experiments with a declared stop condition and disclosed truncated exposure per cohort; CI fixture quality as
  its own result type that does not claim a production SLO.
- **Capability binding (DHR-BIND).** `bind_capability` binds a pinned capability per grant and lists every
  reason (id, digest, protocol major, bundle digest, runtime operation, missing scope); `unsupported_protocol_major`
  is `unresolved`. `BindingRegistry` gives run-ID idempotent execution and read-only retrieval, in memory.
- **Regression cases (DHR-REGRESS, INT-QUALITY-AC04).** Allowlist sanitizer with digest-bound inputs; oracles for
  full recovery, degraded outcome and a positive control beside the loose recovery-attempt check; reviewed oracle
  revisions keyed by input digest and layer; versioned evaluation manifests; a causal-recovery check that refuses
  recoveries on unrelated branches or other runs.
- **CLI:** `dhrithi obs`, `dhrithi slo`, `dhrithi bind`, `dhrithi regress`.
- **Guide-agent reference example** (`examples/guide-agent/`, not in the wheel): a synthetic executed fixture with
  forecast (optional `samya`), claimed coverage and observed verdict as independent columns.
- **Benchmarks:** `make bench-signals`, results in `benchmarks/signals-RESULTS.md` (including where the API path
  is slower than a plain-Python reference).
- New versioned schema names for every Stage B record; the v1 wire schemas are unchanged.
<!-- --- end signals (Stage B) --- -->

---

## [0.1.0] — 2026-12-13

### Added

- **Rust core with a thin Python package.** `dhrithi-core` (pure Rust, `#![forbid(unsafe_code)]`) holds every
  rule; the `dhrithi` wheel is an abi3 build for CPython 3.11 and later with no runtime dependencies, and ships
  `py.typed` and a `_native.pyi` stub. See `docs/adr/0001-rust-core.md`.
- **Strict reader and the v1 wire profile.** Duplicate keys, floats, non-ASCII strings, unsafe integers,
  oversize and over-deep documents are rejected with stable codes; `dhrithi.contract/1`, `dhrithi.receipt/1` and
  `dhrithi.decision/1` are validated against closed schemas, the schema major first. Canonical bytes and the
  SHA-256 content digest reproduce the specification's fixture digest (`259b6677…e1ae7`).
- **Contract compilation (DHR-COMPILE).** `compile_contract` turns a requirement set into a sorted, self-validated
  bundle, refusing unresolved or ambiguous sources and boundaries and anything the v1 profile cannot express;
  `check_target` reports each rule as preventive, observation-only or unsupported with its mismatches.
- **Receipts and coverage (DHR-WIRE).** `assess_coverage` checks identity (bundle digest, release, deployment)
  before any rule, keeps preventive and observational ratios with their denominators, and reports claimed,
  exercised and complete evidence separately.
- **Idempotent decision import.** `record_event` validates, scopes and joins each event, then stores it in one
  transaction: accepted, duplicate (same bytes) or conflict (same key, different bytes, both kept). Rejections
  are logged with their code and the raw SHA-256 only. In-memory and SQLite stores share one trait; the SQLite
  store uses WAL, `synchronous=FULL` and an ordered migration list, and refuses a newer file format.
- **Admission boundary and hard-gate verdicts.** `evaluate_admission` admits exactly when
  `current + increment <= limit` (DHR-BUDGET-AC01, admission part); `aggregate_verdict` applies
  `fail` > `unknown` > `pass` and carries advisory scores without reading them (INT-QUALITY-AC01–03).
- **CLI and conformance.** `dhrithi` subcommands for every operation; `dhrithi conformance-adapter` and
  `conformance/adapter.py` pass the specification runner's coverage (8), decision (2), redelivery (3) and verdict (3)
  suites, from the project environment and from a venv holding only the wheel.
- **Gates.** `make verify` (Rust fmt, clippy, tests, cargo-deny; ruff, mypy strict, pytest with an 85% floor;
  conformance; traceability; the wheel on Python 3.11), Gherkin acceptance with the PROMOTE/CONDITIONAL/BLOCK
  gate, a distribution scan, and committed benchmarks against the reference functions. The benchmarks show the
  Python API is slower than the pure-Python reference at these sizes; no speed claim is made.
