# Open questions

Choices 0.1.0 had to make where the specification leaves room. Each open question states what Dhrithi does now
and what would change it; the decided ones follow at the end. None of the open ones changes a reason code; a
different answer would add codes or fields. Deciding §2 added `store_scope_mode_mismatch`.

## 1. What counts as `observe_only`

**Now**: a claim is `observe_only` when its mode is `observe` and its only differences from the rule are `mode`
and/or `enforcement_point`. Observation of the same operation, unit and scope at any point is observational
evidence; it never counts toward preventive coverage. Any other mismatch makes the claim `unsupported`.
**Open**: whether an observation after export should count as observational at all.

## 3. A receipt that claims a rule the bundle does not have

**Now**: coverage reports an `unknown_rule_claimed` reason and the status is `insufficient_coverage`, even if
every bundle rule is covered. **Open**: whether this should be a separate status, or ignored.

## 4. Advisory values in verdict input

**Now**: an advisory value must be an exact non-negative decimal **string** (`"0.97"`), because the profile has no
floats. Values are carried through unchanged and never read. **Open**: whether negative scores are needed.

## 5. A decision whose action contradicts its own numbers

**Now**: a decision that says `admit_before_dispatch` while `current + requested_increment > limit_inclusive`
(or the reverse) is rejected at validation with `action_contradicts_limit` and logged; it never reaches the
store. **Open**: whether such an event should instead be stored and flagged, since it is evidence of a faulty
runtime.

## 6. `str` in the Python API

**Now**: functions that take a *record* (`validate`, `compile_contract`, `assess_coverage`, `record_event`) treat a
`str` as JSON text and `bytes` as UTF-8 JSON text. `canonical_bytes` and `content_digest` take a *Python value*,
so a `str` there is a JSON string; pass JSON text to them as `bytes`. Property testing found the ambiguity;
this split removed it. **Open**: whether to add explicit `*_text` variants instead.

## 7. `requested_increment` minimum

**Now**: the decision schema and `evaluate_admission` require an increment of at least 1; a zero-cost action is
not an admission question. **Open**: whether zero should be allowed for observation-only events.

## 8. Comparison operators

**Now**: only `<=` and `<` are compiled; `< n` becomes inclusive `n - 1`, and `< 0` is `unsatisfiable_bound`.
Upper bounds only. **Open**: lower bounds and equality, which the v1 contract profile cannot express.

## 9. Non-UTF-8 deliveries in a batch import

**Now**: `record_events` takes bytes, so a delivery that is not UTF-8 is logged as an `invalid_json` rejection and
reported in its slot. `record_event` also accepts bytes, but decodes them before the native call, so such a
delivery raises `invalid_json` there and no rejection is logged. **Open**: whether the single-event path should
log the same rejection.

## 10. Replay before fencing

**Now**: a retransmission whose action key was already decided gets its recorded decision back (`replay`) even when
its epoch has since been fenced, because replay changes nothing. New reservations and settlements from a stale
epoch are refused. **Open**: whether a fenced worker should be refused reads too.

## 11. Budget units beyond reserved attempts

**Now**: `deadline_seconds`, `billable_tokens` and `destination_slots` are typed and refused with
`unsupported_budget_unit`. **Open**: their settlement rules (a token budget settles the measured amount, not the
reservation; a deadline is not consumed by a count).

## 12. Evidence manifest scope

**Now**: the verifier joins a decision to a receipt by deployment and bundle digest, and does not check signatures,
request time or redaction. **Open**: a `disposition` field for redacted artifacts, and time-windowed receipts for
rolling deployments.

## 13. Freshness of a window

**Now**: only the end reading is judged against the freshness profile, because a
window's start reading is old by construction. **Open**: whether a profile should also bound the start reading.

## 14. Experiment misses

**Now**: `stop.max_misses` counts misses across all cohorts in execution order.
**Open**: whether the stop should be per cohort (for example treatment only).

## 15. Reset that ends above the start

**Now**: without reset details, a counter that restarted and climbed
past its start value is indistinguishable from growth. **Open**: whether a process start time should be required.

## 20. Release and subject in the verifier's receipt join

**Now**: `verify` joins a receipt to a bundle by the receipt's `bundle_sha256` alone, and a decision to a receipt
by `deployment_id` and that digest. It does not compare a receipt's or a decision's `release_id` or `subject`
with the bundle the digest resolves to. `assess_coverage` does compare them and reports `identity_mismatch`.
Smallest diverging input: the wire bundle (release `guide-r7`) and the wire receipt with only `release_id`
changed to `guide-r8`, in one manifest. `verify` reports `verified` with no findings; `assess_coverage` of the
same pair reports `identity_mismatch`. The same holds for a changed `subject`. None of the DHR-PROVENANCE
acceptance cases covers this input. **Open**: whether `verify` should also check identity, and with
which code. `receipt_bundle_mismatch` today means "the named digest is absent and a bundle of the same subject
and release has another digest", so a new code may fit better.

## Decided in 0.1.0

## 2. Deployment in the store namespace, or a conflict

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

**Decided**: the core refuses what the shipped schemas refuse. Reading a regression case, it checks
the closed shape of `lineage` (incident IDs, unique; run, release, bundle digest) and that
`dropped_fields`, when present, is an array of strings. Reading an oracle book, it checks every
entry, not only the one the review matches, and also the rules a schema cannot state: one entry per
input digest and layer, revisions numbered 1..n in order, each `oracle_id` naming its entry's layer
and revision, each oracle's layer equal to its entry's, and each `oracle_sha256` the content digest
of its oracle. Every case and book the core writes passes these checks; a hand-edited one that
breaks them is refused with the issue's path.

## 17. When the SQLite store moves to a newer format

**Decided**: a new file is created at format 1. Formats 2 (budget-ledger tables), 3 (the binding-run
table) and 4 (`dhrithi_scope_modes`, the tenant's scope mode, see §2) are added together by the first
write of any kind — a decision import or rejection, a budget-ledger change or a stored capability-binding
result — inside that write's `BEGIN IMMEDIATE` transaction, never at open and never on a read. A file
that was only opened stays at format 1.

## 18. Alert threshold boundary

**Decided**: inclusive. A window breaches when `threshold <= burn_rate`, so a burn rate equal to the
threshold fires; the result says so in `breach_rule`. A strict form would need a new policy field under
a new schema version.

## 19. Binding registry persistence

**Decided**: `BindingRegistry()` keeps run results in process (the default). `BindingRegistry(store)`
keeps them in the evidence store's scope, persistent for SQLite (store format 3), so a read-only
retrieval by run ID survives a restart and the once-per-run-ID rule holds across processes.
**Open**: retention — stored run results are never pruned.
