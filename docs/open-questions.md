# Open questions

Choices 0.1.0 had to make where the specification leaves room. Each states what Dhrithi does now and what would
change it. None of these changes a reason code; a different answer would add codes or fields.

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

<!-- --- signals (Stage B) --- -->
## Signals (Stage B)

**S1. Freshness of a window.** **Now**: only the end reading is judged against the freshness profile, because a
window's start reading is old by construction. **Open**: whether a profile should also bound the start reading.

**S2. Alert threshold boundary.** **Now**: a window breaches when `threshold <= burn_rate` (the threshold itself
fires). **Open**: whether policies need a strict form.

**S3. Experiment misses.** **Now**: `stop.max_misses` counts misses across all cohorts in execution order.
**Open**: whether the stop should be per cohort (for example treatment only).

**S4. Binding registry persistence.** **Now**: run-ID results are kept in memory behind the `ResultLedger`
trait. **Open**: whether they belong in the persistent evidence store.

**S5. Reset that ends above the start.** **Now**: without reset details, a counter that restarted and climbed
past its start value is indistinguishable from growth. **Open**: whether a process start time should be required.
<!-- --- end signals (Stage B) --- -->
