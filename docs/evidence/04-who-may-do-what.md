---
title: "Evidence 4. Who may do what"
description: "Check, before a run starts, that the tool an agent will call is the exact one you pinned, that the runtime supports it, and that each grant carries the scopes its mandatory operations need."
---

# Evidence 4. Who may do what

An agent calls tools: "read a section of the guide", "rate an answer". Before a run starts, three questions should
have a clear yes or no:

1. Is the tool the runtime resolved **the exact one we approved**, not a newer or different build?
2. Does the runtime **support** the operations it must perform?
3. Does this run's **grant** (its permissions) allow every operation it must perform?

**Capability binding** answers all three in one call and writes the answer down, per grant, with every reason.
Time: about 15 minutes.

## The words on this page

| Word | Meaning |
| --- | --- |
| **capability** | A tool or plugin the agent can call, described by an artifact: its ID, protocol version and operations. |
| **pin** | What you approved: the capability ID, the SHA-256 of its artifact, its protocol major version, and the Dhrithi bundle it goes with. |
| **operation** | One thing the capability does, such as `read-section`. It lists the **scopes** it requires and whether it is **mandatory**. |
| **scope** | A named permission, such as `corpus.read`. |
| **grant** | The scopes one run was given. A run may be checked against several grants. |
| **effective scopes** | The scopes the capability asks for that the grant also gives: requested ∩ granted. |

## In one picture

![One pinned capability, two grants. grant-a has corpus.read and feedback.read: bound, read-section bound, rate-answer not bound because it is optional and needs feedback.write. grant-b has only corpus.read: rejected with missing_scope feedback.read for the mandatory read-section](../assets/figures/ev-capability-binding.svg)

## The input

[`examples/evidence/data/bind-request.json`](../../examples/evidence/data/bind-request.json) is one
`dhrithi.bind-request/1` document. Synthetic values. It has five parts:

| Part | Holds | In the example |
| --- | --- | --- |
| `host` | The protocol majors this host understands. | `[1]` |
| `pins` | What you approved. | `guide-retrieval`, the artifact's SHA-256, protocol 1, the bundle digest |
| `artifact` | What the runtime actually resolved: ID, digest, protocol major and operations. | the same ID and digest; `read-section` (mandatory, needs `corpus.read` and `feedback.read`) and `rate-answer` (optional, needs `feedback.write`) |
| `runtime` | The deployment, the bundle it loaded, the operations it supports. | `guide-canary-01`, the same bundle, both operations |
| `grants` | One entry per grant to check. | `grant-a`: `corpus.read`, `feedback.read`; `grant-b`: `corpus.read` |

The pin's `capability_sha256` is the SHA-256 of the artifact's bytes, here
[`data/guide-retrieval.capability`](../../examples/evidence/data/guide-retrieval.capability). The example checks
that first with `dhrithi.artifact_digest("file", ...)`.

## Run it

<!-- example: evidence/capability_binding.py -->
```python
"""Capability binding: two grants for one pinned capability; one is bound, the other rejected for a missing scope.

Reads data/bind-request.json and data/guide-retrieval.capability (a synthetic capability artifact). The pin is
the SHA-256 of that artifact's bytes, so the example recomputes it first. Then it binds once per grant, and shows
that a run ID executes at most once.
"""

import json
from pathlib import Path

import dhrithi

request = json.loads(Path("data/bind-request.json").read_text(encoding="utf-8"))
artifact = Path("data/guide-retrieval.capability").read_bytes()

pin = request["pins"]["capability_sha256"]
print("pinned digest matches the artifact:", dhrithi.artifact_digest("file", artifact) == pin)
print("pinned:", request["pins"]["capability_id"], "protocol", request["pins"]["protocol_major"])
print()

result = dhrithi.bind_capability(request)
print("deployment:", result.deployment_id, "| supported majors:", list(result.supported_majors))
for b in result.bindings:
    print(f"{b.grant_id}: {b.status}")
    print("  requested_scopes:", list(b.requested_scopes))
    print("  granted_scopes:  ", list(b.granted_scopes))
    print("  effective_scopes:", list(b.effective_scopes))
    print("  bound_operations:", list(b.bound_operations))
    for r in b.reasons:
        print("  reason:", r.code, dict(sorted(r.detail.items())))
for raw in result.to_json()["bindings"]:
    for nb in raw["not_bound_operations"]:
        print(
            f"not bound under {raw['grant_id']}: {nb['operation']} (mandatory {nb['mandatory']},"
            f" missing {nb['missing_scopes']})"
        )
print()

# Run-ID idempotence: the first bind executes, a repeat returns the stored result.
registry = dhrithi.BindingRegistry()
print("bind run-17:", registry.bind("run-17", request).outcome)
print("bind run-17 again:", registry.bind("run-17", request).outcome)
changed = dict(request, grants=[{"grant_id": "grant-c", "scopes": ["corpus.read"]}])
print("bind run-17 with other grants:", registry.bind("run-17", changed).outcome)
print(
    "read run-17:", registry.result("run-17").outcome, "| read run-99:", registry.result("run-99")
)
print("executions:", registry.executions)
```

