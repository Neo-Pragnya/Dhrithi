---
title: "Where this applies: an audit hand-over across a release change"
description: "Hand an auditor a folder holding two releases, their receipts and a decision from the old deployment, and show that the decision is judged by the rule it ran under; then see what an edit after the hand-over looks like."
---

# An audit hand-over across a release change

**The situation.** Release `guide-r7` allowed 3 retrieval attempts per run and ran on `guide-canary-01`. Release
`guide-r8` lowered the limit to 2 and runs on `guide-canary-02`. A decision from the old deployment, `evt-003`,
admitted a third attempt (2 used + 1 requested ≤ 3). It was uploaded after `guide-r8` went live.

An auditor now asks: was that admission correct? Judged by the latest rule (limit 2) it looks like a violation.
Judged by the rule the deployment was actually running (limit 3) it was right. The evidence has to say which rule
applied, and it has to be checkable without trusting whoever assembled it.

**What Dhrithi does.** The folder holds both bundles, both receipts and the decision, with a
[manifest](../concepts/provenance.md). `dhrithi verify` joins the decision to the receipt of **its own deployment**,
then to the bundle that receipt names, and replays that bundle's rule. Time of upload plays no part.

## The script

[`examples/evidence/audit_handover.py`](../../examples/evidence/audit_handover.py) compiles both releases from the
shared synthetic requirements, writes the folder into a temporary directory, builds the manifest with
`build_manifest`, and verifies it. Then it edits the folder after the hand-over and verifies again.

