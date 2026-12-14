"""Budget ledger figure and explainer: two workers reserving against one ceiling, a refused reservation, a replay,
and a new epoch fencing off an old worker; then settling attempts.

The runs are the ones examples/evidence/two_workers_budget.py and settle_attempts.py make.
"""

from __future__ import annotations

import dataclasses
from typing import Any

from ev_common import cli_json, request, settle, source
from palette import P
from registry import explainer, figure
from svgkit import (
    Figure,
    box,
    cross,
    expect,
    group,
    heading,
    ink,
    rect,
    short_digest,
    text,
    tick,
)

import dhrithi

ATTEMPTS = [
    (1, "worker-a", "lease-a"),
    (2, "worker-b", "lease-b"),
    (3, "worker-a", "lease-a"),
    (4, "worker-b", "lease-b"),
]


def _two_workers() -> dict[str, Any]:
    store = dhrithi.EvidenceStore.memory("acme")
    epochs = {
        lease: dhrithi.grant_epoch(store, "guide-17", lease) for lease in ("lease-a", "lease-b")
    }
    outs = [dhrithi.reserve(store, request(n, w, lease, 1)) for n, w, lease in ATTEMPTS]
    replay = dhrithi.reserve(store, request(1, "worker-a", "lease-a", 1, second=9))
    other = dhrithi.reserve(
        store, dataclasses.replace(request(1, "worker-a", "lease-a", 1), operation="search")
    )
    epoch2 = dhrithi.grant_epoch(store, "guide-17", "lease-a")
    fenced = dhrithi.reserve(store, request(5, "worker-a", "lease-a", 1))
    expect(
        [o.status for o in outs] == ["admitted", "admitted", "admitted", "rejected"],
        "3 admitted, 4th rejected",
    )
    expect(
        replay.status == "replay" and other.status == "identity_conflict",
        "replay and identity conflict",
    )
    expect(
        epoch2 == 2 and fenced.status == "fenced" and fenced.reason == "stale_epoch",
        "old epoch fenced",
    )
    return {
        "store": store,
        "epochs": epochs,
        "outs": outs,
        "replay": replay,
        "other": other,
        "epoch2": epoch2,
        "fenced": fenced,
    }


