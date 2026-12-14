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
