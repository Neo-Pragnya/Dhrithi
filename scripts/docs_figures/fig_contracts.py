"""Figures for the contracts side: the three records, the validation gates, canonical bytes, coverage, decisions.

Every value drawn comes from calling dhrithi on examples/data/ (or on an input built here and shown in full on
the page that uses the figure).
"""

from __future__ import annotations

from palette import P
from realdata import load
from registry import figure
from svgkit import (
    Figure,
    arrow,
    box,
    circle,
    cross,
    expect,
    group,
    heading,
    ink,
    line,
    path,
    pill,
    pill_width,
    rect,
    short_digest,
    strong,
    text,
    tick,
)

import dhrithi


@figure("three-records")
def three_records() -> str:
    req = load("requirements.json")
    receipt = load("receipt.json")
    decision = load("decision.json")
    bundle = dhrithi.compile_contract(req, "guide-r7")
    cov = dhrithi.assess_coverage(bundle.bundle, receipt, receipt["deployment_id"], [decision])
    dec_check = dhrithi.validate(decision)
    adm = dhrithi.evaluate_admission(
        decision["current"], decision["requested_increment"], decision["limit_inclusive"]
    )
    rule = bundle.bundle["rules"][0]
    ob = req["obligations"][0]
    src = req["sources"][0]
    expect(
        cov.preventive is not None and dec_check.valid,
        "fixture coverage has ratios; decision is valid",
    )
    digest = short_digest(bundle.bundle_sha256)
    expect(
        receipt["bundle_sha256"] == bundle.bundle_sha256 == decision["bundle_sha256"],
        "fixtures name the bundle",
    )

    fig = Figure(
        "three-records",
        width=960,
        height=560,
        loop=16,
        title="Three records tied together by one digest",
        desc=(
            f"A requirement ({src['id']} revision {src['revision']}: {ob['operation']} at most {ob['bound']['limit']} "
            f"attempts per root run) is compiled into a contract bundle whose SHA-256 starts {digest}. "
            f"A runtime's receipt and one of its decision events both name that digest. Dhrithi then reports: "
            f"coverage {cov.status.value} with preventive {cov.preventive.covered} of {cov.preventive.total}; "
            f"the decision is valid because {decision['current']} + {decision['requested_increment']} is more than "
            f"{decision['limit_inclusive']}, so the action is {adm.action.value}; and the rule was exercised "
            f"{cov.rules[0].exercised} time."
        ),
    )
    heading(
        fig,
        "Three records, one digest",
        "What was promised, what the runtime claims, what it decided.",
    )

    # column 1: the requirement
    fig.add(
        group(
            "req",
            box(36, 112, 252, 196, tone="slate"),
            text(56, 146, "Requirement", size=20, weight=700, fill=ink("slate")),
            text(56, 178, f"{src['id']}, revision {src['revision']}", size=16, fill=P.ink),
            text(
                56,
                206,
                f"{ob['operation']}: {ob['bound']['comparison']} {ob['bound']['limit']}",
                size=16,
                fill=P.ink,
                font="mono",
            ),
            text(56, 232, ob["unit"], size=15, fill=P.muted, font="mono"),
            text(56, 256, f"per {ob['scope']}", size=15, fill=P.muted, font="mono"),
            text(56, 290, "written by people", size=15, fill=P.muted, italic=True),
        )
    )
    fig.appear("req", 0.3)
    fig.add(
        group(
            "compile",
            arrow(294, 210, 346, 210, stroke=P.slate, width=2.5),
            text(320, 198, "compile", size=14, fill=P.muted, anchor="middle"),
        )
    )
    fig.appear("compile", 1.0)

    # column 2: the bundle and its digest
    fig.add(
        group(
            "bundle",
            box(352, 112, 270, 196, tone="lapis"),
            text(372, 146, "Contract bundle", size=20, weight=700, fill=ink("lapis")),
            text(372, 178, bundle.bundle["schema"], size=15, fill=P.ink, font="mono"),
            text(
                372, 204, f"release {bundle.bundle['release_id']}", size=15, fill=P.ink, font="mono"
            ),
            text(
                372,
                230,
                f"limit_inclusive {rule['limit_inclusive']}",
                size=15,
                fill=P.ink,
                font="mono",
            ),
        )
    )
    fig.appear("bundle", 1.4)
    fig.add(pill(372, 274, f"sha256 {digest}", tone="ochre", size=15, cls="seal"))
    fig.pop("seal", 2.2)

    # column 3: receipt and decision, each naming the digest
    fig.add(
        group(
            "rcpt",
            box(688, 104, 236, 104, tone="ochre"),
            text(706, 134, "Receipt", size=20, weight=700, fill=ink("ochre")),
            text(706, 160, f"from {receipt['deployment_id']}", size=15, fill=P.ink, font="mono"),
            text(
                706, 186, f"mode {receipt['coverage'][0]['mode']}", size=15, fill=P.ink, font="mono"
            ),
        )
    )
    fig.add(
        group(
            "dec",
            box(688, 220, 236, 104, tone="ochre"),
            text(706, 250, "Decision", size=20, weight=700, fill=ink("ochre")),
            text(
                706,
                276,
                f"{decision['event_id']}: {decision['current']} + {decision['requested_increment']} > {decision['limit_inclusive']}",
                size=15,
                fill=P.ink,
                font="mono",
            ),
            text(706, 302, decision["action"], size=15, fill=P.ink, font="mono"),
        )
    )
    seal_end = 372 + pill_width(f"sha256 {digest}")
    fig.add(
        path(
            f"M{seal_end + 4} 274 C 660 274, 650 156, 684 156",
            stroke=P.ochre,
            width=2,
            dash="5 5",
            cls="l1",
        )
    )
    fig.add(
        path(
            f"M{seal_end + 4} 274 C 660 274, 650 272, 684 272",
            stroke=P.ochre,
            width=2,
            dash="5 5",
            cls="l2",
        )
    )
    fig.appear("rcpt", 3.0)
    fig.appear("l1", 3.0)
    fig.add(
        group(
            "t1",
            rect(626, 146, 58, 22, fill=P.ochre, rx=11),
            text(
                655,
                162,
                short_digest(bundle.bundle_sha256, 4),
                size=13,
                weight=700,
                fill=P.surface,
                anchor="middle",
                font="mono",
            ),
        )
    )
    fig.travel("t1", at=3.1, dur=0.9, dx=50, dy=-116)
    fig.appear("dec", 4.2)
    fig.appear("l2", 4.2)
    fig.add(
        group(
            "t2",
            rect(626, 262, 58, 22, fill=P.ochre, rx=11),
            text(
                655,
                278,
                short_digest(bundle.bundle_sha256, 4),
                size=13,
                weight=700,
                fill=P.surface,
                anchor="middle",
                font="mono",
            ),
        )
    )
    fig.travel("t2", at=4.3, dur=0.9, dx=50, dy=0)

    # bottom: what Dhrithi reports
    fig.add(rect(36, 352, 888, 180, fill=P.surface, stroke=P.line, width=1.5, rx=12))
    fig.add(text(56, 384, "What Dhrithi reports", size=18, weight=700, font="serif"))
    rows = [
        (
            "Receipt names this bundle, release and deployment",
            f"coverage {cov.status.value}, preventive {cov.preventive.covered}/{cov.preventive.total}",
        ),
        (
            "Decision agrees with its own limit",
            f"valid: {decision['current']} + {decision['requested_increment']} <= {decision['limit_inclusive']} is false, so {adm.action.value.split('_')[0]}",
        ),
        ("Decision is a case of the rule", f"exercised {cov.rules[0].exercised}"),
    ]
    for i, (what, res) in enumerate(rows):
        y = 420 + i * 38
        cls = f"r{i}"
        fig.add(
            group(
                cls,
                tick(70, y - 5),
                text(94, y, what, size=16, fill=P.ink),
                text(904, y, res, size=15, fill=ink("sage"), anchor="end", font="mono", weight=600),
            )
        )
        fig.appear(cls, 5.6 + i * 1.0)
    return fig.render()


