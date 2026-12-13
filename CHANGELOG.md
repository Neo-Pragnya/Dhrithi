# Changelog

All notable changes to Dhrithi are documented here.

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) — [SemVer](https://semver.org/).

---

## [Unreleased]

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
