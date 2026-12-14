# Evidence manifest and offline verifier

> **In plain words.** Put a release's records in one folder with a manifest of their SHA-256 digests. `dhrithi verify`
> then checks, offline, that every file is the one listed and that the records fit together, and answers
> `verified`, `missing_evidence`, `invalid_evidence` or `integrity_conflict`. See [Provenance](../concepts/provenance.md)
> and [Evidence lesson 8](../evidence/08-a-folder-for-an-auditor.md).

Which bundle did a deployment instance actually run, and is the evidence for it complete and consistent?
`dhrithi verify` answers that from one manifest and the files it names. It uses no network and no other paths.
It covers DHR-PROVENANCE AC01–AC04 and INT-RELEASE AC03–AC04.

## The manifest: `dhrithi.manifest/1`

```json
{
  "schema": "dhrithi.manifest/1",
  "manifest_id": "evidence-r8",
  "artifacts": [
    {"name": "bundle-a", "kind": "contract_bundle", "path": "bundles/a.json", "sha256": "259b…1ae7", "required": true},
    {"name": "receipt-a", "kind": "capability_receipt", "path": "receipts/a.json", "sha256": "…", "required": true},
    {"name": "gate-report", "kind": "file", "path": "reports/gate.txt", "sha256": "…", "required": true,
     "depends_on": [{"name": "bundle-a", "sha256": "259b…1ae7"}]}
  ]
}
```

- **kind** is `contract_bundle`, `capability_receipt`, `decision_event` or `file`.
  - A JSON kind is identified by the SHA-256 of its canonical bytes. This is the digest a receipt's
    `bundle_sha256` uses.
  - A `file` is identified by the SHA-256 of its raw bytes.
- **path** must stay inside the manifest's directory: relative, forward slashes, no `.`, `..`, empty component,
  drive letter or backslash. Anything else is `unsafe_path`.
- **name** must be unique; a repeat is `duplicate_artifact`.
- **depends_on** names other artifacts and the digest this artifact was built or tested against.

The manifest is read by the strict reader. A duplicate key anywhere in it is `duplicate_key`.

`build_manifest(root, manifest_id, [ArtifactSpec(...)])` digests the files as they are now and returns a manifest.
From 0.1.1 it reads each file the way `verify` does (see the end of this page): a path that resolves outside `root`
through a link, a named pipe or a device raises `ValidationError` `invalid_request` and the outside file is never
opened; a link that stays inside `root` is digested as the file it points to; a `file` artifact is hashed 64 KiB at a
time; a JSON artifact over 1 MiB is `input_too_large` from its size. Digests of valid inputs are unchanged.
`artifact_digest(kind, data)` gives one digest.

[`examples/evidence/manifest_refuses_outside.py`](../../examples/evidence/manifest_refuses_outside.py) builds a
manifest for a plain file, a link that stays inside the folder, a link that leads outside it and a named pipe, then
verifies the outside link (macOS and Linux; it needs symbolic links and named pipes). It prints:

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

## Outcomes

Each artifact and each join gets one of four outcomes. The overall status is the worst:

| Status | Meaning | What to do |
| --- | --- | --- |
| `verified` | Bytes match and every join holds | — |
| `missing_evidence` | A required artifact is absent, or a receipt or bundle a join needs is absent. The finding's `expected` names it | Repair the archive |
| `invalid_evidence` | An artifact cannot be read under the strict profile, or is not a valid v1 record of its kind | Replace the artifact |
| `integrity_conflict` | Present evidence contradicts itself | Investigate |

Missing evidence and an integrity conflict are never merged into one failure.