@figure("ev-budget-ledger")
def ev_budget_ledger() -> str:
    r = _two_workers()
    outs = r["outs"]
    limit = outs[0].limit_inclusive
    rej, rp, fe = outs[3], r["replay"], r["fenced"]
    fig = Figure(
        "ev-budget-ledger",
        width=960,
        height=560,
        loop=18,
        title="Two workers reserve against one budget; the fourth attempt is refused and an old epoch is fenced",
        desc=(
            f"Run guide-17 allows at most {limit} reserved retrieval attempts. worker-a and worker-b each hold a "
            f"lease at epoch 1. Attempts 1 to 3 are {outs[0].status}, {outs[1].status} and {outs[2].status}; used "
            f"goes 0, 1, 2, 3. Attempt 4 by worker-b is {rej.status} ({rej.decision['action']}) and used stays "
            f"{rej.used_after}. Attempt 1 sent again is a {rp.status}: used stays {rp.used}. The same action key "
            f"with another operation is an {r['other'].status}. Then lease-a is granted epoch {r['epoch2']}, and "
            f"the old worker-a's attempt 5 at epoch 1 is {fe.status} with reason {fe.reason}."
        ),
    )
    heading(
        fig,
        "Two workers, one budget",
        f"Run guide-17: at most {limit} reserved attempts, shared by every worker.",
    )
    lanes = {"worker-a": 132, "worker-b": 226}
    for w, y in lanes.items():
        lease = "lease-a" if w == "worker-a" else "lease-b"
        fig.add(box(36, y - 32, 228, 64, tone="slate"))
        fig.add(text(54, y - 6, w, size=18, weight=700, fill=ink("slate")))
        fig.add(
            text(
                54,
                y + 18,
                f"{lease} · epoch {r['epochs'][lease]}",
                size=15,
                font="mono",
                fill=P.ink,
            )
        )
    lx, ly = 300, 100
    fig.add(box(lx, ly, 380, 192, tone="ochre"))
    fig.add(text(lx + 20, ly + 32, "Root-run ledger", size=18, weight=700, fill=ink("ochre")))
    fig.add(
        text(
            lx + 360,
            ly + 32,
            f"limit_inclusive {limit}",
            size=15,
            font="mono",
            anchor="end",
            fill=P.ink,
        )
    )
    for i, o in enumerate(outs[:3]):
        n, w, _ = ATTEMPTS[i]
        x = lx + 20 + i * 116
        fig.add(
            rect(x, ly + 52, 104, 84, fill=P.surface, stroke=P.ochre, width=1.5, rx=10, dash="5 4")
        )
        cls = f"slot{i}"
        fig.add(
            group(
                cls,
                rect(x, ly + 52, 104, 84, fill=P.sage_soft, stroke=P.sage, width=2, rx=10),
                text(
                    x + 52, ly + 84, f"#{n}", size=20, weight=700, anchor="middle", fill=ink("sage")
                ),
                text(x + 52, ly + 110, w, size=15, anchor="middle", font="mono", fill=P.ink),
                text(x + 52, ly + 128, o.status.value, size=13, anchor="middle", fill=P.muted),
            )
        )
        fig.pop(cls, 0.8 + i * 1.2)
    fig.add(
        group(
            "used",
            text(
                lx + 20,
                ly + 170,
                f"used {outs[2].used_after} of {limit}",
                size=17,
                weight=700,
                font="mono",
                fill=ink("ochre"),
            ),
            text(lx + 360, ly + 170, "one transaction each", size=14, anchor="end", fill=P.muted),
        )
    )
    fig.appear("used", 3.4)
    fig.add(
        group(
            "rej",
            cross(714, 160),
            text(
                732, 152, f"#4 worker-b: {rej.status.value}", size=17, weight=700, fill=ink("clay")
            ),
            text(732, 176, rej.decision["action"], size=14, font="mono", fill=P.ink),
            text(732, 200, f"used stays {rej.used_after}", size=14, fill=P.muted),
            text(
                732,
                222,
                f"decision {short_digest(rej.decision_id, 12)}",
                size=14,
                font="mono",
                fill=P.muted,
            ),
        )
    )
    fig.pop("rej", 4.8)

    fig.add(rect(36, 318, 888, 218, fill=P.surface, stroke=P.line, width=1.5, rx=12))
    fig.add(
        text(56, 350, "Retries, conflicts and a replaced worker", size=18, weight=700, font="serif")
    )
    rows = [
        (
            "ok",
            "worker-a sends attempt 1 again (lost acknowledgement)",
            f"{rp.status.value}, used {rp.used}",
            "sage",
        ),
        ("bad", "attempt 1's action key with operation search", r["other"].status.value, "clay"),
        ("ok", "lease-a handed to a replacement worker", f"epoch {r['epoch2']} granted", "sage"),
        (
            "bad",
            "old worker-a, epoch 1, reserves attempt 5",
            f"{fe.status.value} ({fe.reason}), used {fe.used}",
            "clay",
        ),
    ]
    for i, (kind, what, res, tone) in enumerate(rows):
        y = 390 + i * 38
        mark = tick(70, y - 5) if kind == "ok" else cross(70, y - 5)
        cls = f"b{i}"
        fig.add(
            group(
                cls,
                mark,
                text(94, y, what, size=16),
                text(904, y, res, size=15, font="mono", anchor="end", weight=600, fill=ink(tone)),
            )
        )
        fig.appear(cls, 6.2 + i * 1.1)
    return fig.render()


def _out_json(o: Any) -> str:
    d = {
        k: (v.value if hasattr(v, "value") else v) for k, v in o.__dict__.items() if k != "decision"
    }
    return cli_json(d)


