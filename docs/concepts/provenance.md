---
title: "Provenance"
description: "How a manifest and an offline verifier answer which bundle a deployment ran and whether the evidence is complete and consistent, and why links and outside paths are refused."
---

# Provenance

This page explains the design of the evidence manifest and the offline verifier. The hands-on version is
[Evidence lesson 8](../evidence/08-a-folder-for-an-auditor.md); the exact rules are in the
[reference](../reference/provenance.md).

## The question

"Which rules was this deployment running when it made that decision, and can you prove it?" The proof has to work
later, for someone else, on a machine that is not yours, without network access and without trusting whoever
assembled it. Dhrithi's answer is a folder of records and a **manifest** that lists each one with its SHA-256, and a
verifier that checks both the bytes and the links between records.

## The manifest

| Field | Meaning |
| --- | --- |
| `manifest_id` | A name for the folder's contents. |
| `artifacts[].name` | Unique within the manifest. |
| `artifacts[].kind` | `contract_bundle`, `capability_receipt`, `decision_event` or `file`. |
| `artifacts[].path` | Relative to the manifest's directory, forward slashes, no `.` or `..`. |
| `artifacts[].sha256` | The digest. |
| `artifacts[].required` | Whether its absence is missing evidence. |
| `artifacts[].depends_on` | Other artifacts by name, with the digest this one was built or tested against. |

**Two kinds of digest.** A JSON record is identified by the SHA-256 of its **canonical bytes**, the same digest a
receipt uses to name a bundle; re-indenting it does not change it. A plain `file` is identified by its **raw bytes**,
because Dhrithi cannot know what formatting means in it.

## What `verify` checks

```mermaid
flowchart LR
    D[decision<br/>deployment, bundle digest, rule] -->|same deployment and digest| R[receipt]
    R -->|bundle_sha256| B[bundle]
    B -->|rule_id| RU[rule]
    RU -->|replay current + increment| A{same action<br/>as recorded?}
```

1. **Digests.** Each artifact's digest is recomputed and compared with the manifest.
2. **Receipt to bundle.** A receipt's `bundle_sha256` must resolve to a bundle in the folder, and the receipt's
   `subject` and `release_id` must be that bundle's (`identity_mismatch` otherwise, from 0.1.2).
3. **Decision to its own deployment.** A decision joins to the receipt with the same `deployment_id` and the same
   bundle digest, then to that bundle and its rule, and must replay to the action recorded. Its `subject` and
   `release_id` must be the bundle's too. Request time plays no part, so an old deployment's decision uploaded
   after a new release is judged by the old rule.
4. **Dependencies.** Each `depends_on` digest must equal the digest of the artifact found.

## Four outcomes, never merged

| Status | Means | Calls for |
| --- | --- | --- |
| `verified` | Every digest matches and every join holds. | Nothing. |
| `missing_evidence` | Something required is absent. | Repairing the archive. |
| `invalid_evidence` | Something cannot be read strictly or is not a valid record of its kind. | Replacing the artifact. |
| `integrity_conflict` | What is present contradicts itself. | An investigation. |

The overall status is the worst found. A missing file and a contradiction are never reported as one "failed",
because the response to each is different: one is a filing problem, the other may be tampering or a broken release.

## Why links and outside paths are refused

A manifest is an instruction to read files. If it could name any path, a folder received from someone else could
make the verifier read `/etc/passwd`, a private key, or a device, and report on it as if it were evidence. So:

- **In the manifest**, a path must be relative and stay inside the directory: no `..`, no absolute path, no drive
  letter, no backslash, no empty component. Anything else is `unsafe_path`, before any file is touched.
- **On disk**, each path is resolved through symbolic links and must still name a regular file inside the manifest's
  directory. A link that leads outside, a named pipe or a device is `artifact_unreadable` and is never opened.
- **When writing the manifest** (from 0.1.1), `build_manifest` reads files by the same rule: a path that resolves
  outside the root through a link, a named pipe or a device is refused with `invalid_request`, and the outside file
  is never opened. A link that stays inside the root is digested as the file it points to, as `verify` does.

What that looks like, from
[`examples/evidence/manifest_refuses_outside.py`](../../examples/evidence/manifest_refuses_outside.py):

<!-- expected: evidence/manifest_refuses_outside.py -->
```text
reports/gate.txt: digested, sha256 28c84a0f880f…
reports/same-gate.txt: digested, sha256 28c84a0f880f…
reports/link.txt: refused, invalid_request
  cannot read "reports/link.txt": the path resolves outside the evidence directory
reports/pipe: refused, invalid_request
  cannot read "reports/pipe": not a regular file
verify, path reports/link.txt: invalid_evidence ['artifact_unreadable']
```

A **hard link** is a regular file, so a hard link inside the directory to a file stored elsewhere cannot be detected
and is read like any other file.

The verifier also bounds its reading: a `file` is hashed 64 KiB at a time; a JSON artifact larger than the 1 MiB
record bound is refused from its size (`input_too_large`) without being read, and reported as
`artifact_unreadable`, so the artifact is `invalid_evidence`.

So a large log or trace costs the same memory as a small one. From
[`examples/evidence/verify_large_file.py`](../../examples/evidence/verify_large_file.py), a 3 MiB file:

<!-- expected: evidence/verify_large_file.py -->
```text
file size: 3145728 bytes (48 chunks of 64 KiB)
manifest sha256: f6dd7fec8584ad00219a447071c1fa368a1caee4d9c146083d233713ddccd2c0
hashlib sha256:  f6dd7fec8584ad00219a447071c1fa368a1caee4d9c146083d233713ddccd2c0
verify: verified []
last byte changed: integrity_conflict ['digest_mismatch']
decision_event of 3145729 bytes: refused, input_too_large
  document is 3145729 bytes; the bound is 1048576
```

## Release diffs

A provenance question often has a second part: "what changed between these two releases?" `semantic_diff` compares
two bundles rule by rule. Limit, source, subject and release changes are `revised`; a change of meaning (operation,
scope, unit, enforcement point, mode) or a removed rule is `migration_required` unless a migration record for exactly
those two bundle digests declares it, which makes it `migrated`. The migration proves the change was declared, not
that it was right.

## What the verifier does not do

- It does not **authenticate**. A receipt is the runtime's claim of what it loaded. The verifier checks that the
  claims fit together; sign the folder if you need to know who made it.
- It does not judge coverage: it checks that each receipt and decision names a bundle of its own subject and
  release (`identity_mismatch` otherwise, from 0.1.2), not whether the receipt covers the bundle's rules. Run
  coverage for that; the [audit hand-over](../applications/audit-handover.md) page shows both.

## Read next

- [Evidence lesson 8](../evidence/08-a-folder-for-an-auditor.md)
- [An audit hand-over across a release change](../applications/audit-handover.md)
- [Provenance reference](../reference/provenance.md)
