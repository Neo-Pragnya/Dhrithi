"""Explainer data for the contracts side: recorded real runs the site's explainers step through.

Each function calls dhrithi on every scenario and records the inputs and the package's own answers. The site
never computes anything from them; it only shows them step by step.
"""

from __future__ import annotations

import json
from typing import Any

from realdata import load
from registry import explainer
from svgkit import expect

import dhrithi

VERSION = dhrithi.__version__

# The strict reader's codes (docs/reference/reason-codes.md, "Strict reader"): these stop a document at the
# first gate, before its schema is looked at.
READER_CODES = {
    "invalid_json",
    "duplicate_key",
    "float_not_allowed",
    "non_ascii_string",
    "unsafe_integer",
    "input_too_large",
    "nesting_too_deep",
}

GATES = [
    (
        "Strict read",
        "The text is read under the wire profile: one value, no duplicate keys, integers only, ASCII only.",
    ),
    (
        "Schema major",
        "The schema field names the record kind and its major version. Only major 1 is read.",
    ),
    (
        "Closed schema",
        "Every required field is present, no field is unknown, and each value has the right type and range.",
    ),
    (
        "Canonical bytes",
        "Keys sorted, no whitespace, ASCII escapes: one spelling for one document.",
    ),
    ("Digest", "The SHA-256 of the canonical bytes, written as 64 lowercase hex characters."),
]


def cli_json(value: Any) -> str:
    """JSON the way the dhrithi CLI prints it (indent 2, sorted keys)."""
    return json.dumps(value, indent=2, sort_keys=True)


def report_json(r: dhrithi.ValidationReport) -> str:
    return cli_json(
        {
            "issues": [{"code": i.code, "message": i.message, "path": i.path} for i in r.issues],
            "kind": r.kind,
            "schema": r.schema,
            "valid": r.valid,
        }
    )


def gate_of(code: str) -> int:
    if code in READER_CODES:
        return 0
    if code == "unsupported_major":
        return 1
    return 2


def gate_scenario(sid: str, label: str, summary: str, raw: str) -> dict[str, Any]:
    """Run one document through validate (and canonicalize when valid) and record a step per gate."""
    report = dhrithi.validate(raw.encode("utf-8"))
    stop = None if report.valid else min(gate_of(c) for c in report.codes)
    canon = digest = None
    if report.valid:
        cb, digest = dhrithi.canonicalize_bytes(raw.encode("utf-8"))
        canon = cb.decode("ascii")
    last = len(GATES) - 1 if stop is None else stop
    steps = []
    for g in range(last + 1):
        rows = []
        for j, (name, _text) in enumerate(GATES):
            if j < g:
                rows.append({"label": name, "value": "passed", "tone": "ok"})
            elif j == g and stop == g:
                issue = next(i for i in report.issues if gate_of(i.code) == g)
                rows.append(
                    {
                        "label": name,
                        "value": issue.code,
                        "tone": "fail",
                        "note": f"{issue.path}: {issue.message}",
                    }
                )
            elif j == g:
                value = "passed"
                note = None
                if j == 3:
                    value, note = "written", canon
                if j == 4:
                    value, note = "computed", digest
                row = {"label": name, "value": value, "tone": "focus"}
                if note:
                    row["note"] = note
                rows.append(row)
            elif stop is not None:
                rows.append({"label": name, "value": "not reached", "tone": "wait"})
            else:
                rows.append({"label": name, "value": "waiting", "tone": "wait"})
        step: dict[str, Any] = {"title": GATES[g][0], "text": GATES[g][1], "rows": rows}
        if g == last:
            step["output"] = report_json(report)
            step["outputLabel"] = "dhrithi.validate(...) report, as dhrithi validate prints it"
            if stop is not None:
                step["text"] += (
                    f" This document stops here with {report.issues[0].code}; later gates never run."
                )
        steps.append(step)
    if report.valid:
        steps[-1]["text"] += f" The report says valid: true, kind {report.kind}."
    return {
        "id": sid,
        "label": label,
        "summary": summary,
        "input": raw,
        "inputLabel": f"{sid}.json",
        "steps": steps,
    }


@explainer("validation-gates")
def validation_gates() -> dict[str, Any]:
    bundle = dhrithi.compile_contract(load("requirements.json"), "guide-r7").bundle
    good = json.dumps(bundle, indent=2, sort_keys=True)
    unknown = dict(bundle)
    unknown["owner"] = "team-a"
    future = dict(bundle)
    future["schema"] = "dhrithi.contract/2"
    dup = good.replace(
        '"release_id": "guide-r7",', '"release_id": "guide-r7",\n  "release_id": "guide-r8",', 1
    )
    flt = good.replace('"limit_inclusive": 3,', '"limit_inclusive": 3.0,', 1)
    expect(dup != good and flt != good, "the edited spellings differ from the original")
    return {
        "kind": "stepper",
        "title": "A contract through the validation gates",
        "intro": (
            "Pick a document and step through the gates in the order Dhrithi checks them. A refused document "
            "stops at the first gate it fails and gets that gate's reason code."
        ),
        "source": (
            f"Recorded with dhrithi {VERSION} (dhrithi.validate and dhrithi.canonicalize_bytes) by "
            "scripts/docs_figures/explain_contracts.py. Synthetic documents built from examples/data/requirements.json."
        ),
        "rowsLabel": ["Gate", "Result"],
        "scenarios": [
            gate_scenario(
                "valid",
                "A valid contract",
                "The bundle compiled from examples/data/requirements.json, unchanged.",
                good,
            ),
            gate_scenario(
                "unknown-field",
                "An unknown field",
                'The same bundle with one extra field, "owner". The schema is closed.',
                json.dumps(unknown, indent=2, sort_keys=True),
            ),
            gate_scenario(
                "future-major",
                "A newer major version",
                "The same bundle claiming schema dhrithi.contract/2, which this reader does not read.",
                json.dumps(future, indent=2, sort_keys=True),
            ),
            gate_scenario(
                "duplicate-key",
                "A repeated key",
                "The same text with release_id written twice. Which one is meant? Dhrithi does not guess.",
                dup,
            ),
            gate_scenario(
                "float",
                "A number with a fraction",
                "The same text with limit_inclusive written as 3.0. Only integers are on the wire.",
                flt,
            ),
        ],
    }
