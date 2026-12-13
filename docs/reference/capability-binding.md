# Capability binding (DHR-BIND)

A binding joins five inputs and reports, for each grant, whether the pinned capability can be bound:

- the pinned capability: id, digest and protocol major;
- the resolved artifact;
- the Dhrithi bundle digest the runtime loaded;
- the runtime's supported operations;
- a per-run grant, which carries the effective scopes.

| Function | Request → result | CLI |
| --- | --- | --- |
| `bind_capability(request)` | `dhrithi.bind-request/1` → `dhrithi.bind-result/1` | `dhrithi bind FILE` (exit 0 all bound, 1 a rejection, 3 unresolved) |
| `BindingRegistry().bind(run_id, request)` / `.result(run_id)` / `.executions` | the same documents, under a run ID | (in-process only) |

```json
{"schema": "dhrithi.bind-request/1",
 "host": {"supported_protocol_majors": [1]},
 "pins": {"capability_id": "guide-retrieval", "capability_sha256": "<64 hex>", "protocol_major": 1,
          "bundle_sha256": "<bundle digest>"},
 "artifact": {"capability_id": "guide-retrieval", "capability_sha256": "<64 hex>", "protocol_major": 1,
              "operations": [{"operation_id": "read-section",
                              "requires_scopes": ["corpus.read", "feedback.read"], "mandatory": true}]},
 "runtime": {"deployment_id": "dep-b", "loaded_bundle_sha256": "<bundle digest>", "operations": ["read-section"]},
 "grants": [{"grant_id": "grant-a", "scopes": ["corpus.read", "feedback.read"]},
            {"grant_id": "grant-b", "scopes": ["corpus.read"]}]}
```

Every grant gets its own binding. A binding keeps all of its reasons, not just the first one:

| Reason code | Applies to | Meaning |
| --- | --- | --- |
| `capability_id_mismatch`, `capability_digest_mismatch` | every grant | The resolved artifact is not the pinned one |
| `unsupported_protocol_major` | every grant | The artifact advertises a protocol major the host does not support (carries `supported_majors`) |
| `protocol_major_mismatch` | every grant | The artifact's major differs from the pin |
| `bundle_digest_mismatch` | every grant | The runtime loaded a different bundle |
| `runtime_operation_unsupported` | every grant | A mandatory operation is not among the runtime's operations |
| `missing_scope` | one grant | A mandatory operation needs a scope this grant lacks (names `operation` and `scope`) |

The binding status is one of three values:

| Status | When |
| --- | --- |
| `unresolved` | `unsupported_protocol_major` is present: the binding cannot be interpreted. The other reasons are still listed. |
| `rejected` | Any other reason is present. |
| `bound` | No reason is present. |

An optional operation whose scope is missing is not bound, and does not reject the binding. It is
listed in `not_bound_operations`. A mandatory operation is never silently narrowed. Each binding
lists `requested_scopes`, `granted_scopes` and `effective_scopes` (requested ∩ granted).

Two grants for the same capability digest bind independently. If the second grant lacks one
mandatory scope, only the second binding is rejected, and the reason names the missing scope.

## Run-ID idempotence

`BindingRegistry` keeps results by run ID:

- **First `bind(run_id, request)`.** The binding executes and the result is stored.
- **Repeat with the same request.** The stored result comes back as `replayed`, with no second
  execution.
- **Repeat with a different request.** The stored result comes back as `run_id_conflict`.
- **`result(run_id)`.** This is read-only and never executes. It returns `None` for an unknown run.

Racing callers execute once.

The registry is in memory (the `ResultLedger` trait in the core, with an in-memory implementation),
so it ends with the process. It is deliberately not part of the persistent evidence store in this
release.

## What this does not do

Grants and runtime operations are declarations. Dhrithi does not discover or load plugins, and it
does not check that a runtime enforces what it declares.