<!-- expected: evidence/capability_binding.py -->
```text
pinned digest matches the artifact: True
pinned: guide-retrieval protocol 1

deployment: guide-canary-01 | supported majors: [1]
grant-a: bound
  requested_scopes: ['corpus.read', 'feedback.read', 'feedback.write']
  granted_scopes:   ['corpus.read', 'feedback.read']
  effective_scopes: ['corpus.read', 'feedback.read']
  bound_operations: ['read-section']
grant-b: rejected
  requested_scopes: ['corpus.read', 'feedback.read', 'feedback.write']
  granted_scopes:   ['corpus.read']
  effective_scopes: ['corpus.read']
  bound_operations: []
  reason: missing_scope {'operation': 'read-section', 'scope': 'feedback.read'}
not bound under grant-a: rate-answer (mandatory False, missing ['feedback.write'])
not bound under grant-b: read-section (mandatory True, missing ['feedback.read'])
not bound under grant-b: rate-answer (mandatory False, missing ['feedback.write'])

bind run-17: executed
bind run-17 again: replayed
bind run-17 with other grants: run_id_conflict
read run-17: stored | read run-99: None
executions: 1
```

## What each line tells you

1. **`pinned digest matches the artifact: True`.** The artifact on disk is the one that was approved.
2. **`grant-a: bound`.** The capability asks for three scopes in all (`requested_scopes`); grant-a gives two
   (`granted_scopes`); the overlap is `effective_scopes`. The one mandatory operation, `read-section`, has
   everything it needs, so it is in `bound_operations` and the binding is `bound`.
3. **`grant-b: rejected`.** grant-b lacks `feedback.read`, which the mandatory `read-section` needs. The reason
   names both: `missing_scope {'operation': 'read-section', 'scope': 'feedback.read'}`. Dhrithi never silently
   drops a mandatory operation to make a binding fit.
4. **`not bound under grant-a: rate-answer (mandatory False ...)`.** `rate-answer` is optional and grant-a lacks
   `feedback.write`. The binding stays `bound`; the operation is listed as not bound, so the runtime knows not to
   offer it.
5. **The two grants are independent.** One grant being rejected does not affect the other: they share a
   capability digest, but each gets its own binding and its own reasons.

## The three statuses and all the reasons

| Status | When |
| --- | --- |
| `bound` | No reason at all. |
| `rejected` | At least one reason, and none of them is `unsupported_protocol_major`. |
| `unresolved` | `unsupported_protocol_major` is present: the host cannot even read this protocol, so nothing else can be trusted. The other reasons are still listed. |

| Reason | Applies to | Meaning |
| --- | --- | --- |
| `capability_id_mismatch` | every grant | The runtime resolved a different capability ID. |
| `capability_digest_mismatch` | every grant | The artifact's bytes are not the approved ones. |
| `unsupported_protocol_major` | every grant | The artifact's protocol major is not in `host.supported_protocol_majors`. |
| `protocol_major_mismatch` | every grant | The artifact's major differs from the pin. |
| `bundle_digest_mismatch` | every grant | The runtime loaded a different Dhrithi bundle than the pin names. |
| `runtime_operation_unsupported` | every grant | A mandatory operation is not in the runtime's list. |
| `missing_scope` | one grant | A mandatory operation needs a scope this grant lacks. |

A binding lists all of its reasons, not just the first. When the artifact advertised protocol major 2 instead of 1,
a run of the same request gave `unresolved` with two reasons: `unsupported_protocol_major` and
`protocol_major_mismatch`.

## Binding once per run

The example's last block uses a `BindingRegistry`, which keeps results by run ID:

| Call | Outcome | Meaning |
| --- | --- | --- |
| `bind("run-17", request)` the first time | `executed` | The binding ran and the result was stored. |
| the same again | `replayed` | The stored result came back; nothing ran again. |
| `run-17` with other grants | `run_id_conflict` | The run ID is taken by a different request; the stored result comes back unchanged. |
| `result("run-17")` | `stored` | Read only; never runs a binding. `result("run-99")` is `None`. |

`executions: 1` confirms the binding ran once in all. `BindingRegistry()` keeps results in this process;
`BindingRegistry(store)` keeps them in an evidence store (on SQLite, across restarts and processes).

## On the command line

<!-- console: evidence -->
```console
$ dhrithi bind data/bind-request.json > out.json; echo "exit $?"
exit 1
$ grep -E '"(grant_id|status)"' out.json
      "grant_id": "grant-a",
      "status": "bound"
      "grant_id": "grant-b",
      "status": "rejected"
```

`dhrithi bind` exits `0` when every grant is bound, `1` when any is rejected, and `3` when any is unresolved.

## Common mistakes

- **Pinning an ID without a digest.** Two builds with the same ID are different code. The digest is what makes the
  pin exact.
- **Marking every operation optional.** Then nothing is ever rejected, and a run may silently lose the operation it
  needed. Mark what the run cannot do without as mandatory.
- **Reading a binding as enforcement.** Grants and runtime operations are declarations. Dhrithi checks them
  against each other; it does not check that the runtime obeys them.

## What you learned

- A binding checks the pin, the protocol, the bundle, the runtime's operations and each grant's scopes, and keeps
  every reason.
- `bound`, `rejected` or `unresolved`, per grant; optional operations can be left out, mandatory ones cannot.
- A `BindingRegistry` runs a binding at most once per run ID.

**Next:** [5. Watching a number over time](05-watching-a-number.md). The design is in
[Capability binding](../concepts/capability-binding.md) and the exact rules in the
[reference](../reference/capability-binding.md).