@explainer("ev/budget-ledger")
def ev_budget_explainer() -> dict[str, Any]:
    # Scenario 1: two workers, one ceiling.
    store = dhrithi.EvidenceStore.memory("acme")
    states: dict[str, str] = {}
    epochs: dict[str, int] = {}

    def rows(used: int | None, focus: str | None = None) -> list[dict[str, Any]]:
        out = [
            {
                "label": "used / limit",
                "value": f"{used} / 3",
                "tone": "focus" if used == 3 else "info",
            }
        ]
        for n in range(1, 5):
            st = states.get(str(n))
            tone = {"reserved": "ok", "rejected": "fail"}.get(st or "", "wait")
            if focus == str(n) and st == "reserved":
                tone = "ok"
            out.append({"label": f"attempt {n}", "value": st or "not asked", "tone": tone})
        out.append(
            {
                "label": "lease-a epoch",
                "value": str(epochs.get("lease-a", "none")),
                "tone": "focus" if epochs.get("lease-a") == 2 else "info",
            }
        )
        return out

    steps: list[dict[str, Any]] = []
    for lease in ("lease-a", "lease-b"):
        epochs[lease] = dhrithi.grant_epoch(store, "guide-17", lease)
    steps.append(
        {
            "title": "Grant the leases",
            "text": "Each worker holds a lease on run guide-17. Granting gives each lease its first fencing epoch, 1.",
            "rows": rows(0),
            "output": cli_json({"lease-a": epochs["lease-a"], "lease-b": epochs["lease-b"]}),
            "outputLabel": "dhrithi.grant_epoch(store, 'guide-17', lease) returned",
        }
    )
    texts = {
        1: "worker-a reserves attempt 1 before sending it. 0 + 1 <= 3, so it is admitted and used becomes 1.",
        2: "worker-b reserves attempt 2 against the same ledger: 1 + 1 <= 3, admitted.",
        3: "worker-a reserves attempt 3: 2 + 1 <= 3, admitted. The budget is now full.",
        4: "worker-b asks for attempt 4: 3 + 1 > 3, so it is rejected. used does not change, and the rejection "
        "is stored as a decision event with its own ID.",
    }
    for n, w, lease in ATTEMPTS:
        o = dhrithi.reserve(store, request(n, w, lease, 1))
        states[str(n)] = o.state or o.status.value
        steps.append(
            {
                "title": f"Attempt {n} by {w}",
                "text": texts[n],
                "rows": rows(o.used, str(n)),
                "output": _out_json(o),
                "outputLabel": "dhrithi.reserve(store, request) returned (the decision field is left out here)",
            }
        )
    rp = dhrithi.reserve(store, request(1, "worker-a", "lease-a", 1, second=9))
    steps.append(
        {
            "title": "Attempt 1 sent again",
            "text": "worker-a never saw the answer to attempt 1 and sends the same request. Same action key, same "
            "request: a replay. The recorded decision comes back and nothing new is reserved.",
            "rows": rows(rp.used),
            "output": _out_json(rp),
            "outputLabel": "dhrithi.reserve(store, request) returned",
        }
    )
    epochs["lease-a"] = dhrithi.grant_epoch(store, "guide-17", "lease-a")
    steps.append(
        {
            "title": "worker-a is replaced",
            "text": "worker-a stops answering. Its lease is given to a replacement worker, and granting raises "
            "lease-a to epoch 2.",
            "rows": rows(3),
            "output": cli_json(
                {"run_id": "guide-17", "lease_id": "lease-a", "epoch": epochs["lease-a"]}
            ),
            "outputLabel": "dhrithi.grant_epoch(store, 'guide-17', 'lease-a') returned",
        }
    )
    fe = dhrithi.reserve(store, request(5, "worker-a", "lease-a", 1))
    expect(fe.status == "fenced", "old epoch fenced")
    steps.append(
        {
            "title": "The old worker wakes up",
            "text": "The old worker-a, still at epoch 1, tries to reserve attempt 5. Its epoch is below the lease's "
            "highest, so the request is fenced. Nothing is reserved.",
            "rows": rows(fe.used),
            "output": _out_json(fe),
            "outputLabel": "dhrithi.reserve(store, request) returned",
        }
    )

    # Scenario 2: settling.
    s2 = dhrithi.EvidenceStore.memory("acme")
    for n in (1, 2, 3):
        dhrithi.reserve(s2, request(n, "worker-a", "lease-a", 1))
    plan = [
        (
            1,
            "dispatched",
            "lease-a",
            "The runtime sent attempt 1. Its state moves from reserved to dispatched.",
        ),
        (
            1,
            "timeout",
            "lease-a",
            "Attempt 1 timed out. The attempt was sent, so it stays counted: used is still 3.",
        ),
        (
            1,
            "succeeded",
            "lease-a",
            "A late success report for attempt 1 contradicts the first terminal: refused, "
            "timeout is kept.",
        ),
        (
            2,
            "released",
            "lease-a",
            "Attempt 2 was never sent. Releasing it refunds the slot: used goes to 2.",
        ),
        (3, "dispatched", "lease-a", "Attempt 3 is sent."),
        (3, "released", "lease-a", "A sent attempt cannot be refunded: invalid_state."),
        (
            3,
            "dispatched",
            "lease-b",
            "Another lease may not write for attempt 3: fenced (lease_mismatch).",
        ),
    ]
    st2: dict[int, str] = {1: "reserved", 2: "reserved", 3: "reserved"}
    settle_steps = []
    tones = {"recorded": "ok", "duplicate": "focus"}
    for n, what, lease, txt in plan:
        o = settle(s2, n, what, lease=lease)
        if o.status == "recorded":
            st2[n] = o.state or st2[n]
        settle_steps.append(
            {
                "title": f"Attempt {n}: {what}" + ("" if lease == "lease-a" else f" from {lease}"),
                "text": txt,
                "rows": [
                    {
                        "label": "result",
                        "value": o.status.value,
                        "tone": tones.get(o.status.value, "fail"),
                    },
                    {"label": "used / limit", "value": f"{o.used} / 3", "tone": "info"},
                    *[
                        {"label": f"attempt {k}", "value": v, "tone": "info"}
                        for k, v in sorted(st2.items())
                    ],
                ],
                "output": _out_json(o),
                "outputLabel": "dhrithi.observe(store, settlement(...)) returned",
            }
        )
    a4 = dhrithi.reserve(s2, request(4, "worker-a", "lease-a", 1))
    settle_steps.append(
        {
            "title": "Attempt 4 fits again",
            "text": "Because attempt 2's slot was refunded, attempt 4 is admitted: 2 + 1 <= 3.",
            "rows": [
                {"label": "result", "value": a4.status.value, "tone": "ok"},
                {"label": "used / limit", "value": f"{a4.used} / 3", "tone": "focus"},
            ],
            "output": _out_json(a4),
            "outputLabel": "dhrithi.reserve(store, request) returned",
        }
    )
    return {
        "kind": "stepper",
        "title": "The budget ledger with two workers",
        "intro": "Step through one root run. Every number below was recorded from real calls to dhrithi.reserve, "
        "dhrithi.observe and dhrithi.grant_epoch on an in-memory store.",
        "source": source("ev_budget.py"),
        "rowsLabel": ["Ledger", "State"],
        "scenarios": [
            {
                "id": "two-workers",
                "label": "Two workers, one ceiling",
                "summary": "3 admitted, 1 rejected, 1 fenced",
                "steps": steps,
            },
            {
                "id": "settle",
                "label": "Settling attempts",
                "summary": "dispatch, timeout, release, refusals",
                "steps": settle_steps,
            },
        ],
    }
