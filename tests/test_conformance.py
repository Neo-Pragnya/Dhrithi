"""The golden vectors through the conformance adapter (subprocess, as the runner does) and in process."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from typing import Any

import pytest

from dhrithi import conformance
from tests.fixtures import CONFORMANCE, vectors

ADAPTER = CONFORMANCE / "adapter.py"


@pytest.mark.parametrize("vector", vectors(), ids=lambda v: v["id"])
def test_vector_through_the_adapter_process(vector: dict[str, Any]) -> None:
    request = json.dumps({"operation": vector["operation"], "input": vector["input"]})
    proc = subprocess.run(
        [sys.executable, str(ADAPTER)], input=request, capture_output=True, text=True, check=False
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert json.dumps(json.loads(proc.stdout), sort_keys=True) == json.dumps(
        vector["expected"], sort_keys=True
    )


def test_suite_sizes() -> None:
    sizes = {op: len(vectors(op)) for op in ("coverage", "decision", "redelivery", "verdict")}
    assert sizes == {"coverage": 8, "decision": 2, "redelivery": 3, "verdict": 3}


def _run(text: str) -> tuple[int, dict[str, Any]]:
    out = io.StringIO()
    status = conformance.main(io.StringIO(text), out)
    return status, json.loads(out.getvalue())


def test_adapter_error_paths() -> None:
    assert _run('{"operation":"capacity","input":{}}')[0] == 2
    status, body = _run('{"operation":"decision","input":{"current":0.5,"increment":1,"limit":3}}')
    assert (status, body["error"]["code"]) == (1, "float_not_allowed")
    status, body = _run('{"operation":"decision","input":{}}')
    assert (status, body["error"]["code"]) == (1, "invalid_request")


def test_in_repo_runner_passes_every_vendored_vector() -> None:
    proc = subprocess.run(
        [sys.executable, str(CONFORMANCE / "run.py"), "--schemas"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    summary = json.loads(proc.stdout)
    assert summary["passing_vectors"] == 16


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("", "invalid_json"),
        ("{", "invalid_json"),
        ("not json", "invalid_json"),
        ("[]", "invalid_request"),
        ('"coverage"', "invalid_request"),
        ('{"operation":"coverage"}', "invalid_request"),
        ('{"operation":[1],"input":{}}', "unknown_operation"),
        ('{"operation":{},"input":{}}', "unknown_operation"),
        ('{"input":{}}', "unknown_operation"),
    ],
)
def test_malformed_stdin_is_an_input_error_with_the_cli_error_shape(text: str, code: str) -> None:
    status, body = _run(text)
    assert status == 2
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "issues"}
    assert body["error"]["code"] == code
    assert isinstance(body["error"]["message"], str)
    assert isinstance(body["error"]["issues"], list)


@pytest.mark.parametrize("data", [b"\xff{", b'{"operation":"verdict","input":{"x":"\xe9"}}'])
def test_stdin_that_is_not_utf8_exits_2_without_a_traceback(data: bytes) -> None:
    for env in ({}, {"PYTHONIOENCODING": "utf-8"}):
        proc = subprocess.run(
            [sys.executable, str(ADAPTER)],
            input=data,
            capture_output=True,
            check=False,
            env={**__import__("os").environ, **env},
        )
        assert proc.returncode == 2, proc.stderr
        assert proc.stderr == b""
        body = json.loads(proc.stdout)
        assert body["error"]["code"] == "invalid_json"
        assert set(body["error"]) == {"code", "message", "issues"}


def test_json_that_breaks_the_profile_stays_an_invalid_input() -> None:
    status, body = _run('{"operation":"verdict","operation":"coverage","input":{}}')
    assert (status, body["error"]["code"]) == (1, "duplicate_key")
    assert set(body["error"]) == {"code", "message"}
