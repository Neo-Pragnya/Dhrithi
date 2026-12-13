"""The ``obs``, ``slo``, ``bind`` and ``regress`` subcommands, in process."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import dhrithi
from dhrithi.cli import main
from tests.signals_fixtures import (
    bind_request,
    candidate,
    obs_events,
    obs_series,
    obs_window,
    slo_alert,
    slo_experiment,
    slo_series,
    slo_window,
)


def run(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, command: str, doc: Any
) -> tuple[int, Any]:
    path = tmp_path / f"{command}.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    status = main([command, str(path)])
    return status, json.loads(capsys.readouterr().out)


@pytest.mark.parametrize(
    ("command", "doc", "code", "field", "value"),
    [
        ("obs", obs_window(), 0, "status", "measured"),
        ("obs", obs_window(requests_end=15), 3, "status", "incomplete"),
        ("obs", obs_events(), 3, "schema", "dhrithi.obs-event-normalization/1"),
        ("obs", obs_series(10), 0, "windows", 9),
        ("slo", slo_window(1000, 6), 0, "status", "evaluated"),
        ("slo", slo_window(0, 0), 3, "status", "insufficient_traffic"),
        ("slo", slo_window(1000, 6, version=1), 1, "status", "definition_mismatch"),
        ("slo", slo_alert("both", (1000, 1), (1000, 20)), 0, "condition", "clear"),
        ("slo", slo_alert("both", (1000, 20), (1000, 20)), 1, "condition", "firing"),
        ("slo", slo_experiment(), 1, "status", "aborted"),
        ("slo", slo_series([[1000, 6]]), 0, "windows", 1),
        ("bind", bind_request(), 1, "schema", "dhrithi.bind-result/1"),
        ("bind", bind_request(major=2), 3, "schema", "dhrithi.bind-result/1"),
        (
            "bind",
            bind_request(grants=[{"grant_id": "g", "scopes": ["corpus.read", "feedback.read"]}]),
            0,
            "schema",
            "dhrithi.bind-result/1",
        ),
        ("regress", candidate("late"), 0, "schema", "dhrithi.regression-case/1"),
    ],
)
def test_signal_commands_exit_by_outcome(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    command: str,
    doc: Any,
    code: int,
    field: str,
    value: Any,
) -> None:
    status, body = run(capsys, tmp_path, command, doc)
    assert status == code
    assert body[field] == value


def test_regress_evaluate_review_and_causal(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    case = dhrithi.sanitize_candidate(candidate("late")).to_json()
    ev = {
        "schema": "dhrithi.case-evaluation/1",
        "case": case,
        "oracle": {"kind": "full_recovery", "expected": "fail"},
    }
    assert run(capsys, tmp_path, "regress", ev)[0] == 1  # verdict fail, expectation holds
    ev["oracle"] = {"kind": "full_recovery", "expected": "pass"}
    status, body = run(capsys, tmp_path, "regress", ev)
    assert (status, body["holds"]) == (1, False)
    review = {
        "schema": "dhrithi.oracle-review/1",
        "case_id": "late",
        "input_sha256": case["input_sha256"],
        "oracle": {
            "kind": "full_recovery",
            "expected": "fail",
            "layer": "historical_characterization",
        },
        "reviewer": "incident-reviewer",
        "reason": "late mirror",
        "incident_ids": ["inc-late"],
    }
    path = tmp_path / "review.json"
    path.write_text(json.dumps(review), encoding="utf-8")
    book = tmp_path / "book.json"
    assert main(["regress", str(path)]) == 2  # a review needs --book
    capsys.readouterr()
    assert main(["regress", str(path), "--book", str(book)]) == 0
    assert json.loads(capsys.readouterr().out)["outcome"] == "created"
    assert main(["regress", str(path), "--book", str(book)]) == 0
    assert json.loads(capsys.readouterr().out)["outcome"] == "unchanged"
    assert json.loads(book.read_text())["schema"] == "dhrithi.oracle-book/1"
    causal = {
        "schema": "dhrithi.causal-check/1",
        "spans": [{"id": "f", "second": 1, "branch": "a"}, {"id": "r", "second": 2, "branch": "b"}],
        "failure": "f",
        "recovery": "r",
    }
    assert run(capsys, tmp_path, "regress", causal) == (1, run_body(causal))


def run_body(causal: dict[str, Any]) -> dict[str, Any]:
    from dataclasses import asdict

    c = dhrithi.check_causal_recovery(causal["spans"], causal["failure"], causal["recovery"])
    out = asdict(c)
    return {
        "schema": "dhrithi.causal-check-result/1",
        "failure": "f",
        "recovery": "r",
        "causally_follows": out["causally_follows"],
        "later_by_global_time": out["later_by_global_time"],
        "status": out["status"],
        "reasons": [{"code": r} for r in out["reasons"]],
    }


def test_wrong_family_and_bad_json_are_input_errors(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    status, body = run(capsys, tmp_path, "obs", slo_window(1000, 6))
    assert status == 2 and body["error"]["code"] == "invalid_request"
    path = tmp_path / "bad.json"
    path.write_text("{not json", encoding="utf-8")
    assert main(["slo", str(path)]) == 2
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "invalid_json"
