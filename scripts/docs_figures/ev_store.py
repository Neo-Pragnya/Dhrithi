"""Evidence store figures and explainer: redelivery (duplicate versus conflict) and the store's layers.

Every value drawn is returned by dhrithi for the inputs in examples/evidence/data/, the same inputs
examples/evidence/redelivery.py and store_on_disk.py use.
"""

from __future__ import annotations

import sqlite3
import tempfile
from pathlib import Path
from typing import Any

from ev_common import check_copies, cli_json, deep, ev_load, plain, source
from palette import P
from registry import explainer, figure
from svgkit import (
    Figure,
    arrow,
    box,
    cross,
    expect,
    group,
    heading,
    ink,
    line,
    pill,
    pill_width,
    rect,
    short_digest,
    text,
)

import dhrithi


def _redelivery_runs() -> dict[str, Any]:
    check_copies()
    event = ev_load("decision.json")
    resent = ev_load("decision-resent.json")
    store = dhrithi.EvidenceStore.memory("acme")
    first = dhrithi.record_event(store, event)
    again = dhrithi.record_event(store, event)
    changed = dhrithi.record_event(store, resent)
    expect(
        (first.status, again.status, changed.status) == ("accepted", "duplicate", "conflict"),
        "accepted, duplicate, conflict",
    )
    expect(len(store.events()) == 1 and len(store.conflicts()) == 1, "one event, one conflict")
    return {
        "event": event,
        "resent": resent,
        "first": first,
        "again": again,
        "changed": changed,
        "store": store,
    }


