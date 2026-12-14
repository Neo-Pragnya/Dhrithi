---
title: "Evidence 8. A folder you can hand to an auditor"
description: "Put the records of a release in one folder with a manifest of SHA-256 digests, verify it offline, then change it four ways and read what the verifier says each time."
---

# Evidence 8. A folder you can hand to an auditor

Months after a release, someone asks: "Which rules was deployment `guide-canary-01` running when it refused that
retrieval, and can you prove it?" The answer is a folder: the contract bundle, the receipt in which the runtime said
which bundle it loaded, the decision event, and the gate report. With it goes a **manifest** listing each file and
its SHA-256 digest. Anyone can then run `dhrithi verify` on the folder, without network access, and get one of four
answers. Time: about 20 minutes.

## The words on this page

| Word | Meaning |
| --- | --- |
| **manifest** | `manifest.json`: a list of **artifacts**, each with a name, kind, path and SHA-256. |
| **artifact kind** | `contract_bundle`, `capability_receipt`, `decision_event`, or plain `file`. |
| **digest** | A JSON record's SHA-256 is taken over its canonical bytes (so re-indenting does not change it). A `file`'s is taken over its raw bytes. |
| **join** | A link the verifier follows between records: decision → its deployment's receipt → the bundle the receipt names → the rule. |
| **missing evidence** | Something needed is not there. |
| **integrity conflict** | What is there contradicts itself. |

## The folder

[`examples/evidence/audit/`](../../examples/evidence/audit/) holds four synthetic records and its manifest:

| Name | Kind | Path | What it is |
| --- | --- | --- | --- |
| `bundle` | `contract_bundle` | `records/contract.json` | The rules of release `guide-r7`: at most 3 retrieval attempts per run. |
| `receipt` | `capability_receipt` | `records/receipt.json` | The runtime's statement that `guide-canary-01` loaded bundle `259b6677…`. |
| `decision` | `decision_event` | `records/decision.json` | The decision `evt-004`: the fourth attempt was refused before dispatch. |
| `gate-report` | `file` | `reports/gate.txt` | A one-line text report, which `depends_on` the bundle's digest. |

The manifest was written with `build_manifest`, which digests the files as they are. To see it,
[`write_manifest.py`](../../examples/evidence/write_manifest.py) prints the manifest of the folder; with
`--write FOLDER` it writes `FOLDER/manifest.json`:

<!-- example: evidence/write_manifest.py -->
```python
"""Write the evidence manifest of an audit folder: every file it names, with the digest it has now.

    python write_manifest.py                 # print the manifest of the folder "audit" (writes nothing)
    python write_manifest.py --write audit   # write audit/manifest.json

The folder holds the synthetic guide-r7 records: the contract bundle, the runtime's receipt, one decision event and
a plain-text gate report that was made from that bundle.
"""

import json
import sys

import dhrithi
from dhrithi import ArtifactSpec

ARTIFACTS = [
    ArtifactSpec("bundle", "contract_bundle", "records/contract.json"),
    ArtifactSpec("receipt", "capability_receipt", "records/receipt.json"),
    ArtifactSpec("decision", "decision_event", "records/decision.json"),
    ArtifactSpec("gate-report", "file", "reports/gate.txt", depends_on=["bundle"]),
]

folder = sys.argv[2] if sys.argv[1:2] == ["--write"] else "audit"
manifest = dhrithi.build_manifest(folder, "audit-guide-r7", ARTIFACTS)
text = json.dumps(manifest, indent=2) + "\n"
if sys.argv[1:2] == ["--write"]:
    with open(f"{folder}/manifest.json", "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(f"wrote {folder}/manifest.json with {len(manifest['artifacts'])} artifacts")
else:
    print(text, end="")
```

<!-- expected: evidence/write_manifest.py -->
```text
{
  "schema": "dhrithi.manifest/1",
  "manifest_id": "audit-guide-r7",
  "artifacts": [
    {
      "name": "bundle",
      "kind": "contract_bundle",
      "path": "records/contract.json",
      "sha256": "259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7",
      "required": true
    },
    {
      "name": "receipt",
      "kind": "capability_receipt",
      "path": "records/receipt.json",
      "sha256": "059d9659d976d796d0ffa06cb75f69e18150f52f2bf5a2708131f46372e24a5b",
      "required": true
    },
    {
      "name": "decision",
      "kind": "decision_event",
      "path": "records/decision.json",
      "sha256": "62ae4535db6b5e40d79060835199e24e700a2541435dcc44bf306c829854db3f",
      "required": true
    },
    {
      "name": "gate-report",
      "kind": "file",
      "path": "reports/gate.txt",
      "sha256": "970bfe527066ea2b25254647831376fe8db72df08603839cfd555aea40f448ba",
      "required": true,
      "depends_on": [
        {
          "name": "bundle",
          "sha256": "259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7"
        }
      ]
    }
  ]
}
```

## In one picture

