# Reason codes

Every rejection carries a stable `code` (and each issue inside it has its own `code` and a JSON path such as
`$.rules[0].limit_inclusive`). A code is never renamed or reused with another meaning. The **family** picks the
Python exception: `validation` → `ValidationError`, `compile` → `CompileError`, `unsupported_version` →
`UnsupportedVersionError`, `store` → `StoreError`.

There are 39 codes. The tables below say what each means. [Every code, with a real input](#every-code-with-a-real-input)
then shows, for each one, the smallest input that produces it, what Dhrithi really returned, and what to do. Those
entries are generated from [`examples/reason_codes.py`](../../examples/reason_codes.py) and checked on every docs
build. New to reason codes? Start with [lesson 5](../learn/05-validating-and-reason-codes.md).

How a code reaches you:

- **In a report.** `dhrithi.validate` answers "is this record valid?", so a refusal is a report with
  `valid: false` and one issue per problem.
- **As an exception.** A function that needs a valid input (`assess_coverage`, `record_event`, `compile_contract`,
  …) raises a `DhrithiError` subclass. `err.code` is the leading code and `err.issues` lists every issue.
- **On the command line.** An exception is exit status 2 and `{"error": {"code", "message", "issues"}}`. A
  `validate` refusal is a report and exit status 1. A file that cannot be read is the CLI's own code `io_error`
  (not one of the 39), with `issues: []` (from 0.1.2; before, the body had no `issues` key).

## Strict reader (family `validation`)

| Code | Meaning |
| --- | --- |
| `invalid_json` | Not JSON: syntax error, trailing data, NaN, a control character in a string |
| `duplicate_key` | An object repeats a key |
| `float_not_allowed` | A number has a fraction or an exponent |
| `non_ascii_string` | A string or key holds a character outside ASCII, raw or escaped |
| `unsafe_integer` | An integer outside ±9,007,199,254,740,991 |
| `input_too_large` | Larger than the size bound: 1 MiB per record (`validate`, record imports, coverage inputs); 16 MiB for a document given to `loads_strict`, `canonical_bytes`, `content_digest`, `canonicalize_bytes` or `digest_bytes`, and per batch |
| `nesting_too_deep` | Arrays and objects nested deeper than 32 |

## Records (family `validation`, except `unsupported_major`)

| Code | Meaning |
| --- | --- |
| `unsupported_major` | `schema` is missing or names a kind or major this reader does not support (family `unsupported_version`) |
| `not_an_object` | A record or nested item is not an object |
| `missing_field` | A required field is absent |
| `unknown_field` | A field outside the closed schema |
| `invalid_type` | Wrong JSON type |
| `invalid_identifier` | Not `^[A-Za-z0-9][A-Za-z0-9@._/-]{0,127}$` |
| `invalid_digest` | Not 64 lowercase hex characters |
| `invalid_value` | Outside the field's constant or enumeration |
| `out_of_range` | An integer outside the field's range |
| `invalid_time` | Not a calendar-valid UTC instant in whole seconds ending in `Z` (offsets are refused) |
| `empty_array` | An array that needs at least one item is empty |
| `duplicate_rule_id` | Two rules, claims or checks share an identifier |
| `action_contradicts_limit` | A decision's action disagrees with `current + requested_increment <= limit_inclusive` |

## Compilation (family `compile`)

| Code | Meaning |
| --- | --- |
| `unresolved_source` | An obligation names an undeclared source |
| `ambiguous_source` | A source declared twice with different revisions |
| `ambiguous_boundary` | An obligation does not say whether its bound is inclusive |
| `unsupported_comparison` | A comparison other than `<=` or `<` |
| `unsatisfiable_bound` | No non-negative count satisfies the bound (for example `< 0`) |
| `unsupported_unit` | A unit the v1 contract cannot express |
| `unsupported_scope` | A scope the v1 contract cannot express |
| `unsupported_enforcement_point` | An enforcement point the v1 contract cannot express |
| `unsupported_mode` | A required mode the v1 contract cannot express |

## Store and import

| Code | Family | Meaning |
| --- | --- | --- |
| `out_of_scope` | `store` | The event belongs to another deployment than the store is pinned to |
| `bundle_join_failed` | `validation` | The event does not join to the bundle it was imported against |
| `store_format_unsupported` | `unsupported_version` | The store file was written by a newer format |
| `store_failure` | `store` | The embedded store failed (I/O, locking, corruption) |
| `store_scope_mode_mismatch` | `store` | The tenant is used pinned in this store and the handle is unpinned, or the reverse; the message names the recorded mode. Also refuses writes for a tenant whose older data holds both modes (see [open question 2](../open-questions.md)) |
| `invalid_request` | `validation` | A request argument has the wrong shape |

## Coverage reasons

Coverage reports are results, not errors. Their `reasons` use: `identity_mismatch` (with the `field`:
`bundle_sha256`, `release_id`, `subject` or `deployment_id`) and `unknown_rule_claimed`. A receipt with an
unsupported major gives the status `unsupported_major` and no ratios.


## Budget ledger and evidence manifest

| Code | Family | Meaning |
| --- | --- | --- |
| `unsupported_budget_unit` | `validation` | A reservation names a budget unit that is typed but not supported in this release (only `reserved_attempts` is) |
| `budget_limit_mismatch` | `validation` | A reservation's `limit_inclusive` differs from the limit this run's ledger was opened with |
| `duplicate_artifact` | `validation` | An evidence manifest lists the same artifact name twice |
| `unsafe_path` | `validation` | A manifest path is absolute, climbs out of the manifest directory or is otherwise not a plain relative path |

Reservation and settlement outcomes (`admitted`, `rejected`, `replay`, `identity_conflict`, `fenced`; `recorded`,
`duplicate`, `terminal_conflict`, `invalid_state`, `unknown_action`) and verifier findings are results, not errors:
see [Budget ledger](budget-ledger.md) and [Evidence manifest and offline verifier](provenance.md). The verifier's
finding codes are a closed set listed there: `artifact_missing`, `artifact_unreadable`, `artifact_invalid`,
`digest_mismatch`, `bundle_missing`, `receipt_bundle_mismatch`, `identity_mismatch` (from 0.1.2: a receipt or
decision names a bundle of another `subject` or `release_id`, the same code coverage uses), `receipt_missing`,
`decision_rule_mismatch`, `decision_replay_mismatch`, `dependency_missing` and `dependency_mismatch`.

## Every code, with a real input

Each entry below was produced by running the input shown. The helpers are from `examples/reason_codes.py`:
`check(record)` is `dhrithi.validate(record)`; `bundle(**changes)` is the example contract
(`examples/data/contract.json`) with its one rule changed; `requirements(**changes)` is the example requirement
set with its one obligation changed; `reservation(**changes)` is a `dhrithi.reservation/1` request for the example
rule; `BUNDLE`, `RECEIPT`, `DECISION` and `REQUIREMENTS` are the files in `examples/data/`.

<!-- generated: reason-code-entries -->

### `invalid_json`

**Triggered by:** The text is not JSON (here: a trailing comma).

```python
return check('{"schema": "dhrithi.contract/1",}')
```

**Reaches you as:** an issue in a `dhrithi.validate` report; for the same input `dhrithi.loads_strict` raises `ValidationError`. Family `validation`.

- path: `$`
- message: `expected a string key (byte 32)`

**What to do:** Produce the record with a JSON library instead of by hand; check for trailing commas, NaN and control characters.

### `duplicate_key`

**Triggered by:** An object repeats a key, so the reader cannot know which value is meant.

```python
return check('{"schema": "dhrithi.contract/1", "schema": "dhrithi.contract/1"}')
```

**Reaches you as:** an issue in a `dhrithi.validate` report; for the same input `dhrithi.loads_strict` raises `ValidationError`. Family `validation`.

- path: `$.schema`
- message: `duplicate key "schema" (byte 43)`

**What to do:** Write each key once. Many JSON libraries silently keep the last value; Dhrithi refuses instead.

### `float_not_allowed`

**Triggered by:** A number has a fraction or an exponent (here: 3.0).

```python
return check(json.dumps(BUNDLE).replace('"limit_inclusive": 3', '"limit_inclusive": 3.0'))
```

**Reaches you as:** an issue in a `dhrithi.validate` report; for the same input `dhrithi.loads_strict` raises `ValidationError`. Family `validation`.

- path: `$.rules[0].limit_inclusive`
- message: `numbers with a fraction or exponent are outside the wire profile (byte 97)`

**What to do:** Send whole numbers as integers (3, not 3.0 or 3e0). Counts and limits are always integers.

### `non_ascii_string`

**Triggered by:** A string holds a character outside ASCII (here: an accented letter in the subject).

```python
return check(json.dumps(bundle() | {"subject": "guide-agént"}, ensure_ascii=False))
```

**Reaches you as:** an issue in a `dhrithi.validate` report; for the same input `dhrithi.loads_strict` raises `ValidationError`. Family `validation`.

- path: `$.subject`
- message: `character outside ASCII (byte 325)`

**What to do:** Use ASCII identifiers. Escaping the character as \u00e9 does not help: escaped non-ASCII is refused too.

### `unsafe_integer`

**Triggered by:** An integer is outside +/- 9,007,199,254,740,991 (2^53 - 1), where other languages lose precision.

```python
return check(bundle(limit_inclusive=9007199254740992))
```

**Reaches you as:** an issue in a `dhrithi.validate` report; for the same input `dhrithi.loads_strict` raises `ValidationError`. Family `validation`.

- path: `$.rules[0].limit_inclusive`
- message: `integer magnitude above 9007199254740991 (byte 91)`

**What to do:** Keep counts and limits within the safe-integer range.

### `input_too_large`

**Triggered by:** The record is larger than 1 MiB (here: 1 MiB of spaces before a small object).

```python
return check(" " * (1024 * 1024) + "{}")
```

**Reaches you as:** an issue in a `dhrithi.validate` report; for the same input `dhrithi.record_event` raises `ValidationError`. Family `validation`.

- path: `$`
- message: `document is 1048578 bytes; the bound is 1048576`

**What to do:** Records are small by design; split the data or send a digest of the large part instead.

### `nesting_too_deep`

**Triggered by:** Arrays and objects are nested more than 32 levels deep (here: 33 arrays).

```python
return check("[" * 33 + "]" * 33)
```

**Reaches you as:** an issue in a `dhrithi.validate` report; for the same input `dhrithi.loads_strict` raises `ValidationError`. Family `validation`.

- path: `$[0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0]`
- message: `nesting deeper than 32 (byte 32)`

**What to do:** Flatten the structure; no Dhrithi record needs more than a few levels.

### `unsupported_major`

**Triggered by:** The schema field names a major version this reader does not read (here: dhrithi.contract/2).

```python
return check(bundle() | {"schema": "dhrithi.contract/2"})
```

**Reaches you as:** an issue in a `dhrithi.validate` report; for the same input `dhrithi.record_event` raises `UnsupportedVersionError`. Family `unsupported_version`.

- path: `$.schema`
- message: `schema "dhrithi.contract/2"; this reader supports "dhrithi.contract/1" only`

**What to do:** Send a v1 record, or upgrade to a Dhrithi that reads the newer major. A v1 reader never guesses.

### `not_an_object`

**Triggered by:** A record, or an item that must be an object, is something else (here: a rule that is a number).

```python
return check(bundle() | {"rules": [7]})
```

**Reaches you as:** an issue in a `dhrithi.validate` report; for the same input `dhrithi.assess_coverage` raises `ValidationError`. Family `validation`.

- path: `$.rules[0]`
- message: `expected an object, found integer`

**What to do:** Each record and each rule, claim or check is a JSON object.

### `missing_field`

**Triggered by:** A required field is absent (here: subject).

```python
b = bundle()
del b["subject"]
return check(b)
```

**Reaches you as:** an issue in a `dhrithi.validate` report; for the same input `dhrithi.assess_coverage` raises `ValidationError`. Family `validation`.

- path: `$.subject`
- message: `required field "subject" is missing`

**What to do:** Add the field; the schema reference lists every required field per record.

### `unknown_field`

**Triggered by:** A field is not part of the closed schema (here: owner).

```python
return check(bundle() | {"owner": "team-a"})
```

**Reaches you as:** an issue in a `dhrithi.validate` report; for the same input `dhrithi.assess_coverage` raises `ValidationError`. Family `validation`.

- path: `$.owner`
- message: `field "owner" is not part of the closed schema`

**What to do:** Remove the field. The schemas are closed so that a typo or an unexpected field is never ignored.

### `invalid_type`

**Triggered by:** A value has the wrong JSON type (here: the limit as a string).

```python
return check(bundle(limit_inclusive="3"))
```

**Reaches you as:** an issue in a `dhrithi.validate` report; for the same input `dhrithi.assess_coverage` raises `ValidationError`. Family `validation`.

- path: `$.rules[0].limit_inclusive`
- message: `expected an integer, found string`

**What to do:** Send the type the schema names: "3" is a string, 3 is an integer.

### `invalid_identifier`

**Triggered by:** An identifier has characters outside A-Z a-z 0-9 @ . _ / - or does not start with a letter or digit (here: a space).

```python
return check(bundle(rule_id="retrieval attempt"))
```

**Reaches you as:** an issue in a `dhrithi.validate` report; for the same input `dhrithi.assess_coverage` raises `ValidationError`. Family `validation`.

- path: `$.rules[0].rule_id`
- message: `identifier must match ^[A-Za-z0-9][A-Za-z0-9@._/-]{0,127}$`

**What to do:** Use identifiers like retrieval-attempt-ceiling, at most 128 characters.

### `invalid_digest`

**Triggered by:** A digest is not 64 lowercase hex characters (here: upper case).

```python
return check(RECEIPT | {"bundle_sha256": RECEIPT["bundle_sha256"].upper()})
```

**Reaches you as:** an issue in a `dhrithi.validate` report; for the same input `dhrithi.assess_coverage` raises `ValidationError`. Family `validation`.

- path: `$.bundle_sha256`
- message: `digest must be 64 lowercase hexadecimal characters`

**What to do:** Write SHA-256 digests in lowercase hex, exactly as dhrithi digest prints them.

### `invalid_value`

**Triggered by:** A value is outside the field's allowed constants (here: required_mode observe in a v1 contract).

```python
return check(bundle(required_mode="observe"))
```

**Reaches you as:** an issue in a `dhrithi.validate` report; for the same input `dhrithi.assess_coverage` raises `ValidationError`. Family `validation`.

- path: `$.rules[0].required_mode`
- message: `"observe" is not one of ["enforce"]`

**What to do:** Use one of the allowed values; a v1 contract requires enforce before_dispatch on reserved_attempts per root_run.

### `out_of_range`

**Triggered by:** An integer is outside the field's range (here: a negative limit).

```python
return check(bundle(limit_inclusive=-1))
```

**Reaches you as:** an issue in a `dhrithi.validate` report; for the same input `dhrithi.assess_coverage` raises `ValidationError`. Family `validation`.

- path: `$.rules[0].limit_inclusive`
- message: `-1 is outside [0, 9007199254740991]`

**What to do:** Limits and current counts are 0 or more; a requested increment is 1 or more.

### `invalid_time`

**Triggered by:** A time is not a calendar-valid UTC instant in whole seconds ending in Z (here: 30 February).

```python
return check(DECISION | {"time": "2026-02-30T00:00:00Z"})
```

**Reaches you as:** an issue in a `dhrithi.validate` report; for the same input `dhrithi.record_event` raises `ValidationError`. Family `validation`.

- path: `$.time`
- message: `time must be a calendar-valid UTC instant YYYY-MM-DDTHH:MM:SSZ`

**What to do:** Write times as YYYY-MM-DDTHH:MM:SSZ in UTC; offsets such as +02:00 and fractions of a second are refused.

### `empty_array`

**Triggered by:** An array that needs at least one item is empty (here: a bundle with no rules).

```python
return check(bundle() | {"rules": []})
```

**Reaches you as:** an issue in a `dhrithi.validate` report; for the same input `dhrithi.assess_coverage` raises `ValidationError`. Family `validation`.

- path: `$.rules`
- message: `at least one item is required`

**What to do:** A bundle needs at least one rule and a receipt at least one claim.

### `duplicate_rule_id`

**Triggered by:** Two rules (or claims, or checks) share an identifier.

```python
b = bundle()
b["rules"].append(copy.deepcopy(b["rules"][0]))
return check(b)
```

**Reaches you as:** an issue in a `dhrithi.validate` report; for the same input `dhrithi.assess_coverage` raises `ValidationError`. Family `validation`.

- path: `$.rules[1].rule_id`
- message: `rule_id "retrieval-attempt-ceiling" appears more than once`

**What to do:** Give every rule its own rule_id.

### `action_contradicts_limit`

**Triggered by:** A decision's action disagrees with current + requested_increment <= limit_inclusive (here: 3 + 1 against 3, admitted).

```python
return check(DECISION | {"action": "admit_before_dispatch"})
```

**Reaches you as:** an issue in a `dhrithi.validate` report; for the same input `dhrithi.record_event` raises `ValidationError`. Family `validation`.

- path: `$.action`
- message: `current 3 + increment 1 against inclusive limit 3 gives reject_before_dispatch, not admit_before_dispatch`

**What to do:** The runtime's decision is wrong, or the numbers it reported are; admit exactly when current + increment <= limit.

### `unresolved_source`

**Triggered by:** An obligation names a source the requirement set does not declare.

```python
return dhrithi.compile_contract(requirements(source="GUIDE-18"), "guide-r7")
```

**Reaches you as:** `CompileError` is raised. Family `compile`.

- path: `$.requirements.obligations[0].source`
- message: `source "GUIDE-18" is not declared in sources`

**What to do:** Add the source with its revision to sources, or correct the obligation's source.

### `ambiguous_source`

**Triggered by:** A source is declared twice with different revisions, so the rule's revision is unclear.

```python
r = requirements()
r["sources"].append({"id": "GUIDE-17", "revision": "r6"})
return dhrithi.compile_contract(r, "guide-r7")
```

**Reaches you as:** `CompileError` is raised. Family `compile`.

- path: `$.requirements.sources[1].revision`
- message: `source "GUIDE-17" is declared with revisions "r7" and "r6"`

**What to do:** Declare each source once, at the revision the rule comes from.

### `ambiguous_boundary`

**Triggered by:** An obligation's bound does not say whether the limit is inclusive (here: no comparison).

```python
return dhrithi.compile_contract(requirements(bound={"limit": 3}), "guide-r7")
```

**Reaches you as:** `CompileError` is raised. Family `compile`.

- path: `$.requirements.obligations[0].bound.comparison`
- message: `the bound does not say whether the limit is inclusive (<=) or exclusive (<)`

**What to do:** Write the comparison: <= 3 (at most 3) or < 3 (fewer than 3). Dhrithi never guesses which you meant.

### `unsupported_comparison`

**Triggered by:** A comparison other than <= or < (here: >=, a minimum rather than a ceiling).

```python
return dhrithi.compile_contract(
    requirements(bound={"comparison": ">=", "limit": 3}), "guide-r7"
)
```

**Reaches you as:** `CompileError` is raised. Family `compile`.

- path: `$.requirements.obligations[0].bound.comparison`
- message: `comparison ">=" is not <= or <`

**What to do:** V1 contracts express ceilings only; write the rule as an upper bound.

### `unsatisfiable_bound`

**Triggered by:** No count of 0 or more satisfies the bound (here: < 0).

```python
return dhrithi.compile_contract(requirements(bound={"comparison": "<", "limit": 0}), "guide-r7")
```

**Reaches you as:** `CompileError` is raised. Family `compile`.

- path: `$.requirements.obligations[0].bound.limit`
- message: `no non-negative count is below 0`

**What to do:** Check the rule; "fewer than 0 attempts" cannot be met by any run.

### `unsupported_unit`

**Triggered by:** A unit a v1 contract cannot express (here: completed_calls).

```python
return dhrithi.compile_contract(requirements(unit="completed_calls"), "guide-r7")
```

**Reaches you as:** `CompileError` is raised. Family `compile`.

- path: `$.requirements.obligations[0].unit`
- message: `unit "completed_calls" cannot be expressed in dhrithi.contract/1; it supports "reserved_attempts"`

**What to do:** V1 contracts count reserved_attempts; a receipt may still claim other units honestly.

### `unsupported_scope`

**Triggered by:** A scope a v1 contract cannot express (here: worker).

```python
return dhrithi.compile_contract(requirements(scope="worker"), "guide-r7")
```

**Reaches you as:** `CompileError` is raised. Family `compile`.

- path: `$.requirements.obligations[0].scope`
- message: `scope "worker" cannot be expressed in dhrithi.contract/1; it supports "root_run"`

**What to do:** V1 contracts count per root_run, across every worker of the run.

### `unsupported_enforcement_point`

**Triggered by:** An enforcement point a v1 contract cannot express (here: after_dispatch).

```python
return dhrithi.compile_contract(requirements(enforcement_point="after_dispatch"), "guide-r7")
```

**Reaches you as:** `CompileError` is raised. Family `compile`.

- path: `$.requirements.obligations[0].enforcement_point`
- message: `enforcement_point "after_dispatch" cannot be expressed in dhrithi.contract/1; it supports "before_dispatch"`

**What to do:** V1 contracts require before_dispatch, the only point where a call can still be stopped.

### `unsupported_mode`

**Triggered by:** A required mode a v1 contract cannot express (here: observe).

```python
return dhrithi.compile_contract(requirements(mode="observe"), "guide-r7")
```

**Reaches you as:** `CompileError` is raised. Family `compile`.

- path: `$.requirements.obligations[0].mode`
- message: `mode "observe" cannot be expressed in dhrithi.contract/1; it supports "enforce"`

**What to do:** V1 contracts require enforce; observation-only claims show up in coverage as observe_only.

### `out_of_scope`

**Triggered by:** An event from another deployment reaches a store pinned to one deployment.

```python
store = dhrithi.EvidenceStore.memory("acme", "guide-canary-02")
return dhrithi.record_event(store, DECISION)
```

**Reaches you as:** `StoreError` is raised. Family `store`.

- path: `$.deployment_id`
- message: `event deployment "guide-canary-01" is outside the store scope "guide-canary-02"`

**What to do:** Import each deployment's events into a store (or handle) pinned to that deployment, or use an unpinned handle.

### `bundle_join_failed`

**Triggered by:** An event does not join to the bundle it is imported against (here: it reports limit 4, the bundle says 3).

```python
store = dhrithi.EvidenceStore.memory("acme")
event = DECISION | {"limit_inclusive": 4, "action": "admit_before_dispatch"}
return dhrithi.record_event(store, event, bundle=BUNDLE)
```

**Reaches you as:** `ValidationError` is raised. Family `validation`.

- path: `$.event.limit_inclusive`
- message: `event limit_inclusive "4" does not match bundle "3"`

**What to do:** The runtime applied a different limit than the contract; import against the bundle it actually ran, or fix the runtime.

### `store_format_unsupported`

**Triggered by:** The store file was written by a newer store format than this Dhrithi reads (here: format 99).

```python
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "evidence.db"
    dhrithi.EvidenceStore.open(path, "acme").close()
    with sqlite3.connect(
        path
    ) as db:  # simulate a newer build's file (no Dhrithi handle is open)
        db.execute("UPDATE dhrithi_meta SET value = '99' WHERE key = 'format_version'")
    db.close()
    return dhrithi.EvidenceStore.open(path, "acme")
```

**Reaches you as:** `UnsupportedVersionError` is raised. Family `unsupported_version`.

- path: `$`
- message: `store format 99 is newer than this build's 4`

**What to do:** Open the file with the Dhrithi version that wrote it, or a newer one; an older build never guesses at a newer format.

### `store_failure`

**Triggered by:** The embedded store cannot do its work (here: the store path is a folder that does not exist).

```python
return dhrithi.EvidenceStore.open("no-such-folder/evidence.db", "acme")
```

**Reaches you as:** `StoreError` is raised. Family `store`.

- path: `$`
- message: `sqlite: unable to open database file: no-such-folder/evidence.db`

**What to do:** Check the path, the folder's permissions and free disk space; the message says what SQLite reported.

### `store_scope_mode_mismatch`

**Triggered by:** A tenant was first written pinned to a deployment and is now opened unpinned (or the reverse).

```python
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "evidence.db"
    with dhrithi.EvidenceStore.open(path, "acme", "guide-canary-01") as pinned:
        dhrithi.record_event(pinned, DECISION)
    with dhrithi.EvidenceStore.open(path, "acme") as unpinned:
        return unpinned.events()
```

**Reaches you as:** `StoreError` is raised. Family `store`.

- path: `$.deployment_id`
- message: `tenant "acme" is used pinned in this store; this handle is unpinned. Open every handle of the tenant with a deployment_id`

**What to do:** Open every handle for a tenant the same way it was first used; the message names the recorded mode.

### `invalid_request`

**Triggered by:** A request argument has the wrong shape (here: two receipts but three deployment IDs in a batch call).

```python
deployments = ["guide-canary-01", "guide-canary-01", "guide-canary-01"]
return dhrithi.assess_coverage_many(BUNDLE, [RECEIPT, RECEIPT], deployments)
```

**Reaches you as:** `ValidationError` is raised. Family `validation`.

- path: `$.deployments`
- message: `one deployment per receipt`

**What to do:** Check the arguments against the API reference; a batch takes one deployment for all, or one per item.

### `unsupported_budget_unit`

**Triggered by:** A reservation names a budget unit that is typed but not supported yet (here: billable_tokens).

```python
store = dhrithi.EvidenceStore.memory("acme")
return dhrithi.reserve(store, reservation(unit="billable_tokens"))
```

**Reaches you as:** `ValidationError` is raised. Family `validation`.

- path: `$.unit`
- message: `budget unit "billable_tokens" is typed but not supported in this release; only reserved_attempts can be reserved and settled`

**What to do:** Reserve reserved_attempts; the other units are reserved names for later releases.

### `budget_limit_mismatch`

**Triggered by:** A reservation's limit differs from the limit this run's ledger was opened with (here: 3, then 5).

```python
store = dhrithi.EvidenceStore.memory("acme")
dhrithi.reserve(store, reservation())
return dhrithi.reserve(
    store, reservation(limit_inclusive=5, action_key="retrieve-2", action_id="action-2")
)
```

**Reaches you as:** `ValidationError` is raised. Family `validation`.

- path: `$.limit_inclusive`
- message: `the ledger for run "run-1" and rule "retrieval-attempt-ceiling" has the inclusive limit 3, not 5`

**What to do:** Every reservation of one run must carry the same limit_inclusive; a changed limit means a different contract.

### `duplicate_artifact`

**Triggered by:** An evidence manifest lists the same artifact name twice.

```python
spec = dhrithi.ArtifactSpec("bundle", "contract_bundle", "contract.json")
return dhrithi.build_manifest(DATA, "audit-1", [spec, spec])
```

**Reaches you as:** `ValidationError` is raised. Family `validation`.

- path: `$.artifacts[1].name`
- message: `artifact name "bundle" appears more than once`

**What to do:** Give each artifact in a manifest its own name.

### `unsafe_path`

**Triggered by:** A manifest path is absolute or climbs out of the manifest's folder (here: ../secrets.json).

```python
spec = dhrithi.ArtifactSpec("bundle", "contract_bundle", "../secrets.json")
return dhrithi.build_manifest(DATA, "audit-1", [spec])
```

**Reaches you as:** `ValidationError` is raised. Family `validation`.

- path: `$.artifacts[0].path`
- message: `"../secrets.json" must be a relative path inside the manifest directory (no '..', no absolute path)`

**What to do:** List files by plain relative paths inside the manifest's folder; nothing outside it is ever read.

<!-- end generated: reason-code-entries -->