@figure("ev-redelivery")
def ev_redelivery() -> str:
    r = _redelivery_runs()
    ev, rs = r["event"], r["resent"]
    first, again, changed = r["first"], r["again"], r["changed"]
    d1 = short_digest(first.delivered_sha256, 8)
    d3 = short_digest(changed.delivered_sha256, 8)
    fig = Figure(
        "ev-redelivery",
        width=960,
        height=470,
        loop=16,
        title="The same event delivered three times is stored once",
        desc=(
            f"Three deliveries of the key ({ev['producer']}, {ev['event_id']}) into the in-memory store of tenant "
            f"acme. Delivery 1 (time {ev['time']}, canonical SHA-256 {first.delivered_sha256}) is {first.status} "
            f"as sequence {first.receipt.sequence}. Delivery 2 has the same bytes and is a {again.status}: "
            f"nothing new is stored. Delivery 3 has the same key but time {rs['time']}, so different bytes "
            f"(SHA-256 {changed.delivered_sha256}); it is a {changed.status}: the first event is kept and "
            f"conflict record {changed.conflict.conflict_id} names both digests."
        ),
    )
    heading(
        fig,
        "One key, three deliveries",
        f"Key ({ev['producer']}, {ev['event_id']}) into tenant acme. Real outcomes of record_event.",
    )
    rows = [
        (
            "Delivery 1",
            f"time {ev['time'][11:]}  sha {d1}",
            first.status,
            "sage",
            f"stored as sequence {first.receipt.sequence}",
        ),
        (
            "Delivery 2",
            f"time {ev['time'][11:]}  sha {d1}",
            again.status,
            "slate",
            "same bytes: nothing new",
        ),
        (
            "Delivery 3",
            f"time {rs['time'][11:]}  sha {d3}",
            changed.status,
            "clay",
            "other bytes: first kept",
        ),
    ]
    for i, (name, detail, status, tone, note) in enumerate(rows):
        c = 150 + i * 95
        t0 = 0.4 + i * 3.0
        fig.add(
            group(
                f"d{i}",
                box(36, c - 38, 320, 76, tone="ochre" if i == 2 else "lapis"),
                text(
                    54, c - 8, name, size=18, weight=700, fill=ink("ochre" if i == 2 else "lapis")
                ),
                text(54, c + 20, detail, size=15, font="mono", fill=P.ink),
            )
        )
        fig.appear(f"d{i}", t0)
        fig.add(group(f"a{i}", arrow(362, c, 410, c, stroke=P.slate, width=2.5)))
        fig.appear(f"a{i}", t0 + 0.6)
        fig.add(
            group(
                f"o{i}",
                pill(418, c - 8, status, tone=tone, size=16),
                text(418, c + 28, note, size=14, fill=P.muted),
            )
        )
        fig.pop(f"o{i}", t0 + 1.0)
        end = 418 + pill_width(status, size=16)
        fig.add(
            group(
                f"s{i}",
                arrow(
                    end + 8,
                    c - 8,
                    652,
                    c - 8,
                    stroke=strong_of(tone),
                    width=2,
                    dash="5 5" if i else None,
                ),
            )
        )
        fig.appear(f"s{i}", t0 + 1.4)

    sx = 660
    fig.add(box(sx, 108, 264, 300, tone="slate"))
    fig.add(text(sx + 18, 140, "Store, tenant acme", size=18, weight=700, fill=ink("slate")))
    fig.add(text(sx + 18, 172, "decision_events", size=15, fill=P.muted))
    fig.add(
        group(
            "row1",
            rect(sx + 12, 182, 240, 58, fill=P.surface, stroke=P.sage, width=1.5, rx=8),
            text(
                sx + 22,
                204,
                f"seq {first.receipt.sequence}  {ev['event_id']}  {d1}",
                size=15,
                font="mono",
            ),
            text(sx + 22, 228, f"time {ev['time'][11:]}", size=15, font="mono", fill=P.muted),
        )
    )
    fig.appear("row1", 1.8)
    fig.add(
        '<g class="dup" opacity="0">'
        + rect(sx + 12, 182, 240, 58, fill="none", stroke=P.ochre, width=3, rx=8)
        + "</g>"
    )
    fig.flash("dup", 4.6, 1.6)
    fig.add(line(sx + 12, 262, sx + 252, 262, stroke=P.line, width=2))
    fig.add(text(sx + 18, 290, "decision_conflicts", size=15, fill=P.muted))
    c = changed.conflict
    fig.add(
        group(
            "row3",
            rect(sx + 12, 300, 240, 82, fill=P.surface, stroke=P.clay, width=1.5, rx=8, dash="6 4"),
            text(
                sx + 22,
                322,
                f"conflict {c.conflict_id} of seq {c.original_sequence}",
                size=15,
                font="mono",
            ),
            text(sx + 22, 346, f"{d3}  {rs['time'][11:]}", size=15, font="mono"),
            text(
                sx + 22,
                370,
                f"original kept: {short_digest(c.original_sha256, 8)}",
                size=15,
                font="mono",
                fill=P.muted,
            ),
        )
    )
    fig.appear("row3", 7.8)
    fig.add(
        text(
            36,
            446,
            "Key: (producer, event_id) in (tenant, deployment scope, schema major). "
            "Same key + same canonical bytes = duplicate.",
            size=15,
            fill=P.muted,
        )
    )
    return fig.render()


def strong_of(tone: str) -> str:
    return {"sage": P.sage, "slate": P.slate, "clay": P.clay}[tone]


def _layers() -> dict[str, Any]:
    check_copies()
    event = ev_load("decision.json")
    other = deep(event)
    other["deployment_id"] = "guide-canary-02"
    out: dict[str, Any] = {}
    with tempfile.TemporaryDirectory(prefix="dhrithi-ev-") as tmp:
        path = Path(tmp) / "evidence.db"
        acme = dhrithi.EvidenceStore.open(path, "acme")
        out["acme"] = dhrithi.record_event(acme, event)
        try:
            dhrithi.EvidenceStore.open(path, "acme", "guide-canary-01")
            out["mismatch"] = None
        except dhrithi.StoreError as exc:
            out["mismatch"] = exc.code
        globex = dhrithi.EvidenceStore.open(path, "globex", "guide-canary-01")
        out["globex"] = dhrithi.record_event(globex, event)
        try:
            dhrithi.record_event(globex, other)
            out["scope"] = None
        except dhrithi.StoreError as exc:
            out["scope"] = exc.code
        out["rejection"] = globex.rejections()[0]
        acme.close()
        globex.close()
        db = sqlite3.connect(path)
        out["meta"] = dict(db.execute("SELECT key, value FROM dhrithi_meta"))
        out["modes"] = dict(db.execute("SELECT tenant, mode FROM dhrithi_scope_modes"))
        db.close()
    expect(
        out["mismatch"] == "store_scope_mode_mismatch",
        "pinned handle for an unpinned tenant is refused",
    )
    expect(out["scope"] == "out_of_scope", "pinned store refuses another deployment")
    expect(out["modes"] == {"acme": "unpinned", "globex": "pinned"}, "scope modes recorded")
    return out


