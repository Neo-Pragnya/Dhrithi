"""Capability-binding and regression-case figures.

Inputs: examples/evidence/data/bind-request.json and regression-candidate.json, as used by
examples/evidence/capability_binding.py and regression_case.py.
"""

from __future__ import annotations

from typing import Any

from ev_common import ev_load
from palette import P
from registry import figure
from svgkit import (
    Figure,
    box,
    circle,
    cross,
    expect,
    group,
    heading,
    ink,
    line,
    pill,
    rect,
    short_digest,
    text,
    tick,
)

import dhrithi


@figure("ev-capability-binding")
def ev_capability_binding() -> str:
    req = ev_load("bind-request.json")
    res = dhrithi.bind_capability(req)
    raw = {b["grant_id"]: b for b in res.to_json()["bindings"]}
    a, b = res.bindings
    expect((a.status, b.status) == ("bound", "rejected"), "grant-a bound, grant-b rejected")
    expect(b.missing_scopes == ("feedback.read",), "grant-b lacks feedback.read")
    pins, art = req["pins"], req["artifact"]
    ops = art["operations"]
    fig = Figure(
        "ev-capability-binding",
        width=960,
        height=560,
        loop=16,
        title="One pinned capability, two grants: one bound, one rejected for a missing scope",
        desc=(
            f"The pinned capability {pins['capability_id']} (SHA-256 starting {pins['capability_sha256'][:12]}, "
            f"protocol {pins['protocol_major']}) has a mandatory operation {ops[0]['operation_id']} needing "
            f"{' and '.join(ops[0]['requires_scopes'])}, and an optional operation {ops[1]['operation_id']} needing "
            f"{ops[1]['requires_scopes'][0]}. Grant {a.grant_id} gives {', '.join(a.granted_scopes)}: {a.status}, "
            f"bound operations {', '.join(a.bound_operations)}; the optional operation is not bound. Grant "
            f"{b.grant_id} gives only {', '.join(b.granted_scopes)}: {b.status} with reason "
            f"{b.reasons[0].code} for scope {b.reasons[0].detail['scope']} of {b.reasons[0].detail['operation']}."
        ),
    )
    heading(
        fig, "Who may do what", "Each grant is bound or rejected on its own; every reason is kept."
    )
    fig.add(box(36, 104, 400, 420, tone="lapis"))
    fig.add(text(56, 136, "Pinned capability", size=18, weight=700, fill=ink("lapis")))
    fig.add(text(56, 164, pins["capability_id"], size=16, font="mono"))
    fig.add(
        text(56, 188, f"sha256 {short_digest(pins['capability_sha256'], 12)}", size=15, font="mono")
    )
    fig.add(
        text(
            56,
            212,
            f"protocol {pins['protocol_major']} · bundle {short_digest(pins['bundle_sha256'], 8)}",
            size=15,
            font="mono",
        )
    )
    fig.add(text(56, 250, "operations", size=15, fill=P.muted))
    for i, op in enumerate(ops):
        y = 266 + i * 108
        fig.add(
            rect(
                56,
                y,
                360,
                92,
                fill=P.surface,
                stroke=P.lapis if op["mandatory"] else P.slate,
                width=1.5,
                rx=10,
                dash=None if op["mandatory"] else "5 4",
            )
        )
        fig.add(text(72, y + 28, op["operation_id"], size=16, weight=700, font="mono"))
        fig.add(
            text(
                400,
                y + 28,
                "mandatory" if op["mandatory"] else "optional",
                size=14,
                anchor="end",
                fill=P.muted,
            )
        )
        fig.add(text(72, y + 56, "needs " + ", ".join(op["requires_scopes"]), size=15, font="mono"))
        fig.add(
            text(
                72,
                y + 78,
                "runtime supports it"
                if op["operation_id"] in req["runtime"]["operations"]
                else "runtime lacks it",
                size=14,
                fill=P.muted,
            )
        )
    for gi, bnd in enumerate((a, b)):
        y0 = 104 + gi * 216
        ok = bnd.status == "bound"
        tone = "sage" if ok else "clay"
        cls = f"g{gi}"
        nb = raw[bnd.grant_id]["not_bound_operations"]
        parts = [
            box(472, y0, 452, 204, tone=tone, dash=not ok),
            text(492, y0 + 32, bnd.grant_id, size=18, weight=700, fill=ink(tone)),
            text(492, y0 + 60, "scopes " + ", ".join(bnd.granted_scopes), size=15, font="mono"),
        ]
        if bnd.bound_operations:
            parts.append(
                text(
                    492,
                    y0 + 90,
                    "bound: " + ", ".join(bnd.bound_operations),
                    size=15,
                    font="mono",
                    fill=ink("sage"),
                )
            )
        else:
            parts.append(text(492, y0 + 90, "bound: none", size=15, font="mono", fill=ink("clay")))
        for k, n in enumerate(nb):
            kind = "mandatory" if n["mandatory"] else "optional"
            parts.append(
                text(
                    492,
                    y0 + 120 + k * 40,
                    f"not bound: {n['operation']}",
                    size=14,
                    font="mono",
                    fill=P.muted,
                )
            )
            parts.append(
                text(
                    508,
                    y0 + 140 + k * 40,
                    f"{kind}, missing {', '.join(n['missing_scopes'])}",
                    size=14,
                    font="mono",
                    fill=P.muted,
                )
            )
        fig.add(group(cls, *parts))
        fig.appear(cls, 1.0 + gi * 3.0)
        st = f"s{gi}"
        reason = "" if ok else f"  {bnd.reasons[0].code}"
        fig.add(group(st, pill(640, y0 + 28, bnd.status.value + reason, tone=tone, size=15)))
        fig.pop(st, 2.0 + gi * 3.0)
        fig.add(group(f"l{gi}", line(436, 300, 466, y0 + 96, stroke=P.slate, width=2, dash="4 4")))
        fig.appear(f"l{gi}", 0.8 + gi * 3.0)
    return fig.render()