# ── shared inputs ───────────────────────────────────────────────────────────────────────────────


def gate_documents() -> list[tuple[str, str]]:
    """The documents the validation-gates figure and explainer use: (label, JSON text)."""
    import json

    bundle = dhrithi.compile_contract(load("requirements.json"), "guide-r7").bundle
    good = json.dumps(bundle, indent=2, sort_keys=True)
    dup = good.replace(
        '"release_id": "guide-r7",', '"release_id": "guide-r7",\n  "release_id": "guide-r8",', 1
    )
    future = json.dumps(bundle | {"schema": "dhrithi.contract/2"}, indent=2, sort_keys=True)
    unknown = json.dumps(bundle | {"owner": "team-a"}, indent=2, sort_keys=True)
    expect(dup != good, "the repeated-key spelling differs")
    return [
        ("A valid contract", good),
        ("release_id written twice", dup),
        ("schema dhrithi.contract/2", future),
        ('extra field "owner"', unknown),
    ]


GATE_NAMES = ["Strict read", "Schema major", "Closed schema", "Canonical bytes", "Digest"]
READER = {
    "invalid_json", "duplicate_key", "float_not_allowed", "non_ascii_string", "unsafe_integer",
    "input_too_large", "nesting_too_deep",
}  # fmt: skip


