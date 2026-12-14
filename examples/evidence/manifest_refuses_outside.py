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
