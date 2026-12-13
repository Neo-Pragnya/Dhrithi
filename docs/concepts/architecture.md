# Architecture

```
python/dhrithi        typed API, CLI, conformance adapter        (no rules)
        │  JSON text in, JSON envelope out, GIL released
crates/dhrithi-python PyO3 abi3 extension  dhrithi._native        (no rules)
        │
crates/dhrithi-core   every rule, #![forbid(unsafe_code)]
  json.rs       strict reader, canonical form, digest
  wire.rs       closed v1 validators for contract, receipt, decision
  compile.rs    requirement set → bundle; target compatibility
  coverage.rs   receipt against bundle (identity, then rules)
  admission.rs  inclusive admission boundary
  verdict.rs    hard-gate aggregation
  import.rs     record_event: parse → validate → scope → join → store
  store/        EvidenceStore trait; memory.rs, sqlite.rs
  api.rs        JSON-in, JSON-out entry points used by every binding
  error.rs      Code (stable reason codes), Issue, Error
```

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
