"""Provenance: verify the audit folder, then change it four ways and see what the verifier says each time.

Works on a copy of the folder "audit" in a temporary directory (deleted at the end; no path is printed), so the
committed folder is never changed. The symbolic-link step needs a system that allows them (macOS, Linux).
"""

import json
import os
import shutil
import tempfile
from pathlib import Path

import dhrithi


def show(label: str, folder: Path) -> None:
    report = dhrithi.verify(folder)
    print(f"{label}: {report.status} {report.codes()}")
    for f in report.findings:
        print(f"  {f.code} on {f.artifact}: {f.message}")


with tempfile.TemporaryDirectory() as tmp:
    audit = Path(tmp) / "audit"
    shutil.copytree("audit", audit)

    report = dhrithi.verify(audit)
    print("as handed over:", report.status, "| manifest", report.manifest_id)
    for a in report.artifacts:
        print(f"  {a['name']:<12} {a['kind']:<19} {a['status']}")
    for j in report.joins:
        print(
            f"  join: decision {j['decision']} -> receipt {j['receipt']} -> bundle {j['bundle'][:12]}…"
            f" limit {j['limit_inclusive']}: recorded {j['recorded_action']}, replayed {j['replayed_action']}"
        )

    # 1. Re-indent a JSON record: its canonical bytes, and so its identity, do not change.
    receipt = audit / "records" / "receipt.json"
    original = receipt.read_text(encoding="utf-8")
    receipt.write_text(json.dumps(json.loads(original)), encoding="utf-8")
    show("1. receipt re-indented", audit)
    receipt.write_text(original, encoding="utf-8")

    # 2. Change one line of the plain-text report: a file is identified by its raw bytes.
    gate = audit / "reports" / "gate.txt"
    kept = gate.read_bytes()
    gate.write_text("guide-r7 gate: all good\n", encoding="utf-8")
    show("2. report edited", audit)
    gate.write_bytes(kept)

    # 3. Lose a file: missing evidence, a different answer from a contradiction.
    receipt.unlink()
    show("3. receipt deleted", audit)
    receipt.write_text(original, encoding="utf-8")

    # 4. A file inside the folder that is a link to a file outside it.
    outside = Path(tmp) / "outside.txt"
    outside.write_text("not part of the evidence\n", encoding="utf-8")
    gate.unlink()
    os.symlink(outside, gate)
    show("4. report replaced by a link out of the folder", audit)
    gate.unlink()
    gate.write_bytes(kept)

    print("restored:", dhrithi.verify(audit).status)

    # A manifest entry may not point outside its folder at all.
    try:
        dhrithi.build_manifest(
            audit, "outside", [dhrithi.ArtifactSpec("x", "file", "../outside.txt")]
        )
    except dhrithi.ValidationError as exc:
        print("entry ../outside.txt:", exc.code, "|", exc.issues[0].message)