@figure("ev-store-layers")
def ev_store_layers() -> str:
    r = _layers()
    a, g = r["acme"].receipt, r["globex"].receipt
    meta = r["meta"]
    fig = Figure(
        "ev-store-layers",
        width=960,
        height=560,
        loop=14,
        title="The layers of an evidence store: file, tenant, scope mode, namespace, key",
        desc=(
            f"One SQLite file, format {meta['format']} version {meta['format_version']}, holds two tenants. "
            f"Tenant acme is {r['modes']['acme']}: its namespace is (acme, {a.deployment_scope}, {a.schema_major}) "
            f"and event {a.event_id} is sequence {a.sequence}. Tenant globex is {r['modes']['globex']} to "
            f"{g.deployment_scope}: namespace (globex, {g.deployment_scope}, {g.schema_major}), the same event is "
            f"sequence {g.sequence}. A pinned handle for acme is refused with {r['mismatch']}; an event from "
            f"guide-canary-02 into globex is refused with {r['scope']} and logged with its raw SHA-256."
        ),
    )
    heading(
        fig,
        "What a store is made of",
        "One file, tenants inside it, a namespace per scope, a key per event.",
    )
    fig.add(box(36, 100, 888, 330, tone="slate"))
    fig.add(
        text(
            56,
            130,
            f"evidence.db  ·  format {meta['format']}, version {meta['format_version']}",
            size=17,
            weight=700,
            fill=ink("slate"),
            font="mono",
        )
    )
    for i, (tenant, rec, mode) in enumerate(
        (("acme", a, r["modes"]["acme"]), ("globex", g, r["modes"]["globex"]))
    ):
        x = 60 + i * 434
        cls = f"t{i}"
        mode_line = (
            "mode: unpinned (scope *)"
            if mode == "unpinned"
            else f"mode: pinned to {rec.deployment_scope}"
        )
        fig.add(
            group(
                cls,
                box(x, 150, 406, 256, tone="lapis"),
                text(x + 20, 182, f"tenant {tenant}", size=19, weight=700, fill=ink("lapis")),
                text(x + 20, 210, mode_line, size=15, font="mono", fill=P.ink),
                text(x + 20, 248, "namespace", size=15, fill=P.muted),
                text(
                    x + 20,
                    272,
                    f"({tenant}, {rec.deployment_scope}, {rec.schema_major})",
                    size=15,
                    font="mono",
                    fill=P.ink,
                ),
            )
        )
        fig.appear(cls, 0.5 + i * 2.2)
        k = f"k{i}"
        fig.add(
            group(
                k,
                rect(x + 20, 292, 366, 92, fill=P.surface, stroke=P.sage, width=1.5, rx=10),
                text(x + 36, 318, "key", size=15, fill=P.muted),
                text(x + 36, 342, f"({rec.producer}, {rec.event_id})", size=15, font="mono"),
                text(
                    x + 36,
                    368,
                    f"sequence {rec.sequence}  ·  {short_digest(rec.payload_sha256, 8)}",
                    size=15,
                    font="mono",
                    fill=ink("sage"),
                ),
            )
        )
        fig.appear(k, 1.3 + i * 2.2)
    rej = r["rejection"]
    refusals = [
        ("pinned handle for tenant acme", f"StoreError {r['mismatch']}"),
        (
            "event from guide-canary-02 into globex",
            f"{r['scope']}, logged: raw_sha256 {short_digest(rej.raw_sha256, 8)}",
        ),
    ]
    for i, (what, res) in enumerate(refusals):
        y = 470 + i * 40
        cls = f"r{i}"
        fig.add(
            group(
                cls,
                cross(50, y - 5),
                text(72, y, what, size=16),
                text(924, y, res, size=15, font="mono", fill=ink("clay"), anchor="end", weight=600),
            )
        )
        fig.appear(cls, 5.4 + i * 1.2)
    return fig.render()


