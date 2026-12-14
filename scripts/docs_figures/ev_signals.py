"""Observation-window and SLO figures: a counter reset inside a window, and burn rates against a threshold.

Inputs are examples/evidence/data/window-reset.json, slo-alert.json and the variations
examples/evidence/observation_window.py and slo_burn.py make.
"""

from __future__ import annotations

from typing import Any

from ev_common import deep, ev_load
from palette import P
from registry import figure
from svgkit import Figure, box, expect, group, heading, ink, line, pill, rect, text

import dhrithi


@figure("ev-counter-reset")
def ev_counter_reset() -> str:
    w = ev_load("window-reset.json")
    p = dhrithi.project_window(w)
    rq, er = w["requests"], w["errors"]
    seg_a = rq["reset"]["value_before_reset"] - rq["start"]["value"]
    seg_b = rq["end"]["value"]
    expect(
        p.status == "measured" and p.requests_delta == seg_a + seg_b,
        "reset delta = (before - start) + end",
    )
    expect(
        p.errors_delta
        == er["reset"]["value_before_reset"] - er["start"]["value"] + er["end"]["value"],
        "errors",
    )
    bare = deep(w)
    del bare["requests"]["reset"]
    del bare["errors"]["reset"]
    q = dhrithi.project_window(bare)
    expect(q.status == "incomplete" and q.requests_delta is None, "no reset details -> incomplete")
    ef, rate = p.error_fraction, p.request_rate_per_s
    fig = Figure(
        "ev-counter-reset",
        width=960,
        height=540,
        loop=16,
        title="A counter that restarted inside an observation window",
        desc=(
            f"Window {w['window_id']} runs from {w['start']} to {w['end']}. The request counter reads "
            f"{rq['start']['value']} at the start, reached {rq['reset']['value_before_reset']}, restarted from zero "
            f"and reads {rq['end']['value']} at the end. With the reset declared, the delta is "
            f"({rq['reset']['value_before_reset']} - {rq['start']['value']}) + {rq['end']['value']} = "
            f"{p.requests_delta}. Errors: ({er['reset']['value_before_reset']} - {er['start']['value']}) + "
            f"{er['end']['value']} = {p.errors_delta}. Status {p.status}, error fraction "
            f"{ef.numerator}/{ef.denominator} = {ef.reduced}, request rate {rate.reduced} per second. The same "
            f"readings without the reset details give status {q.status} with {q.issues[0]}."
        ),
    )
    heading(
        fig,
        "A counter that restarted inside the window",
        f"Window {w['window_id']}: {w['start'][11:16]} to {w['end'][11:16]} UTC. The reset is declared, its time is not.",
    )
    # readings
    readings = [
        ("start", rq["start"]["value"], "lapis"),
        ("before reset", rq["reset"]["value_before_reset"], "ochre"),
        ("restart", 0, "slate"),
        ("end", rq["end"]["value"], "lapis"),
    ]
    fig.add(text(36, 128, "requests counter", size=16, weight=700))
    x = 36
    for i, (label, value, tone) in enumerate(readings):
        cls = f"rd{i}"
        s = f"{label} {value}"
        fig.add(group(cls, pill(x, 160, s, tone=tone, size=15)))
        fig.appear(cls, 0.4 + i * 0.7)
        x += len(s) * 9 + 20 + 34
        if i < 3:
            fig.add(group(f"ar{i}", text(x - 26, 165, "→", size=18, fill=P.muted)))
            fig.appear(f"ar{i}", 0.7 + i * 0.7)
    # bars: 3 px per request
    k = 3.0
    bx, by = 36, 214
    fig.add(rect(bx, by, (seg_a + seg_b) * k, 40, fill="none", stroke=P.line, width=1.5, rx=6))
    fig.add(
        group("ba", rect(bx, by, seg_a * k, 40, fill=P.sage_soft, stroke=P.sage, width=2, rx=6))
    )
    fig.grow("ba", 3.4, 1.0)
    fig.add(
        group(
            "bb",
            rect(bx + seg_a * k, by, seg_b * k, 40, fill=P.sage_soft, stroke=P.sage, width=2, rx=6),
        )
    )
    fig.grow("bb", 4.6, 0.8)
    fig.add(
        group(
            "bl",
            text(
                bx + seg_a * k / 2,
                by + 26,
                f"{rq['reset']['value_before_reset']} - {rq['start']['value']} = {seg_a}",
                size=15,
                anchor="middle",
                font="mono",
                fill=ink("sage"),
            ),
            text(
                bx + seg_a * k + seg_b * k / 2,
                by + 26,
                f"{seg_b}",
                size=15,
                anchor="middle",
                font="mono",
                fill=ink("sage"),
            ),
            text(
                bx + (seg_a + seg_b) * k + 16,
                by + 26,
                f"requests_delta {p.requests_delta}",
                size=17,
                weight=700,
                font="mono",
                fill=ink("sage"),
            ),
        )
    )
    fig.appear("bl", 5.4)
    fig.add(
        group(
            "err",
            text(36, 296, "errors counter", size=16, weight=700),
            text(
                36,
                324,
                f"start {er['start']['value']}, before reset {er['reset']['value_before_reset']}, end {er['end']['value']}"
                f":  ({er['reset']['value_before_reset']} - {er['start']['value']}) + {er['end']['value']}"
                f" = errors_delta {p.errors_delta}",
                size=15,
                font="mono",
            ),
        )
    )
    fig.appear("err", 6.2)
    # result card
    fig.add(
        group(
            "res",
            box(36, 352, 560, 160, tone="sage"),
            text(56, 384, f"status {p.status}", size=18, weight=700, font="mono", fill=ink("sage")),
            text(
                56,
                414,
                f"error_fraction {ef.numerator}/{ef.denominator}, reduced {ef.reduced}",
                size=15,
                font="mono",
            ),
            text(
                56,
                440,
                f"decimal: {ef.decimal if ef.decimal is not None else 'null (does not terminate)'}",
                size=15,
                font="mono",
            ),
            text(
                56,
                466,
                f"request_rate_per_s {rate.numerator}/{rate.denominator} = {rate.reduced}",
                size=15,
                font="mono",
            ),
            text(56, 492, f"consumer_state {p.consumer_state}", size=15, font="mono"),
        )
    )
    fig.appear("res", 7.2)
    fig.add(
        group(
            "cmp",
            box(620, 352, 304, 160, tone="clay", dash=True),
            text(640, 384, "Without reset details", size=17, weight=700, fill=ink("clay")),
            text(640, 412, "same readings, no reset field:", size=15, fill=P.ink),
            text(
                640, 440, f"status {q.status}", size=15, font="mono", fill=ink("clay"), weight=600
            ),
            text(640, 466, q.issues[0], size=14, font="mono"),
            text(640, 492, "deltas null, never guessed", size=15, fill=P.muted),
        )
    )
    fig.appear("cmp", 8.4)
    return fig.render()


