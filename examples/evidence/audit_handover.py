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