@explainer("ev/redelivery")
def ev_redelivery_explainer() -> dict[str, Any]:
    check_copies()
    event = ev_load("decision.json")
    resent = ev_load("decision-resent.json")

    def outcome_json(o: Any) -> str:
        d = plain(o)
        return cli_json({k: d[k] for k in ("status", "receipt", "delivered_sha256", "conflict")})

    def counts(store: Any) -> list[dict[str, Any]]:
        return [
            {"label": "events stored", "value": str(len(store.events())), "tone": "info"},
            {"label": "conflict records", "value": str(len(store.conflicts())), "tone": "info"},
            {"label": "rejections logged", "value": str(len(store.rejections())), "tone": "info"},
        ]

    tones = {"accepted": "ok", "duplicate": "focus", "conflict": "fail"}

    def run(store: Any, ev: Any, label: str, title: str, text_: str) -> dict[str, Any]:
        o = dhrithi.record_event(store, ev)
        return {
            "title": title,
            "text": text_,
            "rows": [
                {"label": label, "value": o.status.value, "tone": tones[o.status.value]},
                *counts(store),
            ],
            "output": outcome_json(o),
            "outputLabel": "dhrithi.record_event(store, event) returned (as the CLI prints it)",
        }

    s1 = dhrithi.EvidenceStore.memory("acme")
    same = [
        run(
            s1,
            event,
            "delivery 1",
            "First delivery",
            "The key (fixture-runtime, evt-004) is new in tenant acme, so the event is stored as sequence 1.",
        ),
        run(
            s1,
            event,
            "delivery 2",
            "The same bytes again",
            "A retry after a lost acknowledgement. Same key, same canonical digest: a duplicate. "
            "The receipt is the original one (sequence 1) and nothing new is stored.",
        ),
    ]
    s2 = dhrithi.EvidenceStore.memory("acme")
    changed = [
        run(
            s2, event, "delivery 1", "First delivery", "The original event is stored as sequence 1."
        ),
        run(
            s2,
            resent,
            "delivery 2",
            "Same key, different content",
            "decision-resent.json has the same producer and event_id, but its time is 00:00:10Z instead of "
            "00:00:09Z. The canonical digest differs, so this is a conflict: the first event stays, and a "
            "conflict record names both digests.",
        ),
    ]
    s3 = dhrithi.EvidenceStore.memory("acme", "guide-canary-02")
    try:
        dhrithi.record_event(s3, event)
        code = None
    except dhrithi.StoreError as exc:
        code, message = exc.code, exc.message
    expect(code == "out_of_scope", "pinned store refuses another deployment")
    rej = s3.rejections()[0]
    pinned = [
        {
            "title": "Event from another deployment",
            "text": "The store handle is pinned to guide-canary-02, and the event says guide-canary-01. "
            "record_event raises StoreError; the store keeps the reason code and the SHA-256 of the raw "
            "delivery, never the payload.",
            "rows": [
                {"label": "delivery 1", "value": "refused: " + code, "tone": "fail"},
                *counts(s3),
            ],
            "output": cli_json({"code": code, "message": message})
            + "\n\nrejection log:\n"
            + cli_json(plain(rej)),
            "outputLabel": "the StoreError, then store.rejections()[0]",
        }
    ]
    return {
        "kind": "stepper",
        "title": "Redelivery, step by step",
        "intro": "Pick what arrives, then step through the deliveries. Every outcome below was recorded from a "
        "real call to dhrithi.record_event on the files in examples/evidence/data/.",
        "source": source("ev_store.py"),
        "rowsLabel": ["Delivery", "Outcome"],
        "scenarios": [
            {
                "id": "same",
                "label": "The same event twice",
                "summary": "accepted, then duplicate",
                "steps": same,
                "input": cli_json(event),
                "inputLabel": "data/decision.json",
            },
            {
                "id": "changed",
                "label": "A changed copy",
                "summary": "accepted, then conflict",
                "steps": changed,
                "input": cli_json(resent),
                "inputLabel": "data/decision-resent.json",
            },
            {
                "id": "pinned",
                "label": "Wrong deployment",
                "summary": "refused: out_of_scope",
                "steps": pinned,
            },
        ],
    }