<!-- example: evidence/audit_handover.py -->
```python
"""Audit hand-over across a release change: an old deployment's decision is judged by the rule it ran under.

Release guide-r7 allows 3 retrieval attempts per run and runs on guide-canary-01. Release guide-r8 lowers the limit
to 2 and runs on guide-canary-02. A decision from the old deployment admitted a third attempt (2 used + 1 <= 3)
and was uploaded after guide-r8 went live. The folder holds both bundles, both receipts and that decision; the
verifier must judge the decision under guide-r7, not under the latest release. Synthetic records, built in a
temporary folder that is deleted at the end (no path is printed).
"""

import copy
import json
import tempfile
from pathlib import Path

import dhrithi
from dhrithi import ArtifactSpec

requirements = json.loads(Path("../data/requirements.json").read_text(encoding="utf-8"))
receipt_r7 = json.loads(Path("../data/receipt.json").read_text(encoding="utf-8"))
decision = json.loads(Path("../data/decision.json").read_text(encoding="utf-8"))

# The two releases. guide-r8 is the same rule with the limit lowered from 3 to 2.
r7 = dhrithi.compile_contract(requirements, "guide-r7")
lowered = copy.deepcopy(requirements)
lowered["obligations"][0]["bound"]["limit"] = 2
r8 = dhrithi.compile_contract(lowered, "guide-r8")
print("guide-r7 bundle", r7.bundle_sha256[:12], "limit", r7.bundle["rules"][0]["limit_inclusive"])
print("guide-r8 bundle", r8.bundle_sha256[:12], "limit", r8.bundle["rules"][0]["limit_inclusive"])

receipt_r8 = dict(
    receipt_r7,
    deployment_id="guide-canary-02",
    release_id="guide-r8",
    bundle_sha256=r8.bundle_sha256,
)

# The old deployment admitted attempt 3: 2 used + 1 requested <= 3.
third = dict(
    decision,
    event_id="evt-003",
    action_id="action-003",
    current=2,
    action="admit_before_dispatch",
    time="2026-01-01T00:00:07Z",
)
print(
    "decision evt-003 valid:",
    dhrithi.validate(third).valid,
    "|",
    third["deployment_id"],
    third["action"],
)
print("same numbers under guide-r8:", dhrithi.evaluate_admission(2, 1, 2).action)
print()

files = {
    "bundles/guide-r7.json": r7.bundle,
    "bundles/guide-r8.json": r8.bundle,
    "receipts/guide-canary-01.json": receipt_r7,
    "receipts/guide-canary-02.json": receipt_r8,
    "decisions/evt-003.json": third,
}
specs = [
    ArtifactSpec("bundle-r7", "contract_bundle", "bundles/guide-r7.json"),
    ArtifactSpec("bundle-r8", "contract_bundle", "bundles/guide-r8.json"),
    ArtifactSpec("receipt-canary-01", "capability_receipt", "receipts/guide-canary-01.json"),
    ArtifactSpec("receipt-canary-02", "capability_receipt", "receipts/guide-canary-02.json"),
    ArtifactSpec("evt-003", "decision_event", "decisions/evt-003.json"),
]


def write(root: Path, contents: dict) -> None:
    for rel, value in contents.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp) / "handover"
    write(root, files)
    manifest = dhrithi.build_manifest(root, "handover-guide-r8", specs)
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    report = dhrithi.verify(root)
    print("verify:", report.status)
    for j in report.joins:
        print(
            f"  {j['decision']} from {j['deployment_id']} -> {j['receipt']} -> limit {j['limit_inclusive']}:"
            f" recorded {j['recorded_action']}, replayed {j['replayed_action']}, {j['status']}"
        )
    print()

    # Someone edits the guide-r7 bundle to limit 2 but keeps the manifest and the receipts unchanged.
    edited = copy.deepcopy(r7.bundle)
    edited["rules"][0]["limit_inclusive"] = 2
    print("edited bundle is still a valid contract:", dhrithi.validate(edited).valid)
    write(root, {"bundles/guide-r7.json": edited})
    report = dhrithi.verify(root)
    print("bundle edited after the hand-over:", report.status, report.codes())
    for f in report.findings:
        print(f"  {f.code} on {f.artifact} ({f.status})")
    write(root, {"bundles/guide-r7.json": r7.bundle})
    print("bundle restored:", dhrithi.verify(root).status)
    print()

    # A guide-r8 receipt that names the guide-r7 digest: the digest resolves to a bundle in the folder,
    # but that bundle is release guide-r7, not the guide-r8 the receipt claims (checked from 0.1.2).
    stale = dict(receipt_r8, bundle_sha256=r7.bundle_sha256)
    write(root, {"receipts/guide-canary-02.json": stale})
    (root / "manifest.json").write_text(
        json.dumps(dhrithi.build_manifest(root, "handover-guide-r8", specs), indent=2) + "\n",
        encoding="utf-8",
    )
    report = dhrithi.verify(root)
    print("guide-r8 receipt naming the guide-r7 digest, verify:", report.status, report.codes())
    for f in report.findings:
        print(f"  {f.code} on {f.artifact}: {f.message}")
        print(
            f"    expected {f.expected['field']} {f.expected['value']!r} (bundle {f.expected['name']})"
        )
        actual = f.actual or {}
        print(f"    actual   {actual['field']} {actual['value']!r}")
    cov = dhrithi.assess_coverage(r8.bundle, stale, "guide-canary-02")
    print(
        "the same receipt, coverage against guide-r8:",
        cov.status,
        [(r.code, r.field) for r in cov.reasons],
    )
```

<!-- expected: evidence/audit_handover.py -->
```text
guide-r7 bundle 259b66771e8a limit 3
guide-r8 bundle 04e1a90c918c limit 2
decision evt-003 valid: True | guide-canary-01 admit_before_dispatch
same numbers under guide-r8: reject_before_dispatch

verify: verified
  evt-003 from guide-canary-01 -> receipt-canary-01 -> limit 3: recorded admit_before_dispatch, replayed admit_before_dispatch, verified

edited bundle is still a valid contract: True
bundle edited after the hand-over: integrity_conflict ['digest_mismatch', 'receipt_bundle_mismatch', 'bundle_missing']
  digest_mismatch on bundle-r7 (integrity_conflict)
  receipt_bundle_mismatch on receipt-canary-01 (integrity_conflict)
  bundle_missing on evt-003 (missing_evidence)
bundle restored: verified

guide-r8 receipt naming the guide-r7 digest, verify: integrity_conflict ['identity_mismatch']
  identity_mismatch on receipt-canary-02: receipt for deployment "guide-canary-02" has release_id "guide-r8", but bundle 259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7 it names has release_id "guide-r7"
    expected release_id 'guide-r7' (bundle bundle-r7)
    actual   release_id 'guide-r8'
the same receipt, coverage against guide-r8: identity_mismatch [('identity_mismatch', 'bundle_sha256')]
```

