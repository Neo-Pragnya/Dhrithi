---
title: "10. Proving it later"
description: "A manifest lists each evidence file with its digest; verify checks the folder offline and reports changed and missing files separately."
---

# 10. Proving it later: manifest and verify

Weeks after a release, someone asks: which bundle did that deployment run, and is the evidence for it intact? A
**manifest** answers that. It lists each evidence file with its kind and digest. `verify` checks a folder against
its manifest, offline, using nothing outside the folder. Time: about 10 minutes. The script is
[`examples/learn/10_manifest.py`](../../examples/learn/10_manifest.py).

## What a manifest holds

A `dhrithi.manifest/1` record has a `manifest_id` and a list of `artifacts`. Each artifact has a `name`, a `kind`
(`contract_bundle`, `capability_receipt`, `decision_event` or `file`), a relative `path` inside the folder and a
`sha256`. JSON kinds are digested over their canonical bytes, so a reformatted file still matches; a `file` is
digested over its raw bytes.

`verify` also checks the **joins**: a receipt must name the bundle that is present, a decision must match its
rule, and so on.

## Run it

The script copies the bundle, receipt and decision into a fresh folder, writes a manifest, verifies, then edits
the receipt, and finally deletes the decision:

<!-- example: learn/10_manifest.py -->
```python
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
```

What it prints:

<!-- expected: learn/10_manifest.py -->
```text
bundle    contract_bundle     259b66771e8aa8cc...
receipt   capability_receipt  059d9659d976d796...
decision  decision_event      62ae4535db6b5e40...
verify: verified | joins: 1 | findings: 0
after the edit: integrity_conflict
  finding: digest_mismatch | receipt
after removing the decision: integrity_conflict
  finding: digest_mismatch | receipt
  finding: artifact_missing | decision
```

- The three digests: the bundle's is the familiar `259b6677…`.
- `verify: verified`, with one join checked and no findings.
- After the receipt is edited, its bytes no longer match: `digest_mismatch`, and the status is
  `integrity_conflict`.
- After the decision is deleted as well, there is a second finding, `artifact_missing`. The overall status stays
  the worst one, but the two kinds of problem are reported as separate findings. Missing evidence and
  contradicting evidence need different repairs.

## The outcomes

| Status | Means | What to do |
| --- | --- | --- |
| `verified` | Every file matches and every join holds | Nothing |
| `missing_evidence` | A required file, or a file a join needs, is absent | Restore it |
| `invalid_evidence` | A file cannot be read strictly, or is not a valid record of its kind | Replace it |
| `integrity_conflict` | Files that are present contradict each other or the manifest | Investigate |

On the command line, `dhrithi verify FOLDER` exits `0` verified, `1` conflict or invalid, `3` missing evidence and
`2` for a manifest it cannot read.

## What you learned

- A manifest names each evidence file by kind, path and digest.
- `verify` works offline on one folder and checks bytes and joins.
- Changed files and missing files are separate findings with separate repairs.

Go deeper: [Evidence manifest and offline verifier](../reference/provenance.md).

**Next:** [11. Using the command line](11-using-the-command-line.md).
