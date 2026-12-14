"""The `dhrithi` command line (in process; the acceptance suite runs the installed entry point)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import dhrithi
from dhrithi.cli import main
from tests.fixtures import CONFORMANCE, FIXTURE_DIGEST, wire

WIRE = CONFORMANCE / "wire"


def run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, Any]:
    status = main(list(argv))
    return status, json.loads(capsys.readouterr().out)


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out.strip() == f"dhrithi {dhrithi.__version__}"


def test_validate_digest_coverage(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    assert run(capsys, "validate", str(WIRE / "decision.json"))[0] == 0
    status, body = run(capsys, "digest", str(WIRE / "contract.json"))
    assert status == 0 and body["sha256"] == FIXTURE_DIGEST
    args = [
        "coverage",
        "--bundle",
        str(WIRE / "contract.json"),
        "--receipt",
        str(WIRE / "receipt.json"),
    ]
    status, body = run(capsys, *args, "--deployment", "guide-canary-01")
    assert status == 0 and body["status"] == "supported"
    status, body = run(capsys, *args, "--deployment", "guide-canary-02")
    assert status == 1 and body["status"] == "identity_mismatch"
    events = tmp_path / "events.json"
    events.write_text(json.dumps([wire("decision")]))
    status, body = run(capsys, *args, "--deployment", "guide-canary-01", "--events", str(events))
    assert body["rules"][0]["exercised"] == 1
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(dict(wire("receipt"), schema="dhrithi.receipt/9")))
    status, body = run(capsys, "validate", str(bad))
    assert status == 1 and body["issues"][0]["code"] == "unsupported_major"


def test_import_compile_target_admission_verdict(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    store = str(tmp_path / "e.db")
    conflict = tmp_path / "conflict.json"
    conflict.write_text(json.dumps(dict(wire("decision"), trace_id="other")))
    garbage = tmp_path / "garbage.json"
    garbage.write_text('{"a":1.5}')
    d = str(WIRE / "decision.json")
    status, body = run(
        capsys, "import", "--store", store, "--tenant", "t", d, d, str(conflict), str(garbage)
    )
    assert status == 1
    assert [r["status"] for r in body["results"]] == [
        "accepted",
        "duplicate",
        "conflict",
        "rejected",
    ]
    status, body = run(
        capsys, "import", "--tenant", "t", "--bundle", str(WIRE / "contract.json"), d
    )
    assert status == 0

    reqs = tmp_path / "reqs.json"
    reqs.write_text(
        json.dumps(
            {
                "subject": "guide-agent",
                "sources": [{"id": "GUIDE-17", "revision": "r7"}],
                "obligations": [
                    {
                        "rule_id": "retrieval-attempt-ceiling",
                        "source": "GUIDE-17",
                        "operation": "retrieve",
                        "scope": "root_run",
                        "unit": "reserved_attempts",
                        "enforcement_point": "before_dispatch",
                        "mode": "enforce",
                        "bound": {"comparison": "<=", "limit": 3},
                    }
                ],
            }
        )
    )
    status, body = run(capsys, "compile", str(reqs), "--release", "guide-r7")
    assert status == 0 and body["bundle_sha256"] == FIXTURE_DIGEST
    # --out writes the bare bundle, so it can be digested and passed on as it is
    out = tmp_path / "contract.json"
    status, body = run(capsys, "compile", str(reqs), "--release", "guide-r7", "--out", str(out))
    assert status == 0 and body["bundle_sha256"] == FIXTURE_DIGEST
    status, body = run(capsys, "digest", str(out))
    assert body["sha256"] == FIXTURE_DIGEST

    target = tmp_path / "target.json"
    target.write_text(
        json.dumps(
            {
                "target_id": "m",
                "version": "1",
                "capabilities": [
                    {
                        "operation": "retrieve",
                        "scope": "root_run",
                        "unit": "completed_calls",
                        "enforcement_point": "before_dispatch",
                        "modes": ["enforce"],
                    }
                ],
            }
        )
    )
    status, body = run(
        capsys, "target", "--bundle", str(WIRE / "contract.json"), "--target", str(target)
    )
    assert status == 1 and body["rules"][0]["mismatches"][0]["field"] == "unit"

    assert run(capsys, "admission", "--current", "2", "--increment", "1", "--limit", "3")[0] == 0
    assert run(capsys, "admission", "--current", "3", "--increment", "1", "--limit", "3")[0] == 1

    for statuses, code in ((["pass"], 0), (["pass", "fail"], 1), (["unknown"], 3)):
        f = tmp_path / "v.json"
        f.write_text(json.dumps({"mandatory": statuses}))
        assert run(capsys, "verdict", str(f))[0] == code
    f.write_text("[1]")
    assert run(capsys, "verdict", str(f))[0] == 2


def test_input_errors_exit_2(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    status, body = run(capsys, "digest", str(tmp_path / "missing.json"))
    assert status == 2 and body["error"]["code"] == "io_error"
    f = tmp_path / "dup.json"
    f.write_text('{"a":1,"a":2}')
    status, body = run(capsys, "digest", str(f))
    assert status == 2 and body["error"]["code"] == "duplicate_key"


def test_conformance_adapter_subcommand(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    import io

    monkeypatch.setattr(
        "sys.stdin", io.StringIO('{"operation":"verdict","input":{"mandatory":["pass"]}}')
    )
    assert main(["conformance-adapter"]) == 0
    assert json.loads(capsys.readouterr().out) == {"status": "pass"}


def test_io_error_body_carries_an_empty_issues_list(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Open question 23, decided in 0.1.2: a file the command line cannot read gives the same
    error shape as every other error, ``{"error": {"code", "message", "issues"}}``, with
    ``issues: []``. Before 0.1.2 the body had no ``issues`` key. The exit status stays 2."""
    missing = tmp_path / "no-such-file.json"
    for argv in (
        ["validate", str(missing)],
        ["digest", str(missing)],
        ["coverage", "--bundle", str(missing), "--receipt", str(missing), "--deployment", "d"],
    ):
        status, body = run(capsys, *argv)
        assert status == 2, argv
        assert body["error"]["code"] == "io_error", argv
        assert sorted(body["error"]) == ["code", "issues", "message"], argv
        assert body["error"]["issues"] == [], argv
