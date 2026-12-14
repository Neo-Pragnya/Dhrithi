---
title: "Capability binding"
description: "Why a run's tools are checked against an exact pin, the host's protocol, the loaded bundle, the runtime's operations and each grant's scopes, and why every reason is kept."
---

# Capability binding

This page explains the design of capability binding. The hands-on version is
[Evidence lesson 4](../evidence/04-who-may-do-what.md); the exact rules are in the
[reference](../reference/capability-binding.md).

## The problem

An agent's tools change independently of the agent. A plugin is updated, a runtime is rebuilt with fewer
operations, a run is started with narrower permissions than the one before. Each change can make a run do less than
it should, or something other than what was approved, and none of them shows up until the run fails, or worse,
quietly succeeds at the wrong thing.

Capability binding moves that question to the start of the run and answers it from declarations: **given what was
approved, what the runtime resolved and what this run was granted, can the capability be used, and if not, exactly
why not?**

## Five inputs, one join

```mermaid
flowchart LR
    P[pins<br/>id, digest, protocol, bundle] --> J{bind}
    A[artifact<br/>id, digest, protocol, operations] --> J
    H[host<br/>supported protocol majors] --> J
    R[runtime<br/>deployment, loaded bundle, operations] --> J
    G[grants<br/>scopes per grant] --> J
    J --> B1[binding per grant:<br/>bound / rejected / unresolved<br/>with every reason]
```

| Input | Answers |
| --- | --- |
| `pins` | What was approved: capability ID, SHA-256 of the artifact, protocol major, Dhrithi bundle digest. |
| `artifact` | What the runtime actually resolved, and the operations it offers with the scopes each requires. |
| `host` | Which protocol majors this host can interpret. |
| `runtime` | Which bundle the runtime loaded and which operations it supports. |
| `grants` | The scopes each grant gives. |

## Why a digest and not a version

A version number is a claim made by whoever published the artifact; two builds can carry the same one. The SHA-256
of the artifact's bytes is a fact anyone can recompute. Pinning the digest means "this exact build", and a different
build is `capability_digest_mismatch` however it is labelled.

## Why `unresolved` is separate from `rejected`

If the artifact speaks a protocol major the host does not support, the host cannot interpret anything else the
artifact says: its operations, its scopes, its claims. Reporting "rejected for a missing scope" would suggest the
rest was understood. So `unsupported_protocol_major` makes the binding `unresolved`. The other reasons are still
listed, for diagnosis, but none of them is trusted as an answer.

## Why every reason is kept

A binding that reports only the first problem sends people round in circles: fix one, run again, find the next.
Dhrithi evaluates every check and keeps every reason, each with its detail (`missing_scope` names the operation and
the scope). The run-wide reasons apply to every grant; `missing_scope` applies to one.

## Mandatory and optional operations

Each operation in the artifact is marked `mandatory` or not.

- A **mandatory** operation the grant cannot perform rejects the binding. It is never silently narrowed away: a run
  that needs `read-section` and cannot have it should not start.
- An **optional** operation the grant cannot perform is listed in `not_bound_operations`, and the binding stays
  `bound`. The runtime knows not to offer it.

`effective_scopes` is the intersection of what the capability requests (the union of its operations' scopes) and
what the grant gives. Two grants for one capability bind independently: one being rejected says nothing about the
other.

## Once per run

`BindingRegistry` stores a binding result by run ID. The first call executes; a repeat with the same request returns
the stored result (`replayed`); a repeat with a different request returns the stored result marked
`run_id_conflict`; `result(run_id)` only reads. With an evidence store behind it (`BindingRegistry(store)`) the rule
holds across threads and processes, in the `binding_runs` table, keyed by tenant, deployment scope and run ID. A run
therefore has exactly one answer to "what was bound", even if the question is asked many times.

## What binding does not do

Grants and runtime operations are declarations. Dhrithi does not discover or load plugins, and it does not check
that a runtime enforces what it declared. A binding is the record of what was agreed before the run; it is evidence
to compare later behaviour with, not a sandbox.

## Read next

- [Evidence lesson 4](../evidence/04-who-may-do-what.md)
- [Capability binding reference](../reference/capability-binding.md)