def _alert(base: dict[str, Any], **changes: Any) -> Any:
    a = deep(base)
    for path, value in changes.items():
        win, field = path.split("__")
        if win == "policy":
            a["policy"][field] = value
        else:
            a[win][field] = value
    return dhrithi.evaluate_alert(a)


@figure("ev-slo-burn")
def ev_slo_burn() -> str:
    base = ev_load("slo-alert.json")
    th = base["policy"]["short_threshold"]
    fast = _alert(base)
    rec_both = _alert(base, short__bad=1)
    rec_either = _alert(base, short__bad=1, policy__require="either")
    edge = _alert(base, long__eligible=10000, long__bad=144)
    expect(
        fast.condition == "firing"
        and rec_both.condition == "clear"
        and rec_either.condition == "firing",
        "firing, clear (both), firing (either)",
    )
    expect(
        edge.long.burn_rate.decimal == th and edge.long_breach is True,
        "burn equal to threshold is a breach",
    )
    fig = Figure(
        "ev-slo-burn",
        width=960,
        height=550,
        loop=16,
        title="SLO burn rates against an alert threshold",
        desc=(
            f"Objective {base['objective']}, so 1/1000 of eligible requests may be bad. Policy "
            f"{base['policy']['policy_id']} version {base['policy']['version']}, threshold {th} on both windows. "
            f"Short window 9 bad of 500 burns {fast.short.burn_rate.decimal}; long window 90 of 6000 burns "
            f"{fast.long.burn_rate.decimal}: both breach, condition {fast.condition}. With 1 bad of 500 the short "
            f"window burns {rec_both.short.burn_rate.decimal}: condition {rec_both.condition} under require both, "
            f"{rec_either.condition} under require either. 144 bad of 10000 burns exactly "
            f"{edge.long.burn_rate.decimal}, equal to the threshold, which counts as a breach."
        ),
    )
    heading(
        fig,
        "Burn rate against the threshold",
        f"burn = (bad / eligible) / (1 - {base['objective']}).  Threshold {th}; a burn equal to it breaches.",
    )
    x0, scale = 300, 29.0
    top, bottom = 108, 506
    for v in (0, 5, 10, 15, 20):
        x = x0 + v * scale
        fig.add(line(x, top, x, bottom, stroke=P.line, width=1))
        fig.add(text(x, bottom + 22, str(v), size=14, anchor="middle", fill=P.muted))
    tx = x0 + float(th) * scale
    fig.add(line(tx, top - 6, tx, bottom, stroke=P.ochre, width=2.5, dash="6 4"))
    fig.add(text(tx + 6, top + 6, f"threshold {th}", size=14, fill=ink("ochre"), weight=600))

    def bar(y: float, label: str, w: Any, breach: bool | None, cls: str, at: float) -> None:
        dec = w.burn_rate.decimal
        width = float(dec) * scale
        tone = "clay" if breach else "sage"
        fig.add(text(36, y + 6, label, size=15, font="mono"))
        fig.add(
            group(
                cls,
                rect(
                    x0,
                    y - 13,
                    width,
                    26,
                    fill=P.clay_soft if breach else P.sage_soft,
                    stroke=P.clay if breach else P.sage,
                    width=2,
                    rx=5,
                ),
            )
        )
        fig.grow(cls, at, 0.9)
        fig.add(
            group(
                cls + "v",
                text(x0 + width + 8, y + 6, dec, size=15, weight=700, font="mono", fill=ink(tone)),
            )
        )
        fig.appear(cls + "v", at + 0.9)

    groups = [
        (
            150,
            f"Both windows burning: {fast.condition}",
            [("short", fast.short, fast.short_breach), ("long", fast.long, fast.long_breach)],
            0.6,
        ),
        (
            284,
            f"Short window recovered: {rec_both.condition} (require both), {rec_either.condition} (require either)",
            [
                ("short", rec_both.short, rec_both.short_breach),
                ("long", rec_both.long, rec_both.long_breach),
            ],
            4.0,
        ),
        (
            418,
            f"At the threshold: {th} counts as a breach",
            [("long", edge.long, edge.long_breach)],
            7.4,
        ),
    ]
    for gi, (y, title, rows, at) in enumerate(groups):
        cls = f"g{gi}"
        fig.add(group(cls, text(36, y - 22, title, size=16, weight=700)))
        fig.appear(cls, at)
        for ri, (_name, w, breach) in enumerate(rows):
            label = f"{w.window_id} {w.bad}/{w.eligible}"
            bar(y + 16 + ri * 40, label, w, breach, f"b{gi}{ri}", at + 0.4 + ri * 0.6)
    return fig.render()
