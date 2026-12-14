# Open questions

This page lists the places where the specification left a choice open, what Dhrithi does about each today, and
what would change it. Each item starts with one plain sentence on what it is about.

Choices Dhrithi has made where the specification leaves room, and places where its behaviour may not be what
was intended. Each open question states what Dhrithi does now
and what would change it; the decided ones follow at the end, newest first. None of the open ones changes a reason
code; a different answer would add codes or fields. Deciding §2 added `store_scope_mode_mismatch`; deciding §20
added the verifier finding `identity_mismatch`.

## 1. What counts as `observe_only`

*In plain words:* A runtime can watch an operation without stopping it. This item is about when such watching still counts as evidence for a rule, and when it does not count at all.

**Now**: a claim is `observe_only` when its mode is `observe` and its only differences from the rule are `mode`
and/or `enforcement_point`. Observation of the same operation, unit and scope at any point is observational
evidence; it never counts toward preventive coverage. Any other mismatch makes the claim `unsupported`.
**Open**: whether an observation after export should count as observational at all.

## 3. A receipt that claims a rule the bundle does not have

*In plain words:* A receipt says which rules a runtime enforces. This item is about a receipt that names a rule the release never had.

**Now**: coverage reports an `unknown_rule_claimed` reason and the status is `insufficient_coverage`, even if
every bundle rule is covered. **Open**: whether this should be a separate status, or ignored.

## 4. Advisory values in verdict input

*In plain words:* Some inputs to a verdict are scores that Dhrithi carries along but never uses. This item is about which numbers those scores may be.

**Now**: an advisory value must be an exact non-negative decimal **string** (`"0.97"`), because the profile has no
floats. Values are carried through unchanged and never read. **Open**: whether negative scores are needed.

## 5. A decision whose action contradicts its own numbers

*In plain words:* A decision event records the count, the limit and what was decided. This item is about an event whose decision does not follow from its own numbers.

**Now**: a decision that says `admit_before_dispatch` while `current + requested_increment > limit_inclusive`
(or the reverse) is rejected at validation with `action_contradicts_limit` and logged; it never reaches the
store. **Open**: whether such an event should instead be stored and flagged, since it is evidence of a faulty
runtime.

## 6. `str` in the Python API

*In plain words:* In Python, text can mean two things: a JSON document, or a single JSON string value. This item is about which one each function assumes.

**Now**: functions that take a *record* (`validate`, `compile_contract`, `assess_coverage`, `record_event`) treat a
`str` as JSON text and `bytes` as UTF-8 JSON text. `canonical_bytes` and `content_digest` take a *Python value*,
so a `str` there is a JSON string; pass JSON text to them as `bytes`. Property testing found the ambiguity;
this split removed it. **Open**: whether to add explicit `*_text` variants instead.

## 7. `requested_increment` minimum

*In plain words:* Each admission asks for some amount of budget. This item is about whether asking for zero makes sense.

**Now**: the decision schema and `evaluate_admission` require an increment of at least 1; a zero-cost action is
not an admission question. **Open**: whether zero should be allowed for observation-only events.

## 8. Comparison operators

*In plain words:* A requirement such as "fewer than 4 attempts" is turned into an inclusive limit. This item is about which comparisons can be written.

**Now**: only `<=` and `<` are compiled; `< n` becomes inclusive `n - 1`, and `< 0` is `unsatisfiable_bound`.
Upper bounds only. **Open**: lower bounds and equality, which the v1 contract profile cannot express.

## 9. Non-UTF-8 deliveries in a batch import

*In plain words:* A delivery may arrive as bytes that are not valid text. This item is about how the batch import and the single-event import report it, and why they differ.

**Now**: `record_events` takes bytes, so a delivery that is not UTF-8 is logged as an `invalid_json` rejection and
reported in its slot. `record_event` also accepts bytes, but decodes them before the native call, so such a
delivery raises `invalid_json` there and no rejection is logged. **Open**: whether the single-event path should log
the same rejection.

## 10. Replay before fencing

*In plain words:* A worker that has been replaced is fenced off. This item is about whether it may still read the answer to a request it made before it was replaced.

**Now**: a retransmission whose action key was already decided gets its recorded decision back (`replay`) even when
its epoch has since been fenced, because replay changes nothing. New reservations and settlements from a stale
epoch are refused. **Open**: whether a fenced worker should be refused reads too.

## 11. Budget units beyond reserved attempts

*In plain words:* The budget ledger counts attempts today. This item is about the other units it names, such as tokens and deadlines, which need different settlement rules.

**Now**: `deadline_seconds`, `billable_tokens` and `destination_slots` are typed and refused with
`unsupported_budget_unit`. **Open**: their settlement rules (a token budget settles the measured amount, not the
reservation; a deadline is not consumed by a count).

## 12. Evidence manifest scope

