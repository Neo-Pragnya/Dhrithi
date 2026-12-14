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
    expect,
    group,
    heading,
    ink,
    path,
    pill,
    pill_width,
    rect,
    short_digest,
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
