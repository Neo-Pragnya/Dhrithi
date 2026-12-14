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
