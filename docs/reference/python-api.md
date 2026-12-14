# Python API

Everything is importable from `dhrithi`. Functions take a *document* (a `Mapping`, JSON text as `str`, UTF-8 JSON
as `bytes`, or an object with `to_json()`), return frozen dataclasses, and raise a subclass of `DhrithiError` on
invalid input. Enumerations are `StrEnum`s whose values are the wire strings. A `tuple` inside a document is written as
a JSON array, with the same bytes as the equivalent list.

## Records and digests

```python
loads_strict(text: str | bytes) -> Any
canonical_bytes(obj: Any) -> bytes          # obj is a Python value; pass JSON text as bytes
content_digest(obj: Any) -> str             # SHA-256 hex of canonical_bytes(obj)
validate(record: Document, kind: str | None = None) -> ValidationReport
```

Size bounds: `validate` (and every function that accepts a record) refuses a document over 1 MiB, the bound of
one record; `loads_strict`, `canonical_bytes` and `content_digest` (and `canonicalize_bytes`, `digest_bytes`)
accept up to 16 MiB, because they read and digest any profile JSON, including a whole batch of records. Both
bounds are the design; the [wire profile](wire-profile.md) says why.

`validate` never raises for an invalid record; it returns
`ValidationReport(valid, kind, schema, issues, codes)`. `kind` is `"contract"`, `"receipt"` or `"decision"`, or
inferred from `schema`. `schema` is the version this reader checks the record against (`dhrithi.contract/1` for a
contract), except when the record is refused because of its own `schema` value (an `unsupported_major` issue at
`$.schema`, for example `dhrithi.contract/2`): then `schema` echoes the record's value, so a caller sees what
arrived without parsing a message, and the supported version stays in the issue's message (`schema
"dhrithi.contract/2"; this reader supports "dhrithi.contract/1" only`). A record with no `schema` field reports the
supported version; an unknown record kind reports `kind` and `schema` as `None`. `validate_bytes`,
`validate_many` and `RecordCheck.report()` give the same `schema`. Before 0.1.2 `schema` was always the supported
version ([open question 22](../open-questions.md#22-the-schema-field-of-a-report-echoes-the-record), decided).

## Compiling and targets

```python
compile_contract(requirements: RequirementSet | Mapping | str | bytes,
                 release: ReleaseRef | str) -> ContractBundle   # .bundle, .bundle_sha256
check_target(bundle: Document, target: Mapping) -> CompatibilityReport
```

Inputs can be built with `RequirementSet(subject, sources=[Source(id, revision)], obligations=[Obligation(
rule_id, source, operation, bound=Bound(comparison, limit), scope="root_run", unit="reserved_attempts",
enforcement_point="before_dispatch", mode="enforce")])`. `CompatibilityReport` has `compatible`, `preventive`
and `observational` (`Ratio(covered, total)`) and `rules: tuple[TargetRule]` with `outcome: TargetOutcome` and
`mismatches: tuple[TargetMismatch(field, required, offered)]`.

## Coverage

```python
assess_coverage(bundle: Document, receipt: Document, deployment: DeploymentRef | str,
                events: Sequence[Document] | None = None) -> CoverageReport
```

`CoverageReport`: `status: CoverageStatus`, `bundle_sha256`, `deployment_id`, `preventive` and `observational`
(`Ratio | None`; `None` only for an unsupported schema major), `rules: tuple[RuleCoverage(rule_id, source_id, assessment,
mismatches, exercised)]`, `reasons: tuple[Reason(code, field, expected, found)]`, `evidence` (`supported`,
`exercised`, `complete`) and `unmatched_events`. `exercised` and `unmatched_events` are `None` unless `events`
were given.

## Admission and verdicts

```python
evaluate_admission(current: int, increment: int, limit_inclusive: int) -> AdmissionDecision
aggregate_verdict(mandatory: Sequence[CheckResult | Mapping | str],
                  advisory: Sequence[Advisory | Mapping] = ()) -> Verdict