def stop_gate(codes: tuple[str, ...]) -> int | None:
    if not codes:
        return None
    return min(0 if c in READER else 1 if c == "unsupported_major" else 2 for c in codes)


@figure("validation-gates")
def validation_gates() -> str:
    docs = gate_documents()
    results = [(label, raw, dhrithi.validate(raw.encode("utf-8"))) for label, raw in docs]
    expect(
        results[0][2].valid and not any(r.valid for _, _, r in results[1:]),
        "one valid, three refused",
    )
    _, digest = dhrithi.canonicalize_bytes(docs[0][1].encode("utf-8"))
    stops = [stop_gate(r.codes) for _, _, r in results]
    expect(stops == [None, 0, 1, 2], "the refused documents stop at gates 1, 2 and 3")

    gx = [196, 330, 464, 598, 732]
    lanes = [178, 278, 368, 458]
    desc = (
        "Five gates in order: strict read, schema major, closed schema, canonical bytes, digest. "
        f"A valid contract passes all five and gets the digest {short_digest(digest, 16)}. "
        + " ".join(
            f"The document with {label} stops at gate {stop + 1} ({GATE_NAMES[stop]}) with {r.codes[0]}."
            for (label, _, r), stop in zip(results[1:], stops[1:], strict=True)
            if stop is not None
        )
    )
    fig = Figure(
        "validation-gates",
        width=960,
        height=520,
        loop=16,
        title="A document through the validation gates",
        desc=desc,
    )
    heading(
        fig,
        "Through the gates, in order",
        "The first gate a document fails is the one it is refused at.",
    )
    for i, x in enumerate(gx):
        fig.add(
            text(
                x,
                132,
                f"{i + 1}. {GATE_NAMES[i]}",
                size=14,
                weight=700,
                fill=P.slate_ink,
                anchor="middle",
            )
        )
        fig.add(line(x, 146, x, 494, stroke=P.slate, width=2, dash="4 6"))
    x0, x_end = 64.0, 760.0
    for li, ((label, _raw, report), stop, y) in enumerate(zip(results, stops, lanes, strict=True)):
        # the label sits on a patch of card ground, so the dashed gate lines do not run through its letters
        fig.add(rect(30, y - 39, len(label) * 8.6 + 12, 24, fill=P.bg, rx=4))
        fig.add(text(36, y - 22, label, size=15, weight=600, fill=P.ink))
        fig.add(line(36, y, 930, y, stroke=P.line, width=1.5))
        start = 0.6 + li * 2.4
        xf = x_end if stop is None else gx[stop] - 26
        dur = 0.55 * (xf - x0) / 134
        tone = "lapis" if stop is None else "clay"
        tok = f"tok{li}"
        fig.add(
            group(
                tok,
                rect(xf - 13, y - 15, 26, 30, fill=strong(tone), rx=5),
                path(
                    f"M{xf - 6} {y - 6} h12 M{xf - 6} {y} h12 M{xf - 6} {y + 6} h8",
                    stroke=P.surface,
                    width=2,
                ),
            )
        )
        fig.travel(tok, at=start, dur=dur, dx=xf - x0)
        passed = range(len(gx)) if stop is None else range(stop)
        for g in passed:
            t = start + dur * (gx[g] - x0) / (xf - x0)
            cls = f"t{li}{g}"
            fig.add(tick(gx[g], y, r=10, cls=cls))
            fig.pop(cls, at=t)
        if stop is None:
            fig.add(
                pill(784, y, f"sha256 {short_digest(digest, 8)}", tone="lapis", size=14, cls="dg")
            )
            fig.pop("dg", at=start + dur + 0.1)
        else:
            t = start + dur
            cls = f"x{li}"
            fig.add(
                group(
                    cls,
                    cross(gx[stop], y, r=11),
                    pill(gx[stop] + 22, y, report.codes[0], tone="clay", size=14),
                )
            )
            fig.pop(cls, at=t + 0.05)
    return fig.render()


