"""An evidence store on disk: it survives a restart, refuses a handle of the other scope mode, and logs rejections.

Creates a SQLite store in a temporary folder (deleted at the end; no path is printed), writes data/decision.json
(a synthetic fixture), closes the store, opens it again as a new process would, and shows what it remembers.
"""

import copy
import json
import sqlite3
import tempfile
from pathlib import Path

import dhrithi

event = json.loads(Path("data/decision.json").read_text(encoding="utf-8"))

with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / "evidence.db"

    # A fresh file is created at store format 1; the first write moves it to the newest format.
    store = dhrithi.EvidenceStore.open(path, "acme")
    print("1. first write:", dhrithi.record_event(store, event).status)
    store.close()

    # A new handle on the same file (as after a restart) still knows the event.
    store = dhrithi.EvidenceStore.open(path, "acme")
    print(
        "2. after reopening:",
        dhrithi.record_event(store, event).status,
        "| events stored:",
        len(store.events()),
    )

    # "acme" was first written unpinned, so a pinned handle for "acme" is refused.
    try:
        dhrithi.EvidenceStore.open(path, "acme", "guide-canary-01")
    except dhrithi.StoreError as exc:
        print("3. pinned handle for acme:", type(exc).__name__, exc.code)

    # Another tenant in the same file chooses its own mode: pinned to one deployment.
    globex = dhrithi.EvidenceStore.open(path, "globex", "guide-canary-01")
    out = dhrithi.record_event(globex, event)
    print(
        "4. globex, pinned:",
        out.status,
        "| deployment_scope:",
        out.receipt.deployment_scope,
        "| sequence:",
        out.receipt.sequence,
    )

    # A pinned handle refuses an event from another deployment, and logs the refusal.
    other = copy.deepcopy(event)
    other["deployment_id"] = "guide-canary-02"
    try:
        dhrithi.record_event(globex, other)
    except dhrithi.StoreError as exc:
        print("5. event from guide-canary-02:", type(exc).__name__, exc.code)
    rejection = globex.rejections()[0]
    print(
        "   rejection log:",
        rejection.code,
        "| event_id:",
        rejection.event_id,
        "| raw_sha256 starts",
        rejection.raw_sha256[:12],
    )
    globex.close()
    store.close()

    # The file itself: a format marker and one table per kind of record.
    db = sqlite3.connect(path)
    meta = dict(db.execute("SELECT key, value FROM dhrithi_meta"))
    print("6. format:", meta["format"], "version", meta["format_version"])
    modes = db.execute("SELECT tenant, mode FROM dhrithi_scope_modes ORDER BY tenant").fetchall()
    print("   scope modes:", modes)
    rows = db.execute(
        "SELECT sequence, tenant, deployment_scope, event_id FROM decision_events ORDER BY sequence"
    ).fetchall()
    print("   decision_events:", rows)
    db.close()