```

`AdmissionDecision(action, admitted, current, increment, limit_inclusive, used_after)` admits exactly when
`current + increment <= limit_inclusive`; `current >= 0`, `increment >= 1`, `limit_inclusive >= 0`.
`Verdict(status, failed, missing, passed, total, advisory)`; a bare status string is named `mandatory[i]`.
`Advisory(name, value)` takes a decimal string and is never read.

## Evidence store

```python
EvidenceStore.memory(tenant: str, deployment_id: str | None = None) -> EvidenceStore
EvidenceStore.open(path: str | os.PathLike, tenant: str, deployment_id: str | None = None) -> EvidenceStore
store.get(producer, event_id) -> StoredEvent | None
store.events() -> tuple[StoredEvent, ...]
store.conflicts() -> tuple[ConflictRecord, ...]
store.rejections() -> tuple[Rejection, ...]
store.close();  with EvidenceStore.open(...) as store: ...

record_event(store: EvidenceStore, event: Document, *, bundle: Document | None = None) -> ImportOutcome
```

`ImportOutcome(status: ImportStatus, receipt: ImportReceipt, delivered_sha256, conflict: ConflictRecord | None)`.
`ImportReceipt(sequence, tenant, deployment_scope, schema_major, producer, event_id, payload_sha256)` describes the
stored event (the first one, for a duplicate or conflict). An invalid, out-of-scope or non-joining event raises
and is logged in `rejections()`.

Scope mode: a tenant is used either pinned (`deployment_id` given) or unpinned in one store, fixed at the
tenant's first write. A handle of the other mode raises `StoreError` with code `store_scope_mode_mismatch`,
naming the recorded mode, at `open` or on its first read or write. Several pinned deployments of one tenant in
one file are fine and stay separate. See [open question 2](../open-questions.md).

Store format: a new SQLite file is created at format 1 (decision events). The budget-ledger tables
(format 2), the binding-run table (format 3) and the scope-mode table (format 4) are added together by
the first write of any kind — an import, a budget-ledger call or the first `BindingRegistry(store).bind` —
inside that call's immediate transaction, never at open. A build refuses a file written by a newer
format (`store_format_unsupported`).

One SQLite caveat: the wheel carries its own SQLite. Do not open a store file with Python's
`sqlite3` module (or any other SQLite library) **in the same process** while a Dhrithi handle on that
file is open: two SQLite copies in one process do not see each other's POSIX locks, and closing the
other connection can checkpoint and remove the write-ahead log the Dhrithi handle is still using.
Inspect a store from another process, or after closing every handle.

## Enumerations

| Enum | Values |
| --- | --- |
| `CoverageStatus` | `supported`, `insufficient_coverage`, `identity_mismatch`, `unsupported_major` |
| `RuleAssessment` | `supported`, `observe_only`, `unsupported`, `not_claimed`, `not_evaluated` |
| `TargetOutcome` | `preventive`, `observation_only`, `unsupported` |
| `AdmissionAction` | `admit_before_dispatch`, `reject_before_dispatch` |
| `ImportStatus` | `accepted`, `duplicate`, `conflict` |
| `CheckStatus` | `pass`, `fail`, `unknown` |
| `VerdictStatus` | `pass`, `fail`, `inconclusive` |

## Errors

`DhrithiError(code, message, issues)`, with `issues: tuple[Issue(code, path, message)]`, and subclasses by family:
`ValidationError`, `CompileError` (a `ValidationError`), `UnsupportedVersionError`, `StoreError`. See
[reason codes](reason-codes.md).

## Bytes, batch, budget ledger and evidence

- Bytes and batch: `digest_bytes`, `canonicalize_bytes`, `digest_many`, `validate_bytes`, `validate_many`,
  `record_events`, `assess_coverage_many`; `EvidenceStore.open(..., durability="full" | "normal")`. See
  [Bytes and batch API](batch-api.md).
- Budget ledger: `reserve`, `observe`, `settlement`, `grant_epoch`, `budget_state`, `ReservationRequest`,
  `ReservationOutcome`, `ReservationStatus`, `ObservationOutcome`, `ObservationStatus`, `BudgetUnit`,
  `BudgetState`. See [Budget ledger](budget-ledger.md).
- Evidence: `verify`, `build_manifest`, `ArtifactSpec`, `artifact_digest`, `semantic_diff`, `VerificationReport`,
  `VerificationStatus`, `SemanticDiff`, `DiffStatus`. See [Evidence manifest and offline verifier](provenance.md).

## Observation windows, SLO, binding and regression cases

All are exported from `dhrithi`. Each function takes a mapping, JSON text or raw JSON bytes and returns a frozen
dataclass with a `raw` mapping holding the full result document. Exact ratios are `ExactRatio(numerator,
denominator, reduced, decimal)` with `.fraction()`.

| Module | Functions and classes | Enums |
| --- | --- | --- |
| observation | `project_window`, `normalize_events`, `project_series` → `WindowProjection`, `EventNormalization` (`NormalizedEvent`), `SeriesProjection` | `WindowStatus` |
| SLO | `evaluate_slo_window`, `evaluate_alert`, `evaluate_experiment`, `evaluate_fixture_quality`, `evaluate_slo_series` → `SloWindowResult`, `AlertDecision`, `ExperimentResult` (`CohortExposure`), `FixtureQuality`, `SloSeriesResult` | `SloWindowStatus`, `AlertCondition`, `ExperimentStatus` |
| binding | `bind_capability` → `BindResult` (`Binding`, `BindReason`); `BindingRegistry(store=None).bind(run_id, request)` → `RunOutcome`, `.result(run_id)`, `.executions` | `BindStatus` |
| regression | `sanitize_candidate` → `RegressionCase`; `evaluate_case(case, oracle, candidate=None)` → `CaseEvaluation`; `review_oracle(book, review)` → `OracleReview`; `evaluate_manifest` → `EvaluationResult`; `check_causal_recovery(spans, failure, recovery)` → `CausalCheck` | `OracleKind`, `OracleLayer` |

Pages: [observation windows](observation-windows.md), [SLO evaluation](slo.md),
[capability binding](capability-binding.md), [regression cases](regression-cases.md).

## JSON Schemas

```python
schema_names() -> tuple[str, ...]      # every shipped record name, e.g. 'dhrithi.reservation/1'
schema(name) -> dict                   # the parsed schema; 'reservation/1' and 'reservation' also work
schema_text(name) -> str               # the exact file text
```

See [JSON Schema files](schemas.md).

## Results and errors

Two rules hold across the whole API:

- **A valid input with a negative outcome is a result.** Insufficient coverage, an identity mismatch, a rejected
  admission, a conflicting redelivery, a failed or inconclusive verdict and a verification finding are statuses.
- **A malformed input raises.** The exception is a `DhrithiError` subclass with `code` (the leading reason code),
  `message` and `issues` (each an `Issue(code, path, message)`). `validate` is the exception to the exception: it
  answers "is this valid?", so it returns a report instead of raising.

```python
try:
    report = dhrithi.assess_coverage(bundle, receipt, "guide-canary-01")