@figure("canonical-bytes")
def canonical_bytes() -> str:
    spelling_a = '{\n  "release_id": "guide-r7",\n  "limit_inclusive": 3\n}'
    spelling_b = '{"limit_inclusive":3,"release_id":"\\u0067uide-r7"}'
    spelling_c = '{"limit_inclusive": 3, "release_id": "guide-r8"}'
    ca, da = dhrithi.canonicalize_bytes(spelling_a.encode())
    cb, db = dhrithi.canonicalize_bytes(spelling_b.encode())
    _cc, dc = dhrithi.canonicalize_bytes(spelling_c.encode())
    expect(ca == cb and da == db and dc != da, "two spellings agree; a changed value does not")
    canon = ca.decode("ascii")
    fig = Figure(
        "canonical-bytes",
        width=960,
        height=560,
        loop=13,
        title="Two spellings of one document give the same canonical bytes and digest",
        desc=(
            f"Spelling A is indented with release_id first; spelling B is compact, limit_inclusive first, with g written "
            f"as \\u0067. Both become the canonical bytes {canon} and the SHA-256 {da}. Changing guide-r7 to guide-r8 "
            f"gives a different digest, starting {dc[:16]}."
        ),
    )
    heading(
        fig,
        "Same document, same bytes, same digest",
        "Keys sorted, no whitespace, ASCII escapes only where needed.",
    )
    fig.add(
        group(
            "a",
            box(36, 104, 430, 132, tone="slate"),
            text(54, 128, "Spelling A", size=14, weight=700, fill=ink("slate")),
            *[
                text(54, 154 + i * 22, ln, size=15, font="mono")
                for i, ln in enumerate(spelling_a.split("\n"))
            ],
        )
    )
    fig.add(
        group(
            "b",
            box(494, 104, 430, 132, tone="slate"),
            text(512, 128, "Spelling B", size=14, weight=700, fill=ink("slate")),
            text(512, 166, '{"limit_inclusive":3,', size=15, font="mono"),
            text(512, 188, '"release_id":"\\u0067uide-r7"}', size=15, font="mono"),
            text(512, 222, "(one line, shown in two)", size=13, fill=P.muted, italic=True),
        )
    )
    fig.appear("a", 0.3)
    fig.appear("b", 0.9)
    fig.add(
        group(
            "arr",
            arrow(251, 242, 400, 292, stroke=P.lapis, width=2.5),
            arrow(709, 242, 560, 292, stroke=P.lapis, width=2.5),
        )
    )
    fig.appear("arr", 1.6)
    fig.add(box(36, 300, 888, 64, tone="lapis"))
    fig.add(text(54, 324, "canonical bytes", size=13, weight=700, fill=ink("lapis")))
    fig.add(group("canon", text(54, 350, canon, size=16, font="mono", weight=600, fill=P.ink)))
    fig.grow("canon", 2.1, 1.0)
    fig.add(pill(36, 400, f"sha256 {da}", tone="ochre", size=14, cls="dig"))
    fig.pop("dig", 3.3)
    fig.add(
        group(
            "same",
            tick(866, 400, r=12),
            text(
                850, 437, "A and B: identical", size=14, fill=ink("sage"), anchor="end", weight=600
            ),
        )
    )
    fig.appear("same", 3.9)
    fig.add(
        group(
            "c",
            rect(36, 462, 888, 74, fill=P.surface, stroke=P.line, rx=12),
            text(
                54,
                488,
                "Change one value: release_id guide-r8",
                size=15,
                weight=600,
                fill=P.clay_ink,
            ),
            text(54, 516, f"sha256 {dc}", size=14, font="mono", fill=P.clay_ink),
        )
    )
    fig.appear("c", 5.0)
    return fig.render()