| Finding code | Status | Raised when |
| --- | --- | --- |
| `artifact_missing` | missing | A required file is absent. `expected` is `{name, kind, path, sha256}` (DHR-PROVENANCE-AC03) |
| `artifact_unreadable` | invalid | The strict reader refused the bytes, for example for a duplicate key. No digest is computed, and `actual.sha256` is null (DHR-PROVENANCE-AC04) |
| `artifact_invalid` | invalid | Readable, but not a valid record of its kind |
| `digest_mismatch` | conflict | The file's digest differs from the manifest's |
| `bundle_missing` | missing | A receipt names a bundle digest, and no bundle of that release is present |
| `receipt_bundle_mismatch` | conflict | No bundle present has the digest a receipt names, but a bundle of the receipt's subject and release is present with another digest. This happens when a rule changed and the receipt kept the old SHA-256 (DHR-PROVENANCE-AC02) |
| `identity_mismatch` | conflict | A receipt's or a decision's `subject` or `release_id` differs from that of the bundle its `bundle_sha256` resolves to. One finding per differing field, subject first. `expected` is `{kind: "contract_bundle", name, sha256, field, value}` (the bundle's value) and `actual` is `{field, value}` (the receipt's or decision's). From 0.1.2; it is the same check `assess_coverage` makes, with the same code |
| `receipt_missing` | missing | No receipt of the decision's own deployment names the decision's bundle digest |
| `decision_rule_mismatch` | conflict | The decision's limit, unit, scope, operation or point differs from the bound rule |
| `decision_replay_mismatch` | conflict | Replaying the bound rule gives another action than the one recorded |
| `dependency_missing` | missing | A `depends_on` artifact is absent |
| `dependency_mismatch` | conflict | A `depends_on` digest differs from the artifact found. The finding names the dependency, the expected digest and the actual digest (INT-RELEASE-AC04) |

Worked results on a copy of [`examples/evidence/audit/`](../../examples/evidence/audit/), from
[`examples/evidence/provenance_verify.py`](../../examples/evidence/provenance_verify.py):

| Change to the folder | `status` | Finding codes |
| --- | --- | --- |
| none | `verified` | none |
| the receipt re-indented | `verified` | none |
| one line of the text report changed | `integrity_conflict` | `digest_mismatch` |
| the receipt deleted | `missing_evidence` | `artifact_missing`, `receipt_missing` |
| the report replaced by a symbolic link to a file outside the folder | `invalid_evidence` | `artifact_unreadable` |
| a manifest entry `../outside.txt` | refused by `build_manifest` | `unsafe_path` |

## Joins

1. **Receipt to bundle.** The receipt's `bundle_sha256` must resolve to a bundle in the manifest, matched by the
   digest of the bundle's bytes. The receipt's `subject` and `release_id` must then equal that bundle's: a receipt
   for release guide-r8 that names the guide-r7 bundle's digest is an `identity_mismatch` integrity conflict on
   `release_id`, as `assess_coverage` reports for the same pair. Before 0.1.2 the join was by digest only and that
   receipt verified ([open question 20](../open-questions.md#20-verify-checks-release-and-subject), decided).
2. **Decision to its own deployment.** A decision joins to the receipt with the same `deployment_id` *and* the same
   `bundle_sha256`, then to that bundle, then to the rule with its `rule_id`. Its `subject` and `release_id` must
   equal the bundle's (`identity_mismatch` otherwise, and the join's status is `integrity_conflict`; the replay is
   still reported). It must replay under that rule.

   An old deployment's trace uploaded after a new release went live is therefore judged by the old rule. Take
   release A at limit 3 and release B at limit 2: the third attempt is admissible under A only. The verifier
   finds A's bundle through instance A's receipt and replays limit 3 (DHR-PROVENANCE-AC01). Each join appears in
   the report's `joins` with the receipt, bundle digest, limit and replayed action.
3. **Dependencies.** Each `depends_on` digest must equal the digest of the artifact found.

The verifier does not authenticate anything. A receipt is the runtime's claim. Joins use `deployment_id` and the
bundle digest, not request time.

## Semantic release diff

`semantic_diff(old_bundle, new_bundle, migration=None)` compares two bundles rule by rule. Both are read
structurally, so a value v1 cannot express (a `worker` scope, say) is still compared. Each side's v1 issues are
reported separately.

| Status | When |
| --- | --- |
| `unchanged` | Nothing differs |
| `revised` | Only `limit_inclusive`, `source_id`, `subject` or `release_id` changed, or rules were added |
| `migration_required` | A semantic field changed (`operation`, `scope`, `unit`, `enforcement_point`, `required_mode`), a rule was removed, or a rule's field names differ, and no migration covers it |
| `migrated` | Every such change is listed in a migration record for exactly these two bundle digests |

A change of scope with the same JSON field names is therefore flagged and needs an explicit migration
(INT-RELEASE-AC03):

```json
{
  "schema": "dhrithi.migration/1",
  "from_bundle_sha256": "…",
  "to_bundle_sha256": "…",
  "reason": "per-worker accounting",
  "changes": [{"rule_id": "retrieval-attempt-ceiling", "field": "scope", "from": "root_run", "to": "worker"}]
}
```

The migration record proves only that the change was declared for those two digests. It does not prove the change
is correct or approved.

## CLI

| Command | Exit |
| --- | --- |
| `dhrithi verify DIR_OR_MANIFEST` | 0 verified, 1 integrity conflict or invalid evidence, 3 missing evidence, 2 unreadable or invalid manifest |
| `dhrithi diff OLD NEW [--migration FILE]` | 0 unchanged, revised or migrated; 1 migration required |

Given a directory, `verify` reads the `manifest.json` inside it.

What `verify` reads: each artifact path is resolved through any symbolic links and must still name a regular file
inside the manifest's directory; a link that leads outside, a named pipe or a device is `artifact_unreadable` and
is never opened. A `file` artifact is hashed 64 KiB at a time, so it costs that much memory whatever its size. A
JSON artifact is read whole, because the strict reader needs all of it; one larger than the 1 MiB record bound is
refused from its size (`input_too_large`) without being read. A hard link is a regular file, so a hard link inside
the directory to a file stored elsewhere cannot be detected and is read like any other file.

[`examples/evidence/verify_large_file.py`](../../examples/evidence/verify_large_file.py) verifies a 3 MiB `file`
artifact, changes its last byte, and then offers a JSON record of about the same size. It prints:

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
