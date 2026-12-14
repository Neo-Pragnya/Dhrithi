"""Lesson 10: proving it later.

Copies the bundle, the receipt and the decision into a fresh folder, writes a manifest of them, verifies the
folder, then changes one file and verifies again. Run from the examples/learn/ folder. The folder is a temporary
directory that is removed at the end.
"""

import json
import shutil
import tempfile
from pathlib import Path

import dhrithi

DATA = Path("../data")

with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    for name in ("contract.json", "receipt.json", "decision.json"):
        shutil.copyfile(DATA / name, folder / name)

    manifest = dhrithi.build_manifest(
        folder,
        "guide-r7-evidence",
        [
            dhrithi.ArtifactSpec("bundle", "contract_bundle", "contract.json"),
            dhrithi.ArtifactSpec("receipt", "capability_receipt", "receipt.json"),
            dhrithi.ArtifactSpec("decision", "decision_event", "decision.json"),
        ],
    )
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    for a in manifest["artifacts"]:
        print(f"{a['name']:9} {a['kind']:19} {a['sha256'][:16]}...")

    report = dhrithi.verify(folder)
    print(
        "verify:", report.status, "| joins:", len(report.joins), "| findings:", len(report.findings)
    )

    # Change the receipt's producer: the bytes no longer match what the manifest recorded.
    receipt = json.loads((folder / "receipt.json").read_text(encoding="utf-8"))
    receipt["producer"] = "someone-else"
    (folder / "receipt.json").write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    report = dhrithi.verify(folder)
    print("after the edit:", report.status)
    for f in report.findings:
        print("  finding:", f.code, "|", f.artifact)

    # Remove the decision as well. The overall status stays the worst one; the new finding says "missing".
    (folder / "decision.json").unlink()
    report = dhrithi.verify(folder)
    print("after removing the decision:", report.status)
    for f in report.findings:
        print("  finding:", f.code, "|", f.artifact)
