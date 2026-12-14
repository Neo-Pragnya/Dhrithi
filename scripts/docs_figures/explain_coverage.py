"""Explainer data for coverage: a receipt assessed against a bundle, recorded step by step.

Every scenario calls ``dhrithi.assess_coverage`` once and records the package's own report. The steps only
arrange what the report says in the order the docstring of ``assess_coverage`` gives: schema major, identity,
per-rule semantics, then the ratios and the exercised count. The site computes nothing.
"""

from __future__ import annotations

import json
from typing import Any

from realdata import load
from registry import explainer
from svgkit import expect

import dhrithi
from dhrithi.cli import _plain  # the CLI's own conversion, so the output matches `dhrithi coverage`

VERSION = dhrithi.__version__

IDENTITY_FIELDS = ("subject", "release_id", "bundle_sha256", "deployment_id")
TONE = {
    "supported": "ok",
    "observe_only": "fail",
    "not_claimed": "fail",
    "unsupported": "fail",
    "not_evaluated": "wait",
}


def report_json(report: dhrithi.CoverageReport) -> str:
    return json.dumps(_plain(report), indent=2, sort_keys=True)


def bundle_rule(bundle: dict[str, Any], rule_id: str) -> dict[str, Any]:
    rule: dict[str, Any] = next(r for r in bundle["rules"] if r["rule_id"] == rule_id)
    return rule


