---
title: "Budget ledger"
description: "How reserve and settle keep a shared ceiling across workers: one transaction per decision, replay for retries, fencing epochs for replaced workers, and settlement for what actually happened."
---

# Budget ledger

This page explains why the budget ledger is built the way it is. The hands-on version is
[Evidence lesson 3](../evidence/03-two-workers-one-budget.md); the exact rules are in the
[reference](../reference/budget-ledger.md).

## The problem: counting across workers

A rule such as "at most 3 retrieval attempts per run" is easy to enforce in one process: keep a counter. It breaks
as soon as a run is shared:

- **Two workers race.** Both read "2 used", both decide one more is allowed, both send. The run makes 4 attempts.
- **A retry is counted twice.** A worker asks "may I?", the answer is lost, it asks again, and the counter goes up
  twice for one attempt.
- **A replaced worker comes back.** A worker stalls, its work is handed to another, then the first wakes up and
  spends budget nobody thinks it still has.
- **A timeout is forgotten.** The call timed out, so "it did not happen", but the other side may have received it.

The budget ledger solves each one with one mechanism.

## Reserve before dispatch

Instead of counting attempts after they happen, a worker **reserves** a slot before it sends anything. The ledger
lives in the evidence store, and each `reserve` call is decided in one transaction: `BEGIN IMMEDIATE` in SQLite,
one lock in memory. Inside that transaction the ledger reads `used`, compares `used + requested_increment` with
`limit_inclusive`, and either takes the slot or refuses. Two workers can never both see the last slot free.

The ceiling belongs to the **run** (`scope` `root_run`), not to a worker, so it holds however the run is divided.

## Retries: the action key

Every attempt has an **action key** that the worker chooses, such as `guide-17/retrieve/3`. The ledger remembers
each action key it has decided for a run, with the SHA-256 of the request (`request_sha256`). The fields that may
legitimately change when the same request is sent again (`trace_id`, `time`, `lease_id`, `epoch`, `worker_id`) are
left out of that digest.

- The same action key with the same request is a **`replay`**: the recorded decision comes back and nothing is
  reserved. A lost answer can be fetched again safely.
- The same action key with a different request is an **`identity_conflict`**: the name is taken by something else.

## Replaced workers: leases and fencing epochs

A worker works on a run under a **lease**. `grant_epoch(store, run, lease)` gives the lease its next **epoch**: 1,
then 2, and so on. The worker sends its epoch with every request. When a lease is handed to a replacement, the
replacement is granted the next epoch, and from then on any write that carries a lower epoch for that lease is
**`fenced`** (`stale_epoch`). This is the standard *fencing token* technique: the store, not the worker, decides who
is current.

The replay check comes **before** the fencing check. A stale worker can still read the answer to a request it made
in time; it cannot make a new one.

## Settlement: what actually happened

A reservation says an attempt *may* be sent. A **settlement** says what happened to it:

```mermaid
stateDiagram-v2
    [*] --> reserved: reserve (admitted)
    [*] --> rejected: reserve (rejected)
    reserved --> dispatched: dispatched
    reserved --> released: released, slot refunded
    dispatched --> settled: succeeded, failed or timeout
    settled --> settled: same terminal again = duplicate
```

The rules follow from one question: **could the attempt have had an effect?**

| Situation | Result | Why |
| --- | --- | --- |
| Released before dispatch | `recorded`, `refunded: true` | It was never sent, so the slot is given back. |
| Released after dispatch | `invalid_state`, `dispatched_attempt_is_consumed` | It was sent; it may have had an effect. |
| Timeout after dispatch | `recorded`, state `settled`, stays counted | A timed-out call may still have arrived. |
| A second, different terminal | `terminal_conflict`, the first kept | The first report is the evidence; a later contradiction is visible but changes nothing. |
| Terminal before dispatch | `invalid_state`, `not_dispatched` | Something cannot finish that was never sent. |
| Another lease reports | `fenced`, `lease_mismatch` | Only the reserving lease may settle. |

## Every decision is evidence

Each admission and each rejection is written, in the same transaction, as a `dhrithi.decision/1` event in the
evidence store, with decision ID `rsv-` and 32 hex digits derived from the tenant, deployment scope, run and action
key. `current` is the used count before the decision; `action` is `admit_before_dispatch` or
`reject_before_dispatch`. So the same store that enforced the ceiling can show, later, that it was enforced, and
coverage counts these events like any others. Every `reserve`, `observe` and `grant_epoch` call, refused ones
included, is also appended to the run's audit log (`budget_state(...).events`).

## Why two workers cannot overspend

Putting the pieces together, for one run and one rule:

1. Every slot is taken inside one transaction that reads and writes `used`: no two requests interleave.
2. A slot is taken only if `used + increment <= limit`: `used` never passes the limit.
3. A retried request is a replay: it never takes a second slot.
4. A replaced worker is fenced: it cannot take slots after its replacement starts.
5. The limit is fixed when the ledger opens; a request with another limit raises `budget_limit_mismatch`.
6. A tenant is pinned or unpinned in one store, never both, so two workers cannot open two ledgers for one run.
7. Only `released` before dispatch lowers `used`, and only for its own slot.

## What the ledger does not prove

The ledger proves the count is atomic inside the store. It does not prove that a runtime calls `reserve` before
every dispatch, or that it reports dispatches and outcomes truthfully. Only `reserved_attempts` can be reserved in
this release; `deadline_seconds`, `billable_tokens` and `destination_slots` are named and refused with
`unsupported_budget_unit`.

## Read next

- [Evidence lesson 3](../evidence/03-two-workers-one-budget.md)
- [A retrying agent that must not exceed its attempts](../applications/retrying-agent-attempts.md)
- [Budget ledger reference](../reference/budget-ledger.md)