except dhrithi.DhrithiError as err:
    print(err.code, [(i.code, i.path) for i in err.issues])   # malformed input
else:
    print(report.status)                                     # supported, insufficient_coverage, ...
```

[Lesson 12](../learn/12-using-it-from-a-service.md) runs this pattern on real inputs, and the
[reason codes](reason-codes.md) page lists every code with an input that produces it.

## Where each part is explained

| Functions | Lesson | Concept |
| --- | --- | --- |
| `loads_strict`, `canonical_bytes`, `content_digest`, `validate`, `schema` | [3](../learn/03-a-document-on-the-wire.md), [4](../learn/04-the-same-bytes-everywhere.md), [5](../learn/05-validating-and-reason-codes.md) | [Wire and canonical bytes](../concepts/wire-and-canonical-bytes.md) |
| `compile_contract`, `assess_coverage`, `assess_coverage_many` | [2](../learn/02-first-run.md), [6](../learn/06-obligations-and-coverage.md) | [Coverage](../concepts/coverage.md) |
| `evaluate_admission`, `aggregate_verdict` | [7](../learn/07-decisions-and-verdicts.md) | [Decisions and verdicts](../concepts/decisions-and-verdicts.md) |
| `EvidenceStore`, `record_event`, `record_events` | [8](../learn/08-keeping-evidence.md), [12](../learn/12-using-it-from-a-service.md) | [Architecture](../concepts/architecture.md#the-store) |
| `reserve`, `observe`, `grant_epoch` | [9](../learn/09-spending-within-a-budget.md) | [Budget ledger](budget-ledger.md) |
| `build_manifest`, `verify` | [10](../learn/10-proving-it-later.md) | [Provenance](provenance.md) |