![The audit folder's four artifacts, each digest checked against the manifest, and the join from decision evt-004 through the guide-canary-01 receipt to bundle 259b6677 with limit 3, replayed as reject_before_dispatch. Then four changes: a re-indented receipt stays verified; an edited report is an integrity_conflict with digest_mismatch; a deleted receipt is missing_evidence; a link out of the folder is invalid_evidence with artifact_unreadable](../assets/figures/ev-provenance-verify.svg)

## Run it

[`examples/evidence/provenance_verify.py`](../../examples/evidence/provenance_verify.py) verifies a temporary copy of
the folder, then changes it four ways, restoring it after each:

<!-- example: evidence/provenance_verify.py -->
```python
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
```

<!-- expected: evidence/provenance_verify.py -->
```text
as handed over: verified | manifest audit-guide-r7
  bundle       contract_bundle     verified
  receipt      capability_receipt  verified
  decision     decision_event      verified
  gate-report  file                verified
  join: decision decision -> receipt receipt -> bundle 259b66771e8a… limit 3: recorded reject_before_dispatch, replayed reject_before_dispatch
1. receipt re-indented: verified []
2. report edited: integrity_conflict ['digest_mismatch']
  digest_mismatch on gate-report: "reports/gate.txt" has digest baae478bb0166067d348f5120bf951f1b58c27179429583ddc0a488d75fe8ea3, the manifest declares 970bfe527066ea2b25254647831376fe8db72df08603839cfd555aea40f448ba
3. receipt deleted: missing_evidence ['artifact_missing', 'receipt_missing']
  artifact_missing on receipt: required capability_receipt "receipt" is absent at "records/receipt.json"
  receipt_missing on decision: no receipt of deployment "guide-canary-01" names bundle 259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7
4. report replaced by a link out of the folder: invalid_evidence ['artifact_unreadable']
  artifact_unreadable on gate-report: cannot read "reports/gate.txt": the path resolves outside the evidence directory
restored: verified
entry ../outside.txt: unsafe_path | "../outside.txt" must be a relative path inside the manifest directory (no '..', no absolute path)
```

## What each result tells you

**As handed over: `verified`.** Every artifact's digest matches, and the join holds: the decision found the receipt
of its own deployment, the receipt's bundle digest found the bundle, and replaying the bundle's rule (limit 3) gives
the same action that was recorded, `reject_before_dispatch`. The report's dependency on the bundle digest holds too.

1. **Receipt re-indented: `verified`.** A JSON record is identified by its canonical bytes, so spacing and key order
   do not matter. Its meaning did not change, so its identity did not.
2. **Report edited: `integrity_conflict`, `digest_mismatch`.** A `file` is identified by its raw bytes; one changed
   line changes the digest. The finding gives both digests. This is a **contradiction**: the folder says one thing
   and the manifest another. Investigate.
3. **Receipt deleted: `missing_evidence`.** Two findings: the required artifact is absent (`artifact_missing`, with
   what was expected), and so the decision cannot reach a receipt for its deployment (`receipt_missing`). Nothing
   contradicts anything; something is just not there. Repair the archive.
4. **Report replaced by a link out of the folder: `invalid_evidence`, `artifact_unreadable`.** The path resolves
   outside the folder, so the verifier refuses to open it. A folder that can point anywhere could make an auditor
   read any file on their machine, or report a file that is not part of the evidence as if it were.

Finally, a manifest entry `../outside.txt` is refused outright with `unsafe_path`: paths must be relative and stay
inside the folder.

## Step through it

<!-- explainer: ev/verify-tamper -->

## The four outcomes

| Status | Meaning | What to do | `dhrithi verify` exits |
| --- | --- | --- | --- |
| `verified` | Every digest matches and every join holds. | Nothing. | `0` |
| `missing_evidence` | Something required is absent. The finding's `expected` names it. | Repair the archive. | `3` |
| `invalid_evidence` | Something cannot be read, or is not a valid record of its kind. | Replace that artifact. | `1` |
| `integrity_conflict` | What is present contradicts itself. | Investigate. | `1` |

The overall status is the worst one found. Missing evidence and a conflict are never merged into one failure,
because they call for different actions. A manifest that cannot be read at all exits `2`.

## On the command line

![Build a manifest, verify it, tamper with the report, verify again: verified with exit 0, then digest_mismatch, an integrity conflict, with exit 1](../assets/flows/ev-manifest-verify.svg)

The same in a copy of `examples/evidence/`:

<!-- console: evidence -->
```console
$ dhrithi verify audit > out.json; echo "exit $?"
exit 0
$ grep '"status"' out.json
      "status": "verified"
      "status": "verified"
      "status": "verified"
      "status": "verified"
      "status": "verified"
  "status": "verified"
$ echo "guide-r7 gate: all good" > audit/reports/gate.txt
$ dhrithi verify audit > out.json; echo "exit $?"
exit 1
$ grep -E '"(status|code)"' out.json
      "status": "verified"
      "status": "verified"
      "status": "verified"
      "status": "integrity_conflict"
      "code": "digest_mismatch",
      "status": "integrity_conflict"
      "status": "verified"
  "status": "integrity_conflict"
```

The last line, with the least indent, is the status of the whole folder; the lines above it belong to single
artifacts, findings and joins. Given a folder, `verify` reads the `manifest.json` inside it; you may also give the manifest's path.

## When you build the manifest (from 0.1.1)

`build_manifest` reads files by the same rule as `verify`. A link that stays inside the folder is digested as the
file it points to. A link that leads outside the folder, or a named pipe, is refused with `invalid_request`, and
the outside file is never opened. This script tries each one (it needs a system that allows symbolic links and
named pipes, such as macOS or Linux). It is
[`examples/evidence/manifest_refuses_outside.py`](../../examples/evidence/manifest_refuses_outside.py), run from
`examples/evidence/`:

<!-- example: evidence/manifest_refuses_outside.py -->
```python
"""build_manifest reads files the way verify does: a link out of the folder and a named pipe are refused.

From dhrithi 0.1.1. Works in a temporary directory (deleted at the end; no path is printed). It needs a system
that allows symbolic links and named pipes (macOS, Linux); the docs tests skip it on Windows.
"""

import json
import os
import tempfile
from pathlib import Path

import dhrithi

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp) / "audit"
    (root / "reports").mkdir(parents=True)
    (root / "reports" / "gate.txt").write_text(
        "guide-r7 gate: 3 attempts, all refused\n", encoding="utf-8"
    )
    secret = Path(tmp) / "outside.txt"
    secret.write_text("not part of the evidence\n", encoding="utf-8")

    def build(path: str) -> None:
        spec = dhrithi.ArtifactSpec("report", "file", path)
        try:
            manifest = dhrithi.build_manifest(root, "audit-1", [spec])
        except dhrithi.ValidationError as exc:
            print(f"{path}: refused, {exc.code}")
            print(f"  {exc.issues[0].message}")
        else:
            print(f"{path}: digested, sha256 {manifest['artifacts'][0]['sha256'][:12]}…")

    # A plain file inside the folder.
    build("reports/gate.txt")

    # A link inside the folder that stays inside it: digested as the file it names.
    os.symlink("gate.txt", root / "reports" / "same-gate.txt")
    build("reports/same-gate.txt")

    # A link inside the folder that leads outside it: refused, and the outside file is never opened.
    os.symlink(secret, root / "reports" / "link.txt")
    build("reports/link.txt")

    # A named pipe: refused without being opened (before 0.1.1, build_manifest waited on it forever).
    os.mkfifo(root / "reports" / "pipe")
    build("reports/pipe")

    # The same folder through verify: the link out of the folder is unreadable evidence, never read.
    manifest = dhrithi.build_manifest(
        root, "audit-1", [dhrithi.ArtifactSpec("report", "file", "reports/gate.txt")]
    )
    manifest["artifacts"][0]["path"] = "reports/link.txt"
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    report = dhrithi.verify(root)
    print(f"verify, path reports/link.txt: {report.status} {report.codes()}")
```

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

- The plain file and the link to it have the same digest: the link is read as the file it names.
- `reports/link.txt` leads outside the folder. `build_manifest` refuses it, so no outside digest can end up in a
  manifest.
- The named pipe is not a regular file, so it is refused without being opened.
- The last line is the same link given to `verify`: `invalid_evidence` with `artifact_unreadable`.

## What the verifier does not do

- It does not **authenticate** anything. A receipt is the runtime's claim about what it loaded; the verifier checks
  that the claims fit together. Sign the folder if you need to know who made it.
- It cannot detect a **hard link** inside the folder to a file stored elsewhere: a hard link is an ordinary file.
- Joins use the deployment ID and the bundle digest, never request time. An old deployment's decision uploaded after
  a new release is still judged by the old rule. The [audit hand-over](../applications/audit-handover.md) page shows
  that with two releases.

## Common mistakes

- **Writing the manifest by hand.** Use `build_manifest`, then check the result with `verify` before handing it
  over.
- **Fixing a conflict by rewriting the manifest.** That hides the question the conflict raised. Find out first why
  the bytes changed.
- **Treating `missing_evidence` as a failure of the release.** It is a failure of the archive; the release may be
  fine.

## What you learned

- A manifest lists every artifact with its kind, path and digest; JSON by canonical bytes, files by raw bytes.
- `verify` checks digests and joins offline and answers `verified`, `missing_evidence`, `invalid_evidence` or
  `integrity_conflict`.
- Paths outside the folder are refused, both in the manifest and through links. From 0.1.1, `build_manifest`
  refuses a link out of the folder and a named pipe too (`invalid_request`), so it never digests an outside file.

**Next:** [9. Many at once](09-many-at-once.md). The design is in [Provenance](../concepts/provenance.md) and the
exact rules in the [reference](../reference/provenance.md).