def coverage_scenario(
    sid: str,
    label: str,
    summary: str,
    bundle: dict[str, Any],
    receipt: dict[str, Any],
    deployment: str,
    events: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    report = dhrithi.assess_coverage(bundle, receipt, deployment, events)
    identity_reasons = {r.field: r for r in report.reasons if r.code == "identity_mismatch"}
    steps: list[dict[str, Any]] = []

    steps.append(
        {
            "title": "Schema major",
            "text": "Both records must be major version 1 of their kind. A newer major is a status, not a crash.",
            "rows": [
                {"label": "bundle", "value": bundle["schema"], "tone": "ok"},
                {"label": "receipt", "value": receipt["schema"], "tone": "ok"},
            ],
        }
    )

    expected = {
        "subject": bundle["subject"],
        "release_id": bundle["release_id"],
        "bundle_sha256": report.bundle_sha256,
        "deployment_id": deployment,
    }
    id_rows = []
    for field in IDENTITY_FIELDS:
        reason = identity_reasons.get(field)
        if reason is None:
            id_rows.append(
                {"label": field, "value": "matches", "tone": "ok", "note": str(expected[field])}
            )
        else:
            id_rows.append(
                {
                    "label": field,
                    "value": "identity_mismatch",
                    "tone": "fail",
                    "note": f"expected {reason.expected}, receipt says {reason.found}",
                }
            )
    id_text = (
        "The receipt must name this subject, this release, this exact bundle digest and the deployment you "
        "expected. The expected deployment is your input, not something the receipt can choose."
    )
    if identity_reasons:
        id_text += (
            " Every field that differs is reported. The rules are then not compared at all: the receipt is "
            "about something else."
        )
    steps.append({"title": "Identity", "text": id_text, "rows": id_rows})

    rule_rows = []
    for rc in report.rules:
        rule = bundle_rule(bundle, rc.rule_id)
        row: dict[str, Any] = {
            "label": rc.rule_id,
            "value": rc.assessment.value,
            "tone": TONE.get(rc.assessment.value, "wait"),
            "note": f"required: {rule['required_mode']} {rule['enforcement_point']}",
        }
        if rc.mismatches:
            row["note"] += "; claimed: " + ", ".join(
                f"{m.field} {m.claimed}" for m in rc.mismatches
            )
        rule_rows.append(row)
    rules_text = (
        "Each rule of the bundle is looked up in the receipt by rule_id, and the claim is compared with what the "
        "rule requires: operation, scope, unit, enforcement point and mode."
    )
    if identity_reasons:
        rules_text += " Here every rule is not_evaluated, because identity failed first."
    steps.append({"title": "Rules", "text": rules_text, "rows": rule_rows})

    steps.append(
        {
            "title": "Ratios and status",
            "text": (
                "preventive counts rules claimed exactly as required, out of the rules that must be enforced; "
                "observational counts the rules only observed. The status is supported only when every rule is "
                "supported and the receipt claims no rule the bundle does not have."
            ),
            "rows": [
                {
                    "label": "preventive",
                    "value": f"{report.preventive.covered} of {report.preventive.total}",
                    "tone": "focus",
                },
                {
                    "label": "observational",
                    "value": f"{report.observational.covered} of {report.observational.total}",
                    "tone": "focus",
                },
                {
                    "label": "status",
                    "value": report.status.value,
                    "tone": "ok" if report.status is dhrithi.CoverageStatus.SUPPORTED else "fail",
                },
            ],
        }
    )

    ev_rows = [
        {"label": f"evidence.{k}", "value": v, "tone": "focus"}
        for k, v in sorted(report.evidence.items())
    ]
    for rc in report.rules:
        ev_rows.append(
            {
                "label": f"exercised {rc.rule_id}",
                "value": "null" if rc.exercised is None else str(rc.exercised),
                "tone": "focus",
            }
        )
    ev_text = (
        "A receipt is a claim. Decision events show the rule actually being applied: when you pass them, each rule "
        "gets an exercised count."
    )
    ev_text += (
        f" {len(events)} event given; unmatched_events is {report.unmatched_events}."
        if events
        else " No events were given here, so exercised is null and evidence.exercised is not_assessed."
    )
    steps.append(
        {
            "title": "Exercised",
            "text": ev_text,
            "rows": ev_rows,
            "output": report_json(report),
            "outputLabel": "dhrithi.assess_coverage(...) report, as dhrithi coverage prints it",
        }
    )
    return {
        "id": sid,
        "label": label,
        "summary": summary,
        "input": json.dumps(receipt, indent=2),
        "inputLabel": f"receipt ({sid}), expected deployment {deployment}",
        "steps": steps,
    }


@explainer("coverage")
def coverage() -> dict[str, Any]:
    one = dhrithi.compile_contract(load("requirements.json"), "guide-r7").bundle
    three = dhrithi.compile_contract(load("requirements-three-rules.json"), "guide-r7").bundle
    receipt = load("receipt.json")
    partial = load("receipt-partial.json")
    expect(
        partial["bundle_sha256"] == dhrithi.content_digest(three),
        "receipt-partial names the three-rule bundle",
    )
    deployment = receipt["deployment_id"]
    return {
        "kind": "stepper",
        "title": "A receipt against a bundle",
        "intro": (
            "Pick a receipt and step through the checks in the order Dhrithi makes them. The rows show what the "
            "package reported at each step; the last step shows the whole report."
        ),
        "source": (
            f"Recorded with dhrithi {VERSION} (dhrithi.assess_coverage) by scripts/docs_figures/explain_coverage.py. "
            "Synthetic fixture: examples/data/requirements.json, requirements-three-rules.json, receipt.json, "
            "receipt-partial.json and decision.json."
        ),
        "rowsLabel": ["Check", "Result"],
        "scenarios": [
            coverage_scenario(
                "full",
                "Every rule claimed",
                "The one-rule bundle and the receipt that claims its rule as required.",
                one,
                receipt,
                deployment,
            ),
            coverage_scenario(
                "partial",
                "Some rules short",
                "The three-rule bundle. The receipt observes one rule after dispatch and does not claim another.",
                three,
                partial,
                partial["deployment_id"],
            ),
            coverage_scenario(
                "wrong-deployment",
                "The wrong deployment",
                "The right receipt, but you expected it from guide-prod-01.",
                one,
                receipt,
                "guide-prod-01",
            ),
            coverage_scenario(
                "other-bundle",
                "A receipt for another bundle",
                "The one-rule receipt checked against the three-rule bundle: its bundle digest names a different bundle.",
                three,
                receipt,
                deployment,
            ),
            coverage_scenario(
                "with-events",
                "With a decision event",
                "The full case again, this time passing examples/data/decision.json as the events.",
                one,
                receipt,
                deployment,
                [load("decision.json")],
            ),
        ],
    }