@figure("coverage")
def coverage() -> str:
    bundle = dhrithi.compile_contract(load("requirements-three-rules.json"), "guide-r7")
    receipt = load("receipt-partial.json")
    rep = dhrithi.assess_coverage(bundle.bundle, receipt, receipt["deployment_id"])
    expect(rep.preventive is not None and rep.observational is not None, "ratios present")
    claims = {c["rule_id"]: c for c in receipt["coverage"]}
    rules = {r["rule_id"]: r for r in bundle.bundle["rules"]}
    tones = {"supported": "sage", "observe_only": "ochre", "not_claimed": "clay"}
    expect({r.assessment.value for r in rep.rules} == set(tones), "one rule of each assessment")
    pv, ov = rep.preventive, rep.observational
    assert pv is not None and ov is not None  # noqa: S101 - narrowed by expect() above
    desc = (
        f"A bundle of {len(rules)} rules, each requiring enforce before_dispatch. The receipt claims "
        + "; ".join(
            f"{r.rule_id}: {r.assessment.value}"
            + (
                f" ({', '.join(f'{m.field} {m.claimed} instead of {m.required}' for m in r.mismatches)})"
                if r.mismatches
                else ""
            )
            for r in rep.rules
        )
        + f". Status {rep.status.value}, preventive {pv.covered} of {pv.total}, observational {ov.covered} of {ov.total}."
    )
    fig = Figure(
        "coverage",
        width=960,
        height=560,
        loop=16,
        title="Coverage: required rules as slots, claims filling them",
        desc=desc,
    )
    heading(
        fig,
        "What was required, what is claimed",
        f"Bundle {short_digest(bundle.bundle_sha256)} and the receipt from {receipt['deployment_id']}.",
    )
    fig.add(text(36, 118, "Required by the bundle", size=14, weight=700, fill=P.muted))
    fig.add(text(452, 118, "Claimed by the receipt", size=14, weight=700, fill=P.muted))
    fig.add(text(716, 118, "Assessment", size=14, weight=700, fill=P.muted))
    for i, r in enumerate(rep.rules):
        y = 134 + i * 96
        rule = rules[r.rule_id]
        tone = tones[r.assessment.value]
        fig.add(
            box(36, y, 400, 80, tone="lapis"),
            text(54, y + 32, r.rule_id, size=15, weight=700, font="mono", fill=ink("lapis")),
            text(
                54,
                y + 58,
                f"{rule['operation']} <= {rule['limit_inclusive']} · {rule['required_mode']} {rule['enforcement_point']}",
                size=14,
                fill=P.ink,
            ),
        )
        claim = claims.get(r.rule_id)
        start = 0.8 + i * 1.6
        if claim:
            cls = f"c{i}"
            fig.add(
                group(
                    cls,
                    box(452, y + 6, 248, 68, tone=tone),
                    text(
                        468, y + 34, f"mode {claim['mode']}", size=14, font="mono", fill=ink(tone)
                    ),
                    text(
                        468,
                        y + 58,
                        claim["enforcement_point"],
                        size=14,
                        font="mono",
                        fill=ink(tone),
                    ),
                )
            )
            fig.travel(cls, at=start, dur=0.8, dx=-220)
        else:
            fig.add(
                rect(452, y + 6, 248, 68, fill="none", stroke=P.clay, width=2, rx=12, dash="7 6"),
                text(
                    576, y + 46, "no claim", size=14, fill=P.clay_ink, anchor="middle", italic=True
                ),
            )
        a = f"a{i}"
        details = [f"{m.field}: {m.claimed}" for m in r.mismatches] or [
            "as required" if tone == "sage" else "nothing claimed"
        ]
        expect(len(details) <= 2, "at most two mismatch lines fit beside a rule")
        fig.add(
            group(
                a,
                pill(716, y + 30, r.assessment.value, tone=tone, size=15),
                *(
                    text(716, y + 62 + 17 * k, d, size=13, fill=P.muted)
                    for k, d in enumerate(details)
                ),
            )
        )
        fig.appear(a, start + 0.9)
    fig.add(
        group(
            "st",
            rect(36, 432, 888, 104, fill=P.surface, stroke=P.line, rx=12),
            text(54, 466, "status", size=14, fill=P.muted),
            pill(54, 498, rep.status.value, tone="clay", size=16),
            text(420, 466, "preventive", size=14, fill=P.muted),
            text(420, 504, f"{pv.covered} of {pv.total}", size=22, weight=700, fill=P.ink),
            text(600, 466, "observational", size=14, fill=P.muted),
            text(600, 504, f"{ov.covered} of {ov.total}", size=22, weight=700, fill=P.ink),
            text(780, 466, "reasons", size=14, fill=P.muted),
            text(780, 504, str(len(rep.reasons)), size=22, weight=700, fill=P.ink),
        )
    )
    fig.appear("st", 6.2)
    return fig.render()


