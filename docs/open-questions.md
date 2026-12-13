# Open questions

Choices 0.1.0 had to make where the specification leaves room. Each open question states what Dhrithi does now
and what would change it; the decided ones follow at the end. None of these changes a reason code; a different
answer would add codes or fields.

## 1. What counts as `observe_only`

**Now**: a claim is `observe_only` when its mode is `observe` and its only differences from the rule are `mode`
and/or `enforcement_point`. Observation of the same operation, unit and scope at any point is observational
evidence; it never counts toward preventive coverage. Any other mismatch makes the claim `unsupported`.
**Open**: whether an observation after export should count as observational at all.

## 2. Deployment in the store namespace, or a conflict

**Now**: a store is scoped to a tenant and optionally pinned to one deployment. Pinned, an event from another
deployment is rejected with `out_of_scope`. Unpinned, the namespace uses `*` for the deployment, so the same
`(producer, event_id)` arriving with a different `deployment_id` is a **conflict** (the bytes differ), not a
second event. **Open**: whether unpinned stores should namespace by deployment instead.

**Caution, same file**: a pinned handle and an unpinned handle of the same tenant use different
namespaces (`dep-1` and `*`), even on one SQLite file. Neither sees the other's decision events,
budget ledgers or binding results: the same event is `accepted` once through each, and two workers
that open the store differently each get their own ledger for a run, so a ceiling of 3 can admit 4.
Open every handle that shares evidence or a budget the same way (all pinned to the deployment, or all
unpinned). **Open**: whether to key the ledger by the request's deployment rather than the handle's
scope, or to refuse mixing the two modes for one tenant in one file.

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
reported in its slot. `record_event` takes text, so such a delivery never reaches the store there. **Open**:
whether the single-event path should also take bytes and log the same rejection.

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

## Decided in 0.1.0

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

**Decided**: a new file is created at format 1. The budget-ledger tables (format 2) and the binding-run
table (format 3) are added together by the first call that needs either — a budget-ledger call or the
first stored capability-binding result — inside that call's `BEGIN IMMEDIATE` transaction, never at
open and never on a read. A store that never uses them stays at format 1, which every 0.1.0 build opens.

## 18. Alert threshold boundary

**Decided**: inclusive. A window breaches when `threshold <= burn_rate`, so a burn rate equal to the
threshold fires; the result says so in `breach_rule`. A strict form would need a new policy field under
a new schema version.

## 19. Binding registry persistence

**Decided**: `BindingRegistry()` keeps run results in process (the default). `BindingRegistry(store)`
keeps them in the evidence store's scope, persistent for SQLite (store format 3), so a read-only
retrieval by run ID survives a restart and the once-per-run-ID rule holds across processes.
**Open**: retention — stored run results are never pruned.