## Reading the result

**Two releases.** `guide-r7` (bundle `259b66771e8a…`, limit 3) and `guide-r8` (bundle `04e1a90c918c…`, limit 2).
The decision `evt-003` is a valid decision event, and under guide-r8's numbers the same request would have been
`reject_before_dispatch`.

**`verify: verified`.** The join line shows the path the verifier took: `evt-003` from `guide-canary-01` → the
receipt of `guide-canary-01` → that receipt's bundle → limit 3. Replaying gives `admit_before_dispatch`, the same as
recorded. The decision is judged by guide-r7, as it should be.

**The bundle edited after the hand-over.** Someone changes guide-r7's limit to 2 in the folder, leaving the manifest
and receipts as they were. The edited bundle is still a valid contract on its own, so only the evidence around it
can show the change. The verifier gives `integrity_conflict` with three findings:

| Finding | On | Means |
| --- | --- | --- |
| `digest_mismatch` | `bundle-r7` | The file's bytes no longer match the manifest. |
| `receipt_bundle_mismatch` | `receipt-canary-01` | The receipt names guide-r7's original digest; the guide-r7 bundle present has another. |
| `bundle_missing` | `evt-003` | No bundle with the digest the decision's receipt names is present, so the decision cannot be replayed. |

The overall status is the worst one: a conflict. Restoring the file makes it `verified` again.

## A receipt that names another release's bundle

The last lines change a guide-r8 receipt (deployment `guide-canary-02`) to name guide-r7's digest, and rebuild the
manifest, so every file matches its manifest entry. A bundle with that digest is in the folder, so the receipt's
digest resolves; but the bundle it resolves to is release `guide-r7`, and the receipt says `guide-r8`. `verify`
reports `integrity_conflict` with one `identity_mismatch` finding on `receipt-canary-02`: `expected` is the bundle's
value (`release_id` `'guide-r7'`, bundle `bundle-r7`) and `actual` is the receipt's (`'guide-r8'`). A changed
`subject` is reported the same way, and so is a decision whose own `subject` or `release_id` differs from its
bundle's.

[`assess_coverage`](../reference/python-api.md) of the same receipt against the guide-r8 bundle also reports
`identity_mismatch`, on `bundle_sha256`: from guide-r8's side, the receipt names the wrong digest. The two checks
see the same contradiction from opposite ends.

Before 0.1.2 the verifier joined a receipt to a bundle by digest only, and this folder verified
([open question 20](../open-questions.md#20-verify-checks-release-and-subject), decided in 0.1.2). The verifier
still does not judge coverage, so for a hand-over: run `verify` on the folder, **and** run coverage for each
receipt against the bundle of the release it claims.

## Handing the folder over

1. Put every record in one folder: the bundles, each deployment's receipt, the decisions, any reports.
2. Build the manifest with `build_manifest(root, manifest_id, specs)` and write it as `manifest.json`.
3. Run `dhrithi verify FOLDER` yourself. Hand it over only when it says `verified` (exit 0).
4. Tell the auditor the command, and what each exit code means: `0` verified, `1` conflict or invalid evidence, `3`
   missing evidence, `2` unreadable manifest.

The verifier authenticates nothing: a receipt is the runtime's claim. If the auditor needs to know who assembled the
folder, sign it with your usual tools.

Related: [Evidence lesson 8](../evidence/08-a-folder-for-an-auditor.md),
[Provenance reference](../reference/provenance.md).