@figure("decision-verdict")
def decision_verdict() -> str:
    rows = [dhrithi.evaluate_admission(2, 1, 3), dhrithi.evaluate_admission(3, 1, 3)]
    expect(rows[0].admitted and not rows[1].admitted, "2+1 admits, 3+1 rejects at limit 3")
    cases = [
        ["pass", "pass", "pass"],
        ["pass", "unknown", "pass"],
        ["pass", "unknown", "fail"],
    ]
    verdicts = [dhrithi.aggregate_verdict(c) for c in cases]
    expect(
        [v.status.value for v in verdicts] == ["pass", "inconclusive", "fail"],
        "precedence fail > unknown > pass",
    )
    desc = (
        "Left: admission at limit 3. "
        + " ".join(
            f"current {d.current} + increment {d.increment}: {d.action.value}, used_after {d.used_after}."
            for d in rows
        )
        + " Right: hard-gate verdicts. "
        + " ".join(
            f"Checks {', '.join(c)} give {v.status.value}."
            for c, v in zip(cases, verdicts, strict=True)
        )
    )
    fig = Figure(
        "decision-verdict",
        width=960,
        height=480,
        loop=16,
        title="From a decision to a verdict",
        desc=desc,
    )
    heading(
        fig,
        "Decide, then aggregate",
        "Admission is exact; a verdict never lets a score outrank a failure.",
    )
    fig.add(
        text(36, 122, "Admission: current + increment <= limit", size=15, weight=700, fill=P.ink)
    )
    cell, x0 = 52, 36
    for ri, d in enumerate(rows):
        y = 150 + ri * 130
        fig.add(
            text(
                36,
                y + 4,
                f"current {d.current}, increment {d.increment}, limit {d.limit_inclusive}",
                size=14,
                fill=P.muted,
            )
        )
        for k in range(4):
            fig.add(
                rect(x0 + k * (cell + 6), y + 18, cell, 44, fill=P.surface, stroke=P.line, rx=6)
            )
        for k in range(d.current):
            fig.add(rect(x0 + k * (cell + 6), y + 18, cell, 44, fill=P.lapis, rx=6))
        lim_x = x0 + d.limit_inclusive * (cell + 6) - 3
        fig.add(line(lim_x, y + 10, lim_x, y + 70, stroke=P.ochre, width=3))
        fig.add(
            text(lim_x, y + 86, "limit", size=13, fill=P.ochre_ink, anchor="middle", weight=600)
        )
        inc_x = x0 + d.current * (cell + 6)
        tone = "sage" if d.admitted else "clay"
        cls = f"inc{ri}"
        fig.add(
            group(
                cls,
                rect(inc_x, y + 18, cell, 44, fill=strong(tone), rx=6),
                text(
                    inc_x + cell / 2,
                    y + 46,
                    "+1",
                    size=16,
                    weight=700,
                    fill=P.surface,
                    anchor="middle",
                ),
            )
        )
        start = 0.8 + ri * 2.2
        fig.travel(cls, at=start, dur=0.7, dy=-46, show_at=start)
        res = f"r{ri}"
        fig.add(
            group(
                res,
                (tick if d.admitted else cross)(270, y + 40),
                text(290, y + 36, d.action.value, size=14, weight=600, fill=ink(tone), font="mono"),
                text(290, y + 58, f"used_after {d.used_after}", size=14, fill=P.muted, font="mono"),
            )
        )
        fig.appear(res, start + 0.8)
    fig.add(line(500, 110, 500, 450, stroke=P.line, width=1.5))
    fig.add(text(530, 122, "Verdict over the mandatory checks", size=15, weight=700, fill=P.ink))
    color = {"pass": P.sage, "unknown": P.slate, "fail": P.clay}
    for vi, (c, v) in enumerate(zip(cases, verdicts, strict=True)):
        y = 170 + vi * 92
        cls = f"v{vi}"
        dots = []
        for k, status in enumerate(c):
            dots.append(circle(548 + k * 76, y, 13, fill=color[status]))
            dots.append(text(548 + k * 76, y + 34, status, size=13, fill=P.muted, anchor="middle"))
        tone = {"pass": "sage", "inconclusive": "slate", "fail": "clay"}[v.status.value]
        fig.add(
            group(
                cls,
                *dots,
                arrow(740, y, 776, y, stroke=P.slate, width=2),
                pill(786, y, v.status.value, tone=tone, size=15),
            )
        )
        fig.appear(cls, 5.6 + vi * 1.1)
    return fig.render()


