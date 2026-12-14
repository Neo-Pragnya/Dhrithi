---
title: "Evidence store and redelivery"
description: "Why messages arrive more than once, what counts as the same event, how a duplicate differs from a conflict, how tenants and pinned handles divide a store, and what the SQLite file holds."
---

# Evidence store and redelivery

This page explains the design behind the evidence store: what problem it solves, the rules it follows, and why
those rules and not others. The hands-on version is [Evidence lessons 1 and 2](../evidence/01-the-same-message-twice.md);
the exact table layout is in [Architecture](architecture.md).

## The problem: at-least-once delivery

Between a runtime that makes decisions and the place that keeps them there is usually a queue, a log shipper or an
HTTP retry loop. All of them make the same trade: **a message is never lost, but it may arrive more than once**.
This is called *at-least-once delivery*. If the receiver loses its acknowledgement, crashes after storing but before
answering, or a sender times out and retries, the same message comes again.

If every arrival were stored, a decision made once would be counted twice, and "the rule was exercised 4 times"
would really mean 3. If a second arrival were silently ignored, a sender that reused an ID for a *different*
decision would go unnoticed. The evidence store does neither.

## What "the same event" means

Every decision event carries a `producer` (who made it) and an `event_id` (the producer's name for it). Together
they are the **key**: the producer promises never to use one `event_id` for two different decisions.

The key is looked up inside a **namespace**:

| Part | Where it comes from | Why it is part of the namespace |
| --- | --- | --- |
| `tenant` | The store handle | Two tenants may use the same producer and IDs without colliding. |
| `deployment_scope` | `*` for an unpinned handle, the deployment ID for a pinned one | A pinned collector has its own key space. |
| `schema_major` | The event's schema (`dhrithi.decision/1` → 1) | A future major version has its own key space. |

"The same content" is decided on the **canonical bytes**: the event is rewritten in one fixed form (sorted keys, no
spaces, a fixed number format) and its SHA-256, `payload_sha256`, is compared. Re-indenting a JSON file, or
reordering its keys, does not change it. Changing any value does.

## Three outcomes

```mermaid
flowchart TD
    A[Delivery arrives] --> B{Valid event,<br/>in scope,<br/>joins the bundle?}
    B -- no --> R[rejected: logged with code<br/>and raw_sha256, not stored]
    B -- yes --> C{Key already<br/>in namespace?}
    C -- no --> ACC[accepted: stored,<br/>gets the next sequence]
    C -- yes --> D{Same<br/>payload_sha256?}
    D -- yes --> DUP[duplicate: nothing changes]
    D -- no --> CON[conflict: recorded beside the<br/>original, the original stays]
```

| Outcome | What happened | What changes | What to do |
| --- | --- | --- | --- |
| `accepted` | First arrival of this key. | A new row with the next `sequence`. | Nothing. |
| `duplicate` | A redelivery: same key, same canonical bytes. | Nothing. | Nothing: this is normal. |
| `conflict` | Same key, different content. | A conflict row with both digests and the new payload. The first event is kept as it was. | Investigate: the producer broke its promise, or something changed the event on the way. |

A conflict never replaces the original. The first version stays the evidence; the second is kept beside it so that
nobody has to take the receiver's word for what arrived.

A delivery that fails before classification (unreadable JSON, a duplicate key inside the JSON, an invalid decision,
an event from the wrong deployment, an event that does not join the bundle it names) is **rejected**: the error is
raised to the caller, and a row in `import_rejections` keeps the code, the producer and event ID when readable, and
`raw_sha256`, the SHA-256 of the bytes as they arrived. The payload itself is never kept, because a rejected
delivery may hold anything.

## Why a sequence number

Each accepted event gets a `sequence`, counted per store file. It gives a total order of what the store accepted,
independent of the times written inside the events, which come from many clocks. A duplicate returns the
original's sequence; a conflict names it as `original_sequence`.

## Tenants and pinned handles

A store handle is opened for one **tenant**. Tenants share nothing but the file.

A handle may also be **pinned** to one deployment. A pinned handle refuses events from any other deployment with
`out_of_scope`, and keeps its own namespace. An unpinned handle accepts every deployment of the tenant into one
shared namespace (`deployment_scope` `*`).

One tenant is used **either** pinned **or** unpinned in one store, never both. The mode is recorded at the tenant's
first write, in `dhrithi_scope_modes`, and a handle of the other mode is refused with
`store_scope_mode_mismatch`. The reason: the same event imported once through a pinned handle and once through an
unpinned one would land in two namespaces and be `accepted` twice. The same split would give two workers two budget
ledgers for one run (see [Budget ledger](budget-ledger.md)). Different tenants choose independently, and any number
of pinned deployments of one tenant can share a file.

## In memory or on disk

`EvidenceStore.memory(tenant, deployment_id=None)` and `EvidenceStore.open(path, tenant, deployment_id=None)` give
the same behaviour; the same test suite runs against both. The memory store decides under one lock; the SQLite store
decides inside one `BEGIN IMMEDIATE` transaction, so the write lock is held before the key is read, and a unique
index on the key is a second line of defence. The test suite runs 16 threads × 5 rounds and 8 separate processes
against one file.

| `durability` | SQLite setting | On power failure |
| --- | --- | --- |
| `"full"` (default) | `synchronous=FULL` | An `accepted` answer is on disk. |
| `"normal"` | `synchronous=NORMAL` in WAL mode | The last commits may be lost; the file is never corrupted. |

## The SQLite format

The file is an ordinary SQLite database, marked `format = dhrithi.store` in `dhrithi_meta`. A new file is created at
format version 1; the first write of any kind applies migrations 2 (budget ledger tables), 3 (`binding_runs`) and 4
(`dhrithi_scope_modes`) inside that write's own transaction, so a file is never half-migrated. A file whose format is
newer than the installed Dhrithi understands is refused with `store_format_unsupported`. Read the file with any
SQLite tool; write it only through Dhrithi, since the rules above live in its transactions.

## What the store does not do

- It does not **authenticate** producers. A producer that lies about its events is recorded faithfully.
- It does not **deduplicate by content across keys**. Two different event IDs with identical content are two events.
- It is not a **message queue**. It keeps evidence; delivering it is the job of whatever sends it.

## Read next

- [Evidence lesson 1](../evidence/01-the-same-message-twice.md) and [lesson 2](../evidence/02-first-evidence-store.md)
- [Batch API](../reference/batch-api.md): importing many deliveries in one transaction
- [Open questions](../open-questions.md): decisions still to make about the store
