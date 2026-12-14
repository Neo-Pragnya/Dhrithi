---
title: "Troubleshooting"
description: "Start from what you see: an exit status, a status in a report, or a reason code. Every message on this page was produced by a real run."
---

# Troubleshooting

Start from what you see. If you have a reason code, jump to [By reason code](#by-reason-code): every code is
there with the exact message Dhrithi prints and what to do. The messages were produced by really triggering each
code with [`examples/reason_codes.py`](../../examples/reason_codes.py).

## By what you see

### The command exits with status 2

The input could not be used at all. The output is `{"error": {"code": …, "message": …, "issues": …}}`; look up
the `code` [below](#by-reason-code). If the code is `io_error`, the file could not be read: check the path and its
permissions. `io_error` is the command line's own code, not one of the 39 reason codes; its `issues` list is
empty (from 0.1.2; before, the key was missing).

`validate` is different: a readable file that breaks the rules is a valid question with a negative answer, so it
prints a report and exits with status 1.

### The command exits with status 3

Inconclusive. From `dhrithi verdict`, at least one mandatory check was `unknown` and none failed; the `missing`
list names them. From `dhrithi verify`, evidence is missing; the findings name each missing file. Provide the
missing results or files, and run it again.

### Coverage says `identity_mismatch`

The receipt is about something else, so no rule was compared. The report's `reasons` name the field, what was
expected and what was found:

| `field` | Usually means |
| --- | --- |
| `deployment_id` | You passed another deployment than the one that wrote the receipt. Check `--deployment`. |
| `bundle_sha256` | The receipt names another bundle. A rule changed and the runtime still runs the old bundle, or you compiled with another `--release`. Recompute with `dhrithi digest`. |
| `release_id` | The receipt is for another release of the same subject. |
| `subject` | The receipt is for another agent or system. |

### Coverage says `insufficient_coverage`

Identity matched, but not every rule is supported. Read `rules`: each has an `assessment` and, when it is
`observe_only` or `unsupported`, a list of `mismatches` (the field, what was claimed, what is required). A rule
that is `not_claimed` has no claim at all. A `reasons` entry `unknown_rule_claimed` means the receipt claims a rule
the bundle does not have. [Lesson 6](06-obligations-and-coverage.md) walks through one.

### Coverage says `unsupported_major`

The bundle or the receipt names a schema version this Dhrithi does not read. The report has no ratios. Send a v1
record.

### An import says `conflict`

Two different payloads arrived under the same event key (tenant, deployment, schema major, producer,
`event_id`). The store kept the first one and wrote the second to a conflict record (`store.conflicts()`). Find
out which producer reused the `event_id`; a retry of the same event would have been a `duplicate`.

### `verify` says `integrity_conflict`, `missing_evidence` or `invalid_evidence`

Each finding names the artifact and what is wrong. `digest_mismatch`: the file changed after the manifest was
written. `artifact_missing`: a required file is not there. `artifact_invalid`: the file is not a valid record of
its kind. `artifact_unreadable`: the file could not be read safely, for example a link that leads outside the
folder, a named pipe, or a JSON record over 1 MiB. `identity_mismatch`: a receipt or decision names the digest
of a bundle whose `subject` or `release_id` is not its own; `expected` shows the bundle's value and `actual` the
record's (from 0.1.2). See [lesson 10](10-proving-it-later.md) and the
[provenance reference](../reference/provenance.md).

### A digest does not match what another program computed

Both sides must digest the **canonical bytes**, not the file as written: keys sorted, no whitespace, ASCII. In
Python that is `json.dumps(obj, ensure_ascii=True, sort_keys=True, separators=(",", ":"))`. A value that is a float
or a non-ASCII string cannot be digested at all. See [lesson 4](04-the-same-bytes-everywhere.md).

### A single call is slower than I expected

A single call from Python objects is slower than plain Python in the committed benchmarks: the strict reading,
schema validation and the call into the core cost more than the work itself. Pass bytes, and use the batch
functions. [Lesson 12](12-using-it-from-a-service.md) has the measured numbers.

## By reason code

Every code, grouped by the exception family it belongs to. The text in code style is the message Dhrithi printed; the
link shows the input that produced it.

<!-- generated: troubleshooting-codes -->

### ValidationError (family `validation`)

**`invalid_json`** at `$`: `expected a string key (byte 32)`

The text is not JSON (here: a trailing comma). Produce the record with a JSON library instead of by hand; check for trailing commas, NaN and control characters.
([input that produces it](../reference/reason-codes.md#invalid_json))

**`duplicate_key`** at `$.schema`: `duplicate key "schema" (byte 43)`

An object repeats a key, so the reader cannot know which value is meant. Write each key once. Many JSON libraries silently keep the last value; Dhrithi refuses instead.
([input that produces it](../reference/reason-codes.md#duplicate_key))

**`float_not_allowed`** at `$.rules[0].limit_inclusive`: `numbers with a fraction or exponent are outside the wire profile (byte 97)`

A number has a fraction or an exponent (here: 3.0). Send whole numbers as integers (3, not 3.0 or 3e0). Counts and limits are always integers.
([input that produces it](../reference/reason-codes.md#float_not_allowed))

**`non_ascii_string`** at `$.subject`: `character outside ASCII (byte 325)`

A string holds a character outside ASCII (here: an accented letter in the subject). Use ASCII identifiers. Escaping the character as \u00e9 does not help: escaped non-ASCII is refused too.
([input that produces it](../reference/reason-codes.md#non_ascii_string))

**`unsafe_integer`** at `$.rules[0].limit_inclusive`: `integer magnitude above 9007199254740991 (byte 91)`

An integer is outside +/- 9,007,199,254,740,991 (2^53 - 1), where other languages lose precision. Keep counts and limits within the safe-integer range.
([input that produces it](../reference/reason-codes.md#unsafe_integer))

**`input_too_large`** at `$`: `document is 1048578 bytes; the bound is 1048576`

The record is larger than 1 MiB (here: 1 MiB of spaces before a small object). Records are small by design; split the data or send a digest of the large part instead.
([input that produces it](../reference/reason-codes.md#input_too_large))

**`nesting_too_deep`** at `$[0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0][0]`: `nesting deeper than 32 (byte 32)`

Arrays and objects are nested more than 32 levels deep (here: 33 arrays). Flatten the structure; no Dhrithi record needs more than a few levels.
([input that produces it](../reference/reason-codes.md#nesting_too_deep))

**`not_an_object`** at `$.rules[0]`: `expected an object, found integer`

A record, or an item that must be an object, is something else (here: a rule that is a number). Each record and each rule, claim or check is a JSON object.
([input that produces it](../reference/reason-codes.md#not_an_object))

**`missing_field`** at `$.subject`: `required field "subject" is missing`

A required field is absent (here: subject). Add the field; the schema reference lists every required field per record.
([input that produces it](../reference/reason-codes.md#missing_field))

**`unknown_field`** at `$.owner`: `field "owner" is not part of the closed schema`

A field is not part of the closed schema (here: owner). Remove the field. The schemas are closed so that a typo or an unexpected field is never ignored.
([input that produces it](../reference/reason-codes.md#unknown_field))

**`invalid_type`** at `$.rules[0].limit_inclusive`: `expected an integer, found string`

A value has the wrong JSON type (here: the limit as a string). Send the type the schema names: "3" is a string, 3 is an integer.
([input that produces it](../reference/reason-codes.md#invalid_type))

**`invalid_identifier`** at `$.rules[0].rule_id`: `identifier must match ^[A-Za-z0-9][A-Za-z0-9@._/-]{0,127}$`

An identifier has characters outside A-Z a-z 0-9 @ . _ / - or does not start with a letter or digit (here: a space). Use identifiers like retrieval-attempt-ceiling, at most 128 characters.
([input that produces it](../reference/reason-codes.md#invalid_identifier))

**`invalid_digest`** at `$.bundle_sha256`: `digest must be 64 lowercase hexadecimal characters`

A digest is not 64 lowercase hex characters (here: upper case). Write SHA-256 digests in lowercase hex, exactly as dhrithi digest prints them.
([input that produces it](../reference/reason-codes.md#invalid_digest))

**`invalid_value`** at `$.rules[0].required_mode`: `"observe" is not one of ["enforce"]`

A value is outside the field's allowed constants (here: required_mode observe in a v1 contract). Use one of the allowed values; a v1 contract requires enforce before_dispatch on reserved_attempts per root_run.
([input that produces it](../reference/reason-codes.md#invalid_value))

**`out_of_range`** at `$.rules[0].limit_inclusive`: `-1 is outside [0, 9007199254740991]`

An integer is outside the field's range (here: a negative limit). Limits and current counts are 0 or more; a requested increment is 1 or more.
([input that produces it](../reference/reason-codes.md#out_of_range))

**`invalid_time`** at `$.time`: `time must be a calendar-valid UTC instant YYYY-MM-DDTHH:MM:SSZ`

A time is not a calendar-valid UTC instant in whole seconds ending in Z (here: 30 February). Write times as YYYY-MM-DDTHH:MM:SSZ in UTC; offsets such as +02:00 and fractions of a second are refused.
([input that produces it](../reference/reason-codes.md#invalid_time))

**`empty_array`** at `$.rules`: `at least one item is required`

An array that needs at least one item is empty (here: a bundle with no rules). A bundle needs at least one rule and a receipt at least one claim.
([input that produces it](../reference/reason-codes.md#empty_array))

**`duplicate_rule_id`** at `$.rules[1].rule_id`: `rule_id "retrieval-attempt-ceiling" appears more than once`

Two rules (or claims, or checks) share an identifier. Give every rule its own rule_id.
([input that produces it](../reference/reason-codes.md#duplicate_rule_id))

**`action_contradicts_limit`** at `$.action`: `current 3 + increment 1 against inclusive limit 3 gives reject_before_dispatch, not admit_before_dispatch`

A decision's action disagrees with current + requested_increment <= limit_inclusive (here: 3 + 1 against 3, admitted). The runtime's decision is wrong, or the numbers it reported are; admit exactly when current + increment <= limit.
([input that produces it](../reference/reason-codes.md#action_contradicts_limit))

**`bundle_join_failed`** at `$.event.limit_inclusive`: `event limit_inclusive "4" does not match bundle "3"`

An event does not join to the bundle it is imported against (here: it reports limit 4, the bundle says 3). The runtime applied a different limit than the contract; import against the bundle it actually ran, or fix the runtime.
([input that produces it](../reference/reason-codes.md#bundle_join_failed))

**`invalid_request`** at `$.deployments`: `one deployment per receipt`

A request argument has the wrong shape (here: two receipts but three deployment IDs in a batch call). Check the arguments against the API reference; a batch takes one deployment for all, or one per item.
([input that produces it](../reference/reason-codes.md#invalid_request))

**`unsupported_budget_unit`** at `$.unit`: `budget unit "billable_tokens" is typed but not supported in this release; only reserved_attempts can be reserved and settled`

A reservation names a budget unit that is typed but not supported yet (here: billable_tokens). Reserve reserved_attempts; the other units are reserved names for later releases.
([input that produces it](../reference/reason-codes.md#unsupported_budget_unit))

**`budget_limit_mismatch`** at `$.limit_inclusive`: `the ledger for run "run-1" and rule "retrieval-attempt-ceiling" has the inclusive limit 3, not 5`

A reservation's limit differs from the limit this run's ledger was opened with (here: 3, then 5). Every reservation of one run must carry the same limit_inclusive; a changed limit means a different contract.
([input that produces it](../reference/reason-codes.md#budget_limit_mismatch))

**`duplicate_artifact`** at `$.artifacts[1].name`: `artifact name "bundle" appears more than once`

An evidence manifest lists the same artifact name twice. Give each artifact in a manifest its own name.
([input that produces it](../reference/reason-codes.md#duplicate_artifact))

**`unsafe_path`** at `$.artifacts[0].path`: `"../secrets.json" must be a relative path inside the manifest directory (no '..', no absolute path)`

A manifest path is absolute or climbs out of the manifest's folder (here: ../secrets.json). List files by plain relative paths inside the manifest's folder; nothing outside it is ever read.
([input that produces it](../reference/reason-codes.md#unsafe_path))

### CompileError (family `compile`)

**`unresolved_source`** at `$.requirements.obligations[0].source`: `source "GUIDE-18" is not declared in sources`

An obligation names a source the requirement set does not declare. Add the source with its revision to sources, or correct the obligation's source.
([input that produces it](../reference/reason-codes.md#unresolved_source))

**`ambiguous_source`** at `$.requirements.sources[1].revision`: `source "GUIDE-17" is declared with revisions "r7" and "r6"`

A source is declared twice with different revisions, so the rule's revision is unclear. Declare each source once, at the revision the rule comes from.
([input that produces it](../reference/reason-codes.md#ambiguous_source))

**`ambiguous_boundary`** at `$.requirements.obligations[0].bound.comparison`: `the bound does not say whether the limit is inclusive (<=) or exclusive (<)`

An obligation's bound does not say whether the limit is inclusive (here: no comparison). Write the comparison: <= 3 (at most 3) or < 3 (fewer than 3). Dhrithi never guesses which you meant.
([input that produces it](../reference/reason-codes.md#ambiguous_boundary))

**`unsupported_comparison`** at `$.requirements.obligations[0].bound.comparison`: `comparison ">=" is not <= or <`

A comparison other than <= or < (here: >=, a minimum rather than a ceiling). V1 contracts express ceilings only; write the rule as an upper bound.
([input that produces it](../reference/reason-codes.md#unsupported_comparison))

**`unsatisfiable_bound`** at `$.requirements.obligations[0].bound.limit`: `no non-negative count is below 0`

No count of 0 or more satisfies the bound (here: < 0). Check the rule; "fewer than 0 attempts" cannot be met by any run.
([input that produces it](../reference/reason-codes.md#unsatisfiable_bound))

**`unsupported_unit`** at `$.requirements.obligations[0].unit`: `unit "completed_calls" cannot be expressed in dhrithi.contract/1; it supports "reserved_attempts"`

A unit a v1 contract cannot express (here: completed_calls). V1 contracts count reserved_attempts; a receipt may still claim other units honestly.
([input that produces it](../reference/reason-codes.md#unsupported_unit))

**`unsupported_scope`** at `$.requirements.obligations[0].scope`: `scope "worker" cannot be expressed in dhrithi.contract/1; it supports "root_run"`

A scope a v1 contract cannot express (here: worker). V1 contracts count per root_run, across every worker of the run.
([input that produces it](../reference/reason-codes.md#unsupported_scope))

**`unsupported_enforcement_point`** at `$.requirements.obligations[0].enforcement_point`: `enforcement_point "after_dispatch" cannot be expressed in dhrithi.contract/1; it supports "before_dispatch"`

An enforcement point a v1 contract cannot express (here: after_dispatch). V1 contracts require before_dispatch, the only point where a call can still be stopped.
([input that produces it](../reference/reason-codes.md#unsupported_enforcement_point))

**`unsupported_mode`** at `$.requirements.obligations[0].mode`: `mode "observe" cannot be expressed in dhrithi.contract/1; it supports "enforce"`

A required mode a v1 contract cannot express (here: observe). V1 contracts require enforce; observation-only claims show up in coverage as observe_only.
([input that produces it](../reference/reason-codes.md#unsupported_mode))

### UnsupportedVersionError (family `unsupported_version`)

**`unsupported_major`** at `$.schema`: `schema "dhrithi.contract/2"; this reader supports "dhrithi.contract/1" only`

The schema field names a major version this reader does not read (here: dhrithi.contract/2). Send a v1 record, or upgrade to a Dhrithi that reads the newer major. A v1 reader never guesses.
([input that produces it](../reference/reason-codes.md#unsupported_major))

**`store_format_unsupported`** at `$`: `store format 99 is newer than this build's 4`

The store file was written by a newer store format than this Dhrithi reads (here: format 99). Open the file with the Dhrithi version that wrote it, or a newer one; an older build never guesses at a newer format.
([input that produces it](../reference/reason-codes.md#store_format_unsupported))

### StoreError (family `store`)

**`out_of_scope`** at `$.deployment_id`: `event deployment "guide-canary-01" is outside the store scope "guide-canary-02"`

An event from another deployment reaches a store pinned to one deployment. Import each deployment's events into a store (or handle) pinned to that deployment, or use an unpinned handle.
([input that produces it](../reference/reason-codes.md#out_of_scope))

**`store_failure`** at `$`: `sqlite: unable to open database file: no-such-folder/evidence.db`

The embedded store cannot do its work (here: the store path is a folder that does not exist). Check the path, the folder's permissions and free disk space; the message says what SQLite reported.
([input that produces it](../reference/reason-codes.md#store_failure))

**`store_scope_mode_mismatch`** at `$.deployment_id`: `tenant "acme" is used pinned in this store; this handle is unpinned. Open every handle of the tenant with a deployment_id`

A tenant was first written pinned to a deployment and is now opened unpinned (or the reverse). Open every handle for a tenant the same way it was first used; the message names the recorded mode.
([input that produces it](../reference/reason-codes.md#store_scope_mode_mismatch))

<!-- end generated: troubleshooting-codes -->