@figure("package-map")
def package_map() -> str:
    cards = [
        (
            "Records",
            "lapis",
            "Read and check the three records",
            ["validate", "content_digest", "schema"],
        ),
        (
            "Contracts",
            "lapis",
            "Requirements become a bundle",
            ["compile_contract", "check_target", "semantic_diff"],
        ),
        (
            "Coverage",
            "sage",
            "Does a receipt claim every rule?",
            ["assess_coverage", "assess_coverage_many"],
        ),
        (
            "Decisions",
            "ochre",
            "Admission and hard-gate verdicts",
            ["evaluate_admission", "aggregate_verdict"],
        ),
        (
            "Evidence store",
            "sage",
            "Keep events; redelivery is safe",
            ["EvidenceStore", "record_event", "record_events"],
        ),
        (
            "Budget ledger",
            "ochre",
            "Reserve within one ceiling",
            ["reserve", "observe", "grant_epoch"],
        ),
        ("Proving it later", "lapis", "A manifest anyone can verify", ["build_manifest", "verify"]),
        (
            "Signals and cases",
            "slate",
            "Windows, SLOs, binding, regressions",
            ["project_window", "evaluate_slo_window", "bind_capability"],
        ),
    ]
    for _t, _tone, _p, names in cards:
        for n in names:
            expect(hasattr(dhrithi, n) and n in dhrithi.__all__, f"dhrithi.{n} is public")
    n_schemas = len(dhrithi.schema_names())
    n_public = len([n for n in dhrithi.__all__ if not n.startswith("_")])
    fig = Figure(
        "package-map",
        width=960,
        height=520,
        loop=14,
        title="The map of the dhrithi package",
        desc=(
            "Eight parts, in the order a record lives: "
            + "; ".join(f"{t}: {p} ({', '.join(n)})" for t, _x, p, n in cards)
            + f". The package ships {n_schemas} record schemas and {n_public} public names."
        ),
    )
    heading(
        fig,
        "The map of the package",
        f"{n_schemas} record schemas, {n_public} public names, one Rust core under all of them.",
    )
    w, h, gap = 210, 172, 16
    for i, (title, tone, purpose, names) in enumerate(cards):
        col, row = i % 4, i // 4
        x, y = 36 + col * (w + gap), 112 + row * (h + 34)
        cls = f"m{i}"
        fig.add(
            group(
                cls,
                box(x, y, w, h, tone=tone),
                text(x + 16, y + 30, title, size=17, weight=700, fill=ink(tone)),
                *[
                    text(x + 16, y + 56 + j * 19, ln, size=13, fill=P.ink)
                    for j, ln in enumerate(_wrap(purpose, 26))
                ],
                *[
                    text(x + 16, y + 106 + j * 21, n, size=13.5, font="mono", fill=P.ink)
                    for j, n in enumerate(names)
                ],
            )
        )
        fig.appear(cls, 0.4 + i * 0.7)
        if col < 3:
            fig.add(
                arrow(
                    x + w + 2,
                    y + h / 2,
                    x + w + gap - 2,
                    y + h / 2,
                    stroke=P.slate,
                    width=2,
                    cls=f"ar{i}",
                )
            )
            fig.appear(f"ar{i}", 0.4 + i * 0.7 + 0.35)
    fig.add(
        path(
            "M 897 284 C 930 300, 930 300, 897 316 L 140 316 C 110 316, 110 316, 140 318",
            stroke=P.slate,
            width=2,
            dash="5 6",
            cls="wrap",
        )
    )
    fig.appear("wrap", 3.0)
    return fig.render()


def _wrap(s: str, n: int) -> list[str]:
    words, lines, cur = s.split(), [], ""
    for wd in words:
        if len(cur) + len(wd) + 1 > n and cur:
            lines.append(cur)
            cur = wd
        else:
            cur = f"{cur} {wd}".strip()
    return [*lines, cur] if cur else lines
