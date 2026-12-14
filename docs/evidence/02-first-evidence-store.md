---
title: "Evidence 2. Your first evidence store"
description: "Open an evidence store in memory and on disk, import events from the command line and from Python, and see what tenants, pinned handles and the SQLite file hold."
---

# Evidence 2. Your first evidence store

An **evidence store** is where Dhrithi keeps decision events so they can be counted and checked later. This page
opens one in memory and one on disk, imports the same event from the command line and from Python, restarts, and
looks inside the file. Time: about 15 minutes. Read [lesson 1](01-the-same-message-twice.md) first: it explains
`accepted`, `duplicate` and `conflict`.

## Two kinds of store

| Opened with | Keeps events | Use it for |
| --- | --- | --- |
| `EvidenceStore.memory(tenant)` | In this process only. Gone when the program ends. | Tests, dry runs, one-off checks. |
| `EvidenceStore.open(path, tenant)` | In a SQLite file. Survives restarts and crashes. | Anything you want to keep. |

Both follow exactly the same rules; the test suite runs the same cases against both. SQLite is a database
engine that lives in a single file and ships inside Python and inside the Dhrithi wheel, so there is nothing to
install or run.

A **tenant** is a name for whose evidence this is (a team, a customer, a product). Every store handle is opened
for one tenant, and tenants never see each other's events, even in the same file.

## In one picture

![One SQLite file at format dhrithi.store version 4 holds two tenants: acme, unpinned, with namespace (acme, *, 1) and the event as sequence 1; globex, pinned to guide-canary-01, with namespace (globex, guide-canary-01, 1) and the same event as sequence 2. A pinned handle for acme is refused with store_scope_mode_mismatch; an event from guide-canary-02 into globex is refused with out_of_scope](../assets/figures/ev-store-layers.svg)

## From the command line

`dhrithi import` validates each file as a decision event and imports it. Without `--store`, it uses an in-memory
store: a dry run that keeps nothing. With `--store FILE`, it opens (and if needed creates) that SQLite file.

![Store and redelivery on the command line: the first import is accepted as sequence 1, the same file again is a duplicate, a changed copy is a conflict with exit 1, and a pinned handle for an unpinned tenant is refused with exit 2](../assets/flows/ev-store-redelivery.svg)

The same commands, run in a copy of `examples/evidence/`. The full output is long, so `grep` keeps the lines this
page talks about:

<!-- console: evidence -->
```console
$ dhrithi import data/decision.json --tenant acme --store evidence.db | grep -E '"(status|sequence)"'
        "sequence": 1,
      "status": "accepted"
$ dhrithi import data/decision.json --tenant acme --store evidence.db | grep -E '"(status|sequence)"'
        "sequence": 1,
      "status": "duplicate"
$ dhrithi import data/decision-resent.json --tenant acme --store evidence.db > out.json; echo "exit $?"
exit 1
$ grep -E '"(status|conflict_id|original_sequence)"' out.json
        "conflict_id": 1,
        "original_sequence": 1,
      "status": "conflict"
```

The second import ran in a new process, so the store remembered the event across a restart: that is what makes it
a `duplicate`. The changed copy is a `conflict`, and the exit status `1` tells a script that something needs a
look.

The full output of one import, so you can see every field:

<!-- console: evidence -->
```console
$ dhrithi import data/decision.json --tenant acme
{
  "results": [
    {
      "conflict": null,
      "delivered_sha256": "62ae4535db6b5e40d79060835199e24e700a2541435dcc44bf306c829854db3f",
      "file": "data/decision.json",
      "receipt": {
        "deployment_scope": "*",
        "event_id": "evt-004",
        "payload_sha256": "62ae4535db6b5e40d79060835199e24e700a2541435dcc44bf306c829854db3f",
        "producer": "fixture-runtime",
        "schema_major": 1,
        "sequence": 1,
        "tenant": "acme"
      },
      "status": "accepted"
    }
  ]
}
```

`results` has one entry per file, in order. Each entry is the `ImportOutcome` from lesson 1 plus `file`. A file
that is not a valid event gives an entry with `"status": "rejected"`, its `code` and `message` instead.

## From Python, on disk

This script opens a SQLite store in a temporary folder, writes, closes, opens again, and then tries the things a
store refuses. It is [`examples/evidence/store_on_disk.py`](../../examples/evidence/store_on_disk.py):

<!-- example: evidence/store_on_disk.py -->
```python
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
```

