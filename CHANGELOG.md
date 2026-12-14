# Changelog

All notable changes to Dhrithi are documented here.

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) — [SemVer](https://semver.org/).

---

## [Unreleased]

## [0.1.2] — 2026-12-14

Open questions 20 to 23 are decided (see `docs/open-questions.md`, "Decided in 0.1.2"). Three of the decisions
change output; each is listed with its before and after.

### Changed

- **`verify` checks the release and subject of receipts and decisions** (open question 20). A receipt's or a
  decision's `release_id` and `subject` are compared with those of the bundle its `bundle_sha256` resolves to.
  Each field that differs is a finding with the code `identity_mismatch` (the code `assess_coverage` uses for the
  same check) and the status `integrity_conflict`, so the report is not `verified` and `dhrithi verify` exits 1.
  The finding's `expected` is `{"kind": "contract_bundle", "name", "sha256", "field", "value"}` with the bundle's
  value and `actual` is `{"field", "value"}` with the record's. A decision's join status becomes
  `integrity_conflict`; its replay is still reported. Smallest input, the wire bundle (release `guide-r7`) and
  the wire receipt with only `release_id` changed to `guide-r8`, in one manifest:
  - before: `status: "verified"`, `findings: []`, exit 0;
  - after: `status: "integrity_conflict"`, one finding `identity_mismatch` on the receipt with
    `expected.field = "release_id"`, `expected.value = "guide-r7"`, `actual.value = "guide-r8"`, exit 1.

  Every DHR-PROVENANCE acceptance case, `examples/evidence/audit/` and the acceptance evidence folder still
  verify. A caller that maps finding codes to its own statuses meets one new code.
- **A validation report's `schema` echoes the record refused for it** (open question 22). When `validate`
  refuses a record with `unsupported_major` at `$.schema`, the report's `schema` is the record's own value. The
  supported version stays in the issue's message, which is unchanged. `validate_bytes`, `validate_many`,
  `RecordCheck.schema` and `RecordCheck.report()` agree; `RecordCheck.schema` is now a plain attribute. For
  `dhrithi.validate({"schema": "dhrithi.contract/2", ...})` (the same for receipts and decisions, and for a
  record that names another kind's schema under an explicit `kind`):
  - before: `kind='contract'`, `schema='dhrithi.contract/1'`;
  - after: `kind='contract'`, `schema='dhrithi.contract/2'`.

  A valid record, a record with other issues, a missing or non-string `schema` and an unknown kind report what
  they did before. The native `check_bytes` and `check_many` return a fifth item, the report's schema.

### Fixed

- **The CLI `io_error` body carries `issues: []`** like every other error body (open question 23). For
  `dhrithi validate no-such-file.json` (exit 2, unchanged):
  - before: `{"error": {"code": "io_error", "message": "..."}}`;
  - after: `{"error": {"code": "io_error", "message": "...", "issues": []}}`.

### Documentation

- Open question 21 is decided with no code change: a record is at most 1 MiB, and the general-purpose readers and
  digest functions accept up to 16 MiB because they must read one batch. The wire profile and the Python API
  reference say why.
- The audit hand-over application page, the provenance reference and concept pages, the CLI and Python API
  references, the reason-code reference, lesson 3 and the troubleshooting page show the new results, regenerated
  from real runs. The provenance reference lists `identity_mismatch` in its closed set of finding codes. The page
  on use inside Ananke Plexus says what changes there with 0.1.2 (checked against `ananke-plexus` 0.3.47).

## [0.1.1] — 2026-12-14

### Added

- `provenance::file_digest` and `FILE_CHUNK_BYTES` (64 KiB) in the core: the SHA-256 of a reader, read one
  chunk at a time.
- The wheels workflow installs every wheel on its own platform before upload and runs the floor-version smoke
  test and the vendored conformance vectors there. The macOS x86_64 wheel runs on x86_64 interpreters through
  Rosetta 2, and the Linux aarch64 wheel runs on an arm64 runner. A wheel that does not import fails the
  workflow, so nothing is published.
- `provenance::digests_under` in the core: the identity digests of files under a directory, read by the same
  routine `verify` uses. `build_manifest` digests through it.

### Changed

- One `assess_coverage` call hands its report from the core to Python as tuples instead of JSON text that
  Python parsed again. The cached bundle's contract is no longer copied on each call. Reports and errors are
  unchanged. `make bench` measures 12.58 → 7.24 µs on the 1-rule fixture (0.40x → 0.68x of the reference)
  and 3,978.6 → 2,661.8 µs on the 1000-rule bundle (0.49x → 0.74x). A single call is still slower than the
  reference.
- `dhrithi conformance-adapter` treats a malformed request as an input error. The exit status is 2 and the body
  is the CLI's error shape, `{"error": {"code", "message", "issues"}}`. Before, it exited 1 and wrote
  `{"error": {"code", "message"}}`. This covers standard input that is not UTF-8 or not JSON at all
  (`invalid_json`), a request that is not an object (`invalid_request`, formerly `unknown_operation`), and a
  request with no `input` (`invalid_request`). An `operation` that is not a string is now `unknown_operation`
  with exit 2; before, it was `invalid_request` with exit 1. An unknown operation still exits 2, and its body
  now also carries `issues: []`. Invalid input inside a well-formed request still exits 1 with the old body,
  and so does JSON whose values break the profile (a float, a duplicate key).
- The wheels workflow passes the same `--remap-path-prefix` flags as the local `wheel` target, and it fails if
  the native module names the runner's cargo home or checkout.
- `build_manifest` reads files by the rule `verify` uses. Each path is resolved through symbolic links and must
  name a regular file inside `root`. Before, a link inside `root` that led outside it was followed, and the
  outside file's digest went into the manifest; now it raises `ValidationError` `invalid_request` ("the path
  resolves outside the evidence directory") and the outside file is never opened. A named pipe, which made
  `build_manifest` block forever, and a device now raise `invalid_request` ("not a regular file"); a directory
  raised `invalid_request` before and still does. A link that stays inside `root` is digested as its target,
  as before. A `file` is hashed 64 KiB at a time instead of read whole, and a JSON artifact over the 1 MiB
  record bound is refused from its size; digests and error codes are unchanged. The message for an absent file
  is now `cannot read "path": no such file`.

### Fixed

- `verify` no longer reads a `file` artifact whole into memory: it hashes it 64 KiB at a time. A JSON artifact
  larger than the 1 MiB record bound is refused from its size, with the same `input_too_large` finding, without
  being read. Reports are byte-identical.
- `conformance-adapter` no longer exits with a traceback (a bare `UnicodeDecodeError`) when standard input is
  not UTF-8 and the interpreter decodes standard input strictly. It reads bytes and reports `invalid_json`.
- README links into the repository are absolute, so they resolve on the PyPI project page (PR #9, merged after
  the 0.1.0 tag).
- `build_manifest` no longer digests a file outside `root` through a symbolic link, and no longer blocks on a
  named pipe (see Changed). Its docstring said nothing outside `root` was opened; that is now true.
- The `record_event` docstring said the store keeps the reason code and raw digest of every invalid event. An
  event that never becomes JSON text (`bytes` that are not UTF-8, a `str` with a lone surrogate, a mapping that
  cannot be serialized) raises without a log entry, and the docstring now says so. Behaviour is unchanged
  (open question 9).
- The evidence reference states that `verify` joins a receipt to a bundle by digest only and does not compare
  its `release_id` or `subject` with that bundle's, as `assess_coverage` does. Behaviour is unchanged; a test
  pins it, and open question 20 records it.

### Documentation

- **Learning track** (`docs/learn/`). An ordered path for a reader who has not met Dhrithi or its terms: what it
  is for, install and first run, the wire format, canonical bytes, validation and reason codes, coverage,
  decisions and verdicts, keeping evidence, spending within a budget, proving it later, the command line, use
  from a service, and where to go next. Each lesson ends with what it taught and the next step. A glossary, an
  FAQ and a troubleshooting page built from the real reason codes and messages come with it.
- **Evidence track** (`docs/evidence/`). A second path through the store and evidence side: redelivery and the
  evidence store, two workers sharing one budget, capability binding, observation windows, SLO burn rates,
  regression cases, an evidence folder for an auditor, and batch calls.
- **Concept and application pages.** Concept pages explain each part of the design with a worked example, a
  field-by-field reading of the result, the statuses and what to do about each, and common mistakes. "Where this
  applies" pages carry one concrete situation through a checked script. The reference pages keep their exact
  contracts and gained plain-words summaries and field tables.
- **Figures and walkthroughs from real runs.** Animated SVG figures and terminal walkthroughs are generated by
  `scripts/docs_figures/` from calls to the package; every number, status and output line in them is what the
  package returned. `make docs-figures-check` and `tests/test_docs_figures.py` regenerate them and re-run every
  walkthrough command, so CI fails if the package stops producing what a picture shows.
- **Checked examples.** Each example in `examples/` has its expected output committed next to it, and code
  blocks in the docs quote those files or show console output that is re-run. `make examples-check` and the same
  test fail on any difference. Examples show the 0.1.1 behaviour: `build_manifest` refusing a link out of its
  root and a named pipe, `verify` on a large `file` artifact, and `conformance-adapter` exiting 2 on a malformed
  request.
- **Site explainers.** The documentation site steps through recorded runs (validation gates, coverage,
  redelivery, the budget ledger, a tampered evidence folder) and has a filterable table of every reason code. The
  browser shows recorded results and computes no answer itself. The landing page has a one-minute overview built
  from the figures.
- **Open questions 21 to 23** record the 16 MiB bound of the general-purpose JSON functions next to the 1 MiB
  record bound, the `schema` field of a report for a newer major version, and the CLI `io_error` body without
  `issues`.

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
  `current + increment <= limit`; `aggregate_verdict` applies
  `fail` > `unknown` > `pass` and carries advisory scores without reading them (INT-QUALITY-AC01–03).
- **CLI and conformance.** `dhrithi` subcommands for every operation; `dhrithi conformance-adapter` and
  `conformance/adapter.py` pass the specification runner's coverage (8), decision (2), redelivery (3) and verdict (3)
  suites, from the project environment and from a venv holding only the wheel.
- **Bytes and batch entry points.** `digest_bytes`, `canonicalize_bytes`, `digest_many`, `validate_bytes`,
  `validate_many`, `assess_coverage_many` and `record_events` (many events in one store transaction, with the
  same accepted / duplicate / conflict rules inside one batch). Results equal the single-record functions. A
  one-pass canonicalizer reads raw bytes, checks the profile and writes canonical bytes without building a tree.
  Batches of 64 or more run on a Dhrithi-owned thread pool sized by `DHRITHI_THREADS`.
- **Budget ledger (DHR-BUDGET).** `reserve`, `observe`, `grant_epoch` and `budget_state` over both stores.
  Reservation is atomic (two workers racing for the last slot: exactly one wins). Identical retries replay. A
  reused key with a different request is an identity conflict. A timeout after dispatch is counted once. Stale
  epochs are fenced. Every admission and rejection is stored as a `dhrithi.decision/1` event. Records
  `dhrithi.reservation/1` and `dhrithi.settlement/1`. CLI `dhrithi budget reserve|observe|grant-epoch|state`.
- **Evidence manifest and offline verifier (DHR-PROVENANCE, INT-RELEASE-AC03/AC04).** `dhrithi.manifest/1`,
  `verify`, `build_manifest`, `artifact_digest`, and `semantic_diff` with `dhrithi.migration/1`. CLI
  `dhrithi verify` and `dhrithi diff`.
- **Observation windows (DHR-OBS).** `project_window`, `normalize_events` and `project_series`: counter deltas
  with their denominators as exact ratios, inclusive freshness against an injected clock, declared and
  undeclared counter resets, and capture time kept apart from receive time. Five states: measured, stale,
  zero traffic, incomplete, unknown.
- **SLO evaluation (DHR-SLO).** Exact burn rates under a pinned, versioned SLI definition; multi-window alerts
  (a burn rate equal to the threshold fires); offline experiments with a stop condition and the exposed cohort;
  CI fixture quality as its own result type.
- **Capability binding (DHR-BIND).** `bind_capability` binds a pinned capability per grant and lists every
  rejection reason; an unsupported protocol major is `unresolved`. `BindingRegistry` gives run-ID idempotent
  execution and read-only retrieval, in memory by default or in an evidence store (persistent for SQLite).
- **Regression cases (DHR-REGRESS, INT-QUALITY-AC04).** Allowlist sanitizer with digest-bound inputs; oracles
  for full recovery, degraded outcome and a positive control; reviewed oracle revisions; evaluation manifests;
  a causal-recovery check that refuses recoveries on unrelated branches or other runs.
- **JSON Schema files.** Draft 2020-12 schemas, all objects closed, for all 35 versioned records, shipped in the
  wheel. The three v1 files are byte-identical to the specification's. `dhrithi.schema()`, `schema_names()`,
  `schema_text()` and `dhrithi schema [NAME]`.
- **SQLite store formats.** Format 1 (decision events) is created at open. Format 2 (budget ledger), format 3
  (binding results) and format 4 (scope modes) are applied together by the first write of any kind. `EvidenceStore.open(...,
  durability="normal")` is an explicit faster option; `full` is the default.
- **Guide-agent example** (`examples/guide-agent/`, not in the wheel). A synthetic executed fixture with three
  independent columns: forecast (from an optional numerical package), claimed coverage and observed domain
  verdict. It shows the INT-GUIDE and INT-PROMISE separations.
- **CLI and conformance.** Subcommands `obs`, `slo`, `bind`, `regress`, `budget`, `verify`, `diff` and `schema`
  were added.
- **Gates.** `make verify` (Rust fmt, clippy, tests, cargo-deny; ruff, mypy strict, pytest with an 85% floor;
  conformance; traceability; the wheel on Python 3.11), Gherkin acceptance with the PROMOTE/CONDITIONAL/BLOCK
  gate, a distribution scan, and committed benchmarks. The specification's runner and the byte comparison with
  the specification run only when `SPEC_VAULT` is set.
- **Committed benchmarks** (`benchmarks/README.md`). These are measured on one machine against pure-Python
  reference functions that start from the same input bytes. The batch paths are faster than the reference:
  bytes to validated digest 7.0x, decision validation 35.5x, coverage 2.5x, in-memory import 4.0x, window
  projection about 11x, SLO series about 3.7x. SQLite import with FULL durability takes 7.86 µs per event in
  a batch. One `assess_coverage` call through the Python API is still slower than the reference: 11.74 µs
  against 10.76 µs (0.92x).


### Fixed

- A pinned and an unpinned handle of one tenant could share a store file with separate namespaces, so the
  same event was accepted once through each and two differently opened workers could admit 4 against a
  ceiling of 3. A tenant is now used either pinned or unpinned in one store, recorded at its first write;
  the other mode is refused with the new code `store_scope_mode_mismatch` (family `store`) for reads and
  writes, in both stores. Older data holding both modes for a tenant stays readable but refuses writes
  (open question 2, now decided).

- A concurrent first open of a new SQLite file could fail with `database is locked`. The switch to WAL is now
  retried while another connection holds the file.
- An observation-window delta beyond the safe-integer range is now `null`. Before, it was written as an
  integer outside the profile.
- Regression cases and oracle books are now read as strictly as their shipped schemas: a case's `lineage`
  and `dropped_fields` are checked, and every entry of an oracle book is checked, with its revision numbering,
  `oracle_id` and `oracle_sha256`. Before, the core read these loosely and a hand-edited book could get a
  repeated revision number.
