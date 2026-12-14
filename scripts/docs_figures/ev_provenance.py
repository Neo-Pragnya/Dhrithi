"""Provenance figure and explainer: the audit folder verified, then a tampered file and a link out of the folder.

The folder is examples/evidence/audit (its manifest written by examples/evidence/write_manifest.py). Changes are
made to a temporary copy, exactly as examples/evidence/provenance_verify.py makes them.
"""

from __future__ import annotations

from typing import Any

from ev_common import audit_copy, check_copies, cli_json, plain, source, tamper_cases, verify_after
from palette import P
from registry import explainer, figure
from svgkit import (
    Figure,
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


def _reports() -> dict[str, Any]:
    check_copies()
    cases = {cid: (label, what, fn) for cid, label, what, fn in tamper_cases()}
    out = {"base": verify_after(None)}
    for cid, (_label, _what, fn) in cases.items():
        out[cid] = verify_after(fn)
    expect(out["base"].status == "verified", "the committed audit folder verifies")
    expect(out["reindent"].status == "verified", "re-indenting a JSON record keeps its identity")
    expect(out["edit"].codes() == ["digest_mismatch"], "edited report: digest_mismatch")
    expect(out["delete"].status == "missing_evidence", "deleted receipt: missing evidence")
    expect(
        out["link"].codes() == ["artifact_unreadable"],
        "link out of the folder: artifact_unreadable",
    )
    return out


def _cell(fig: Figure, x: float, y: float, status: str, cls: str) -> None:
    ok = status == "verified"
    tone = "sage" if ok else ("slate" if status == "missing_evidence" else "clay")
    mark = tick(x + 14, y - 5) if ok else cross(x + 14, y - 5, tone=tone)
    fig.add(
        group(
            cls,
            mark,
            text(
                x + 32,
                y,
                status,
                size=14,
                font="mono",
                fill=ink(tone),
                weight=600 if not ok else 400,
            ),
        )
    )


@figure("ev-provenance-verify")
def ev_provenance_verify() -> str:
    r = _reports()
    base, edit, link = r["base"], r["edit"], r["link"]
    ef, lf = edit.findings[0], link.findings[0]
    names = [a["name"] for a in base.artifacts]
    fig = Figure(
        "ev-provenance-verify",
        width=960,
        height=590,
        loop=18,
        title="Verifying an audit folder, then catching a tampered file and a link out of the folder",
        desc=(
            f"Manifest {base.manifest_id} lists {len(names)} artifacts: {', '.join(names)}. As handed over, every "
            f"artifact and the decision-to-receipt-to-bundle join is verified (limit {base.joins[0]['limit_inclusive']},"
            f" recorded and replayed {base.joins[0]['replayed_action']}). After reports/gate.txt is edited, verify "
            f"reports {edit.status} with {ef.code}: the file's SHA-256 is {ef.actual['sha256']}, the manifest declares "
            f"{ef.expected['sha256']}. When gate.txt is replaced by a link to a file outside the folder, verify reports "
            f"{link.status} with {lf.code}: {lf.message}."
        ),
    )
    heading(
        fig,
        "A folder you can hand to an auditor",
        f"{base.manifest_id}: every file is listed with its SHA-256; verify reads only those files.",
    )
    cols = [
        ("as handed over", base, 0.6),
        ("report edited", edit, 4.6),
        ("link out of the folder", link, 8.2),
    ]
    cx = [336, 532, 728]
    fig.add(text(36, 136, "artifact", size=15, weight=700, fill=P.muted))
    for i, (label, _rep, at) in enumerate(cols):
        fig.add(group(f"h{i}", text(cx[i] + 8, 136, label, size=15, weight=700)))
        fig.appear(f"h{i}", at)
    fig.add(line(36, 150, 924, 150, stroke=P.line, width=2))
    rows: list[tuple[str, str, dict[str, str]]] = []
    for a in base.artifacts:
        statuses = {}
        for i, (_l, rep, _a) in enumerate(cols):
            statuses[str(i)] = next(x["status"] for x in rep.artifacts if x["name"] == a["name"])
        rows.append((a["name"], f"{a['kind']} · {short_digest(a['expected_sha256'], 8)}", statuses))
    join_stat = {
        str(i): (rep.joins[0]["status"] if rep.joins else "not checked")
        for i, (_l, rep, _a) in enumerate(cols)
    }
    rows.append(
        (
            "join",
            f"decision -> receipt -> bundle, limit {base.joins[0]['limit_inclusive']}",
            join_stat,
        )
    )
    for ri, (name, detail, statuses) in enumerate(rows):
        y = 186 + ri * 46
        fig.add(text(36, y - 4, name, size=16, weight=700, font="mono"))
        fig.add(text(36, y + 16, detail, size=13, font="mono", fill=P.muted))
        for ci in range(3):
            _cell(fig, cx[ci], y, statuses[str(ci)], f"c{ci}")
        fig.add(line(36, y + 26, 924, y + 26, stroke=P.line, width=1))
    oy = 186 + len(rows) * 46 + 14
    fig.add(text(36, oy, "overall status", size=16, weight=700))
    for ci, (_l, rep, _a) in enumerate(cols):
        tone = "sage" if rep.status == "verified" else "clay"
        fig.add(group(f"c{ci}", pill(cx[ci] + 8, oy - 5, rep.status.value, tone=tone, size=15)))
    for ci, (_l, _r, at) in enumerate(cols):
        fig.appear(f"c{ci}", at + 0.6)
    # findings strip
    fy = oy + 36
    fig.add(rect(36, fy, 888, 96, fill=P.surface, stroke=P.line, width=1.5, rx=12))
    fig.add(
        group(
            "f1",
            text(56, fy + 30, ef.code, size=15, font="mono", weight=700, fill=ink("clay")),
            text(
                230,
                fy + 30,
                f"gate.txt is {short_digest(ef.actual['sha256'], 12)}, manifest says "
                f"{short_digest(ef.expected['sha256'], 12)}",
                size=15,
                font="mono",
            ),
        )
    )
    fig.appear("f1", 5.6)
    fig.add(
        group(
            "f2",
            text(56, fy + 66, lf.code, size=15, font="mono", weight=700, fill=ink("clay")),
            text(250, fy + 66, "the path resolves outside the evidence directory", size=15),
        )
    )
    fig.appear("f2", 9.2)
    return fig.render()


@explainer("ev/verify-tamper")
def ev_verify_explainer() -> dict[str, Any]:
    check_copies()

    def rows(rep: Any) -> list[dict[str, Any]]:
        tone = {"verified": "ok", "missing_evidence": "wait"}
        out = [
            {"label": a["name"], "value": a["status"], "tone": tone.get(a["status"], "fail")}
            for a in rep.artifacts
        ]
        if rep.joins:
            j = rep.joins[0]
            out.append(
                {
                    "label": "join decision -> receipt -> bundle",
                    "value": j["status"],
                    "tone": tone.get(j["status"], "fail"),
                }
            )
        else:
            out.append(
                {"label": "join decision -> receipt -> bundle", "value": "no join", "tone": "wait"}
            )
        out.append(
            {
                "label": "overall",
                "value": rep.status.value,
                "tone": tone.get(rep.status.value, "fail"),
            }
        )
        return out

    def findings(rep: Any) -> str:
        if not rep.findings:
            return "findings: []"
        return cli_json([plain(f) for f in rep.findings])

    base = verify_after(None)
    steps = [
        {
            "title": "As handed over",
            "text": "dhrithi verify reads audit/manifest.json and only the four files it names. Each digest matches, "
            "and the decision joins to the receipt of its own deployment and then to the bundle, where it replays "
            "under limit 3.",
            "rows": rows(base),
            "output": f"status: {base.status.value}\n" + findings(base),
            "outputLabel": "dhrithi.verify('audit') returned",
        }
    ]
    texts = {
        "reindent": "The receipt is rewritten on one line. A JSON record is identified by the SHA-256 of its canonical "
        "bytes, so whitespace does not change its identity: still verified.",
        "edit": "One line of the plain-text report is changed. A file is identified by its raw bytes, so the digest no "
        "longer matches: an integrity conflict, to investigate.",
        "delete": "The receipt is removed. That is missing evidence (repair the archive), reported apart from a "
        "contradiction. The decision's join also fails: no receipt names its bundle.",
        "link": "The report is replaced by a symbolic link to a file outside the folder. The verifier refuses to read "
        "it: the file is not part of the evidence it was given.",
    }
    for cid, label, what, fn in tamper_cases():
        rep = verify_after(fn)
        steps.append(
            {
                "title": label,
                "text": f"{what}. {texts[cid]}",
                "rows": rows(rep),
                "output": f"status: {rep.status.value}\n" + findings(rep),
                "outputLabel": "dhrithi.verify on the changed copy returned",
            }
        )
    with audit_copy() as root:
        try:
            dhrithi.build_manifest(
                root, "outside", [dhrithi.ArtifactSpec("x", "file", "../outside.txt")]
            )
            unsafe = None
        except dhrithi.ValidationError as exc:
            unsafe = exc
    expect(unsafe is not None and unsafe.code == "unsafe_path", "outside path refused")
    entry = [
        {
            "title": "An entry that points outside",
            "text": "A manifest entry with the path ../outside.txt is refused before any file is read, both when a "
            "manifest is built and when one is verified.",
            "rows": [{"label": "../outside.txt", "value": unsafe.code, "tone": "fail"}],
            "output": cli_json({"code": unsafe.code, "issues": [plain(i) for i in unsafe.issues]}),
            "outputLabel": "dhrithi.build_manifest(...) raised ValidationError",
        }
    ]
    return {
        "kind": "stepper",
        "title": "Verify, then tamper",
        "intro": "Step through changes to a copy of examples/evidence/audit. Each result was recorded from a real call "
        "to dhrithi.verify; the committed folder is never changed.",
        "source": source("ev_provenance.py"),
        "rowsLabel": ["Artifact", "Status"],
        "scenarios": [
            {
                "id": "tamper",
                "label": "Change the folder",
                "summary": "verified, then four changes",
                "steps": steps,
            },
            {"id": "outside", "label": "A path outside", "summary": "unsafe_path", "steps": entry},
        ],
    }
