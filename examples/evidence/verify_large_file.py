"""verify on a large file artifact: hashed 64 KiB at a time, same digest as hashlib, any size.

From dhrithi 0.1.1. A 3 MiB file (three times the 1 MiB bound for one JSON record) is built from a fixed
pattern in a temporary directory (deleted at the end; no path is printed), listed in a manifest and verified.
A JSON artifact of about the same size is refused from its size, without being read.
"""

import hashlib
import json
import tempfile
from pathlib import Path

import dhrithi

SIZE = 3 * 1024 * 1024
data = bytes(range(256)) * (SIZE // 256)

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp) / "audit"
    (root / "logs").mkdir(parents=True)
    (root / "logs" / "trace.bin").write_bytes(data)

    manifest = dhrithi.build_manifest(
        root, "large-1", [dhrithi.ArtifactSpec("trace", "file", "logs/trace.bin")]
    )
    declared = manifest["artifacts"][0]["sha256"]
    print(f"file size: {SIZE} bytes ({SIZE // (64 * 1024)} chunks of 64 KiB)")
    print(f"manifest sha256: {declared}")
    print(f"hashlib sha256:  {hashlib.sha256(data).hexdigest()}")
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    report = dhrithi.verify(root)
    print(f"verify: {report.status} {report.codes()}")

    # Change the last byte: the whole file is read, so the change is found.
    (root / "logs" / "trace.bin").write_bytes(data[:-1] + b"\x00")
    report = dhrithi.verify(root)
    print(f"last byte changed: {report.status} {report.codes()}")

    # A JSON record of about the same size is over the record bound: refused from its size.
    (root / "logs" / "big.json").write_bytes(b"[" + b"0," * (SIZE // 2 - 1) + b"0]")
    try:
        dhrithi.build_manifest(
            root, "large-2", [dhrithi.ArtifactSpec("big", "decision_event", "logs/big.json")]
        )
    except dhrithi.ValidationError as exc:
        print(f"decision_event of {SIZE + 1} bytes: refused, {exc.code}")
        print(f"  {exc.issues[0].message if exc.issues else exc}")