<!-- expected: evidence/store_on_disk.py -->
```text
1. first write: accepted
2. after reopening: duplicate | events stored: 1
3. pinned handle for acme: StoreError store_scope_mode_mismatch
4. globex, pinned: accepted | deployment_scope: guide-canary-01 | sequence: 2
5. event from guide-canary-02: StoreError out_of_scope
   rejection log: out_of_scope | event_id: evt-004 | raw_sha256 starts 74b96710902e
6. format: dhrithi.store version 4
   scope modes: [('acme', 'unpinned'), ('globex', 'pinned')]
   decision_events: [(1, 'acme', '*', 'evt-004'), (2, 'globex', 'guide-canary-01', 'evt-004')]
```

Line by line:

1. **`first write: accepted`.** The file did not exist; `open` created it, and the event was stored.
2. **`after reopening: duplicate | events stored: 1`.** A new handle on the same file (as after a restart) knows
   the event. Every `accepted` outcome is on disk when the call returns: by default the store syncs each commit
   (`durability="full"`).
3. **`pinned handle for acme: StoreError store_scope_mode_mismatch`.** See *Pinned and unpinned* below.
4. **`globex, pinned: accepted | deployment_scope: guide-canary-01 | sequence: 2`.** A second tenant in the same
   file. The same event is a new event for `globex`, because its namespace is different. Sequence numbers are
   counted per file, so it gets `2`.
5. **`event from guide-canary-02: StoreError out_of_scope`.** The `globex` handle is pinned to
   `guide-canary-01`; an event from another deployment is refused and logged. The rejection log keeps the code,
   the event ID and `raw_sha256`, the SHA-256 of the raw delivery, never its content.
6. **`format: dhrithi.store version 4`.** The file's format marker (see *What is in the file*).

## Pinned and unpinned

When you open a store you may give a `deployment_id`. That **pins** the handle to one deployment:

| Handle | Namespace | An event from another deployment |
| --- | --- | --- |
| unpinned: `open(path, "acme")` | `(acme, *, 1)`: every deployment of the tenant shares one namespace | is stored, in the shared namespace |
| pinned: `open(path, "acme", "guide-canary-01")` | `(acme, guide-canary-01, 1)` | is refused with `out_of_scope` |

Use a pinned handle when one collector serves one deployment and anything else reaching it is a mistake. Use an
unpinned handle when one collector takes a tenant's events from all deployments.

A tenant is used **either** pinned **or** unpinned in one store, never both. The store records the tenant's mode at
its first write. After that, a handle of the other mode is refused with `store_scope_mode_mismatch`. Without that
rule, the same event could be accepted twice, once through each kind of handle, and two workers could each get their
own budget for one run (lesson 3). Different tenants choose their own modes, and several pinned deployments of one
tenant may share a file.

## What is in the file

The file is an ordinary SQLite database. You may open it read-only with any SQLite tool; write to it only through
Dhrithi.

| Table | Holds |
| --- | --- |
| `dhrithi_meta` | `format = dhrithi.store` and `format_version` |
| `decision_events` | One row per stored event: `sequence`, the namespace and key, `payload_sha256`, the canonical payload |
| `decision_conflicts` | One row per conflict: both digests and the conflicting payload |
| `import_rejections` | One row per refused delivery: code, raw digest, message (never the payload) |
| `budget_*`, `binding_runs` | The budget ledger (lesson 3) and stored binding results (lesson 4) |
| `dhrithi_scope_modes` | Each tenant's mode: `pinned` or `unpinned` |

A new file is created at format version 1. The first write of any kind moves it to the newest format, 4, inside
that write's own transaction. A file written by a newer Dhrithi is refused with `store_format_unsupported`. The full
layout is in [Architecture](../concepts/architecture.md).

## Common mistakes

- **Expecting a memory store to remember.** `memory()` and `dhrithi import` without `--store` keep nothing.
- **Opening one tenant both ways.** Decide per tenant: pinned or unpinned. `store_scope_mode_mismatch` names the
  mode already recorded.
- **Editing the file by hand.** The uniqueness rules live in transactions Dhrithi controls. Read with SQL; write
  with Dhrithi.

## What you learned

- `EvidenceStore.memory` for throwaway work, `EvidenceStore.open` for a SQLite file that survives restarts.
- A tenant is whose evidence it is; a pinned handle accepts one deployment; a tenant is pinned or unpinned, not both.
- `dhrithi import` exits `0` (all accepted or duplicate), `1` (a conflict or rejection) or `2` (input error).

**Next:** [3. Two workers, one budget](03-two-workers-one-budget.md). The details of keys, namespaces and the file
format are in [Evidence store and redelivery](../concepts/evidence-store-and-redelivery.md).