*In plain words:* The verifier checks digests and joins. This item lists what it does not check yet: signatures, request time, redacted files and receipts that change over time.

**Now**: the verifier joins a decision to a receipt by deployment and bundle digest, and does not check signatures,
request time or redaction. **Open**: a `disposition` field for redacted artifacts, and time-windowed receipts for
rolling deployments.

## 13. Freshness of a window

*In plain words:* A window's last reading must be recent enough. This item is about whether its first reading should have a limit too.

**Now**: only the end reading is judged against the freshness profile, because a
window's start reading is old by construction. **Open**: whether a profile should also bound the start reading.

## 14. Experiment misses

*In plain words:* An offline fault experiment stops after a number of misses. This item is about whether misses are counted over all groups or per group.

**Now**: `stop.max_misses` counts misses across all cohorts in execution order.
**Open**: whether the stop should be per cohort (for example treatment only).

## 15. Reset that ends above the start

*In plain words:* When a counter restarts and climbs back past where it started, two readings cannot show the restart. This item is about how to detect it.

**Now**: without reset details, a counter that restarted and climbed
past its start value is indistinguishable from growth. **Open**: whether a process start time should be required.

## Decided in 0.1.2

Decided on 2026-12-14. §20, §22 and §23 change output; the [changelog](https://github.com/Neo-Pragnya/Dhrithi/blob/main/CHANGELOG.md)
gives the before and after of each. §21 changes nothing.

## 20. `verify` checks release and subject

*In plain words:* The verifier used to link a receipt to a bundle by digest alone. It now also checks that the
receipt's (and each decision's) release and subject are the bundle's, as coverage does.

**Decided**: `verify` compares the `release_id` and `subject` of every receipt and every decision with the bundle
its `bundle_sha256` resolves to. Each field that differs is a finding with the code `identity_mismatch`, the code
`assess_coverage` uses for the same check, and the status `integrity_conflict`, the status the other join
contradictions (`receipt_bundle_mismatch`, `decision_rule_mismatch`) give. The finding's `expected` is
`{kind: "contract_bundle", name, sha256, field, value}` with the bundle's value; `actual` is `{field, value}` with
the receipt's or decision's. A decision's join status is then `integrity_conflict`; its replay is still reported.
`receipt_bundle_mismatch` keeps its meaning (no bundle present has the named digest, and a bundle of the same
subject and release has another), so a new code was not needed beyond the one coverage already had.

The smallest input: the wire bundle (release `guide-r7`) and the wire receipt with only `release_id` changed to
`guide-r8`, in one manifest. Before 0.1.2, `verified` with no findings; from 0.1.2, `integrity_conflict` with one
`identity_mismatch` on `release_id`. Every DHR-PROVENANCE acceptance case and every shipped example that verified
before still verifies. The [audit hand-over](applications/audit-handover.md) page shows the new result from a real
run. Tests: `tests/test_provenance.py::test_verify_reports_identity_mismatch_for_a_receipt_of_another_release_or_subject`,
`…_for_a_decision_of_another_release_or_subject` and
`crates/dhrithi-core/tests/provenance.rs::a_receipt_or_decision_of_another_release_or_subject_is_an_identity_mismatch`.

## 21. Two size bounds are the design

*In plain words:* One record may be at most 1 MiB, and the functions that only read or digest JSON accept up to
16 MiB. This is intended.

**Decided**: two bounds. `validate`, record imports and each coverage input refuse a document over 1 MiB
(1,048,576 bytes) with `input_too_large`, because none of the three records needs more. `loads_strict`,
`canonical_bytes`, `content_digest`, `canonicalize_bytes` and `digest_bytes` read and digest any profile JSON
document up to 16 MiB, because they must be able to read one whole batch. Reading a document with them does not
make it an acceptable record: `dhrithi.loads_strict(b" " * (2 * 1024 * 1024) + b"{}")` returns `{}`, and
`validate` of the same bytes reports `input_too_large`. No code changed. The
[wire profile](reference/wire-profile.md) and the [Python API](reference/python-api.md) say why.

## 22. The `schema` field of a report echoes the record

*In plain words:* When `validate` refuses a record because it names a newer major version, the report's `schema`
field now shows the version in the record, not the one the reader supports.

**Decided**: when `validate` refuses a record with `unsupported_major` at `$.schema` and the record's `schema` is a
string, the report's `schema` is that string. `dhrithi.validate({"schema": "dhrithi.contract/2", …})` returns
`kind='contract'`, `schema='dhrithi.contract/2'` and one `unsupported_major` issue whose message still names both
versions (`schema "dhrithi.contract/2"; this reader supports "dhrithi.contract/1" only`). Issues carry only `code`,
`path` and `message`, so the supported version stays in the message; no field was added. The same holds for
receipts and decisions, for `validate_bytes`, `validate_many` and `RecordCheck.report()`, and for a record that
names another kind's schema under an explicit `kind`. A record with no `schema` field (or a non-string one) still
reports the supported version, and an unknown kind still reports `schema: null`. Before 0.1.2, `schema` was the
supported version. Tests: `tests/test_wire.py::test_validate_report_schema_echoes_the_record_for_a_newer_major`,
`tests/test_wire.py::test_validate_report_schema_for_other_refusals_is_unchanged` and
`crates/dhrithi-core/tests/wire_profile.rs::a_report_for_a_newer_major_echoes_the_record_schema`.