@figure("ev-regression-oracle")
def ev_regression_oracle() -> str:
    cand = ev_load("regression-candidate.json")
    case = dhrithi.sanitize_candidate(cand)
    inp = case.to_json()["input"]
    events = inp["events"]
    deadline = inp["rules"]["deadline_s"]
    strict = dhrithi.evaluate_case(case, {"kind": "full_recovery", "expected": "fail"})
    loose = dhrithi.evaluate_case(case, {"kind": "recovery_attempted", "expected": "pass"})
    fixed_events = [dict(events[0]), dict(events[1], second=9)]
    fixed = dhrithi.evaluate_case(
        case,
        {"kind": "full_recovery", "expected": "pass", "layer": "product_behavior"},
        candidate={"candidate_id": "late-fix", "events": fixed_events},
    )
    expect(
        strict.verdict == "fail" and "after_deadline" in strict.reasons,
        "late mirror fails full_recovery",
    )
    expect(
        loose.verdict == "pass" and fixed.verdict == "pass",
        "loose check passes; fixed product passes",
    )
    fig = Figure(
        "ev-regression-oracle",
        width=960,
        height=560,
        loop=16,
        title="A late mirror answer: the strict oracle fails it, the loose check passes it, a fixed product passes",
        desc=(
            f"Case {case.case_id}: the primary tool times out at {events[0]['second']} s; the mirror returns "
            f"revision {events[1]['revision']} section {events[1]['section']} at {events[1]['second']} s; the deadline "
            f"is {deadline} s. The full_recovery oracle gives {strict.verdict} with reasons "
            f"{', '.join(strict.reasons)} (expected fail, so holds {strict.holds}). The recovery_attempted check gives "
            f"{loose.verdict}. A fixed product whose mirror answers at 9 s gives {fixed.verdict} under full_recovery."
        ),
    )
    heading(
        fig,
        "Did we break something that worked?",
        f"Case {case.case_id}, sanitized from incident "
        f"{case.to_json()['lineage']['incident_ids'][0]}; input_sha256 {case.input_sha256[:12]}…",
    )
    x0, k = 96, 16.0  # 16 px per second, 0..50 s

    def axis(y: float, label: str) -> None:
        fig.add(text(36, y - 34, label, size=16, weight=700))
        fig.add(line(x0, y, x0 + 50 * k, y, stroke=P.slate, width=2))
        for s in range(0, 51, 10):
            fig.add(line(x0 + s * k, y - 5, x0 + s * k, y + 5, stroke=P.slate, width=1.5))
            fig.add(text(x0 + s * k, y + 24, f"{s} s", size=13, anchor="middle", fill=P.muted))
        dx = x0 + deadline * k
        # short, so it marks the axis without running through the event labels above it
        fig.add(line(dx, y - 10, dx, y + 10, stroke=P.ochre, width=2.5, dash="5 4"))
        fig.add(
            text(
                dx,
                y + 44,
                f"deadline {deadline} s",
                size=14,
                fill=ink("ochre"),
                weight=600,
                anchor="middle",
            )
        )

    def mark(y: float, ev: dict[str, Any], cls: str, at: float, below: bool = False) -> None:
        x = x0 + ev["second"] * k
        failed = ev["result"] in ("timeout", "error")
        late = ev["second"] > deadline
        fill = P.clay if failed or late else P.sage
        label = f"{ev['tool']} {ev['result']} @{ev['second']}s"
        anchor = "end" if x > x0 + 40 * k else "start"
        fig.add(
            group(
                cls,
                circle(x, y, 8, fill=fill),
                text(
                    x + (-12 if anchor == "end" else 12),
                    y + 44 if below else y - 14,
                    label,
                    size=14,
                    font="mono",
                    anchor=anchor,
                ),
            )
        )
        fig.pop(cls, at)

    y1 = 170
    axis(y1, "Historical trace (what happened in the incident)")
    mark(y1, events[0], "e0", 0.6)
    mark(y1, events[1], "e1", 1.6)
    y2 = 300
    axis(y2, "Candidate: the fixed product, same case")
    mark(y2, fixed_events[0], "f0", 5.6)
    mark(y2, fixed_events[1], "f1", 6.4, below=True)

    rows = [
        ("full_recovery on the trace", strict, f"fail: {', '.join(strict.reasons)}", "clay", 2.6),
        (
            "recovery_attempted on the trace",
            loose,
            "pass: an attempt followed the failure",
            "sage",
            3.6,
        ),
        ("full_recovery on the fixed product", fixed, "pass", "sage", 7.4),
    ]
    fig.add(rect(36, 372, 888, 150, fill=P.surface, stroke=P.line, width=1.5, rx=12))
    for i, (what, ev, res, tone, at) in enumerate(rows):
        y = 408 + i * 42
        cls = f"r{i}"
        m = tick(60, y - 5) if tone == "sage" else cross(60, y - 5)
        fig.add(
            group(
                cls,
                m,
                text(82, y, what, size=16),
                text(
                    904,
                    y,
                    f"{res} · holds {ev.holds}",
                    size=15,
                    font="mono",
                    anchor="end",
                    weight=600,
                    fill=ink(tone),
                ),
            )
        )
        fig.appear(cls, at)
    return fig.render()