## 23. The `io_error` body carries `issues`

*In plain words:* Every error the command line prints has an `issues` list, now including the one for a file it
cannot read.

**Decided**: `dhrithi validate no-such-file.json` exits 2 and prints
`{"error": {"code": "io_error", "message": …, "issues": []}}`, the shape of every other error body. Before 0.1.2
the body had no `issues` key. The [CLI reference](reference/cli.md#errors) shows the real output. Test:
`tests/test_cli.py::test_io_error_body_carries_an_empty_issues_list`.

## Decided in 0.1.0

## 2. Deployment in the store namespace, or a conflict

*In plain words:* One tenant's events may come from several deployments. This item decided whether a store keeps them apart or together, and why one tenant cannot be both.

**Decided**: a store is scoped to a tenant and optionally pinned to one deployment. Pinned, an event from
another deployment is rejected with `out_of_scope`. Unpinned, the namespace uses `*` for the deployment, so the
same `(producer, event_id)` arriving with a different `deployment_id` is a **conflict** (the bytes differ), not a
second event.

A tenant is used **either pinned or unpinned in one store, never both**. The store records the tenant's mode at
its first write of any kind (a decision event, a rejection, a budget-ledger change or a stored binding result).
After that, a handle of the other mode is refused with `store_scope_mode_mismatch` (family `store`), naming the
recorded mode: at open for SQLite, and on every read or write through a handle opened before the mode was
recorded (and through a shared in-memory store). So the same event cannot be accepted twice through
differently opened handles, and two workers cannot double a budget ceiling. Several pinned deployments of one
tenant in one file are allowed and stay separate namespaces. Other tenants choose their own mode.

**A file written before the mode was recorded** (a pre-release build) is handled from its data: a tenant whose
data is all pinned or all unpinned gets that mode at its next write. A tenant with data in **both** modes stays
readable through either mode, but every write for it is refused with `store_scope_mode_mismatch`. To resolve
it, read each namespace with its own handle (`events()`, and `budget_state` for the runs you need), import the
events into a new store file through handles of one mode, and switch writers to the new file.

## 16. Regression inputs are read as strictly as their schemas

*In plain words:* Regression cases and oracle books can be edited by hand. This item decided that Dhrithi checks them as strictly as its own schemas describe them.

**Decided**: the core refuses what the shipped schemas refuse. Reading a regression case, it checks
the closed shape of `lineage` (incident IDs, unique; run, release, bundle digest) and that
`dropped_fields`, when present, is an array of strings. Reading an oracle book, it checks every
entry, not only the one the review matches, and also the rules a schema cannot state: one entry per
input digest and layer, revisions numbered 1..n in order, each `oracle_id` naming its entry's layer
and revision, each oracle's layer equal to its entry's, and each `oracle_sha256` the content digest
of its oracle. Every case and book the core writes passes these checks; a hand-edited one that
breaks them is refused with the issue's path.

## 17. When the SQLite store moves to a newer format

*In plain words:* A store file's layout has a version. This item decided when an older file is upgraded: at its first write, never on open or read.

**Decided**: a new file is created at format 1. Formats 2 (budget-ledger tables), 3 (the binding-run
table) and 4 (`dhrithi_scope_modes`, the tenant's scope mode, see §2) are added together by the first
write of any kind — a decision import or rejection, a budget-ledger change or a stored capability-binding
result — inside that write's `BEGIN IMMEDIATE` transaction, never at open and never on a read. A file
that was only opened stays at format 1.

## 18. Alert threshold boundary

*In plain words:* An alert compares a burn rate with a threshold. This item decided what happens when the two are exactly equal.

**Decided**: inclusive. A window breaches when `threshold <= burn_rate`, so a burn rate equal to the
threshold fires; the result says so in `breach_rule`. A strict form would need a new policy field under
a new schema version.

## 19. Binding registry persistence

*In plain words:* Binding results are kept by run ID. This item decided where they are kept, and leaves open how long.

**Decided**: `BindingRegistry()` keeps run results in process (the default). `BindingRegistry(store)`
keeps them in the evidence store's scope, persistent for SQLite (store format 3), so a read-only
retrieval by run ID survives a restart and the once-per-run-ID rule holds across processes.
**Open**: retention — stored run results are never pruned.
