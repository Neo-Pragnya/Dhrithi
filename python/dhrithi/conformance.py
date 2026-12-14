"""The conformance adapter protocol: read one ``{"operation": ..., "input": ...}`` object from
stdin, write exactly one JSON result to stdout, exit 0.

Operations: ``coverage``, ``decision``, ``redelivery``, ``verdict``. Each is answered through the
public API only. An invalid input writes ``{"error": {"code", "message"}}`` and exits 1. A
request that is itself malformed (standard input that is not UTF-8 or not JSON at all, not an
object, no ``input``) or names an unknown operation writes the CLI's error shape
``{"error": {"code", "message", "issues"}}`` and exits 2.
"""

from __future__ import annotations

import dataclasses
import json
import sys
from collections.abc import Callable, Mapping, Sequence
from typing import Any, TextIO

from dhrithi.api import (
    EvidenceStore,
    aggregate_verdict,
    assess_coverage,
    evaluate_admission,
    loads_strict,
    record_event,
)
from dhrithi.errors import DhrithiError, Issue


def _coverage(data: Mapping[str, Any]) -> dict[str, Any]:
    report = assess_coverage(data["bundle"], data["receipt"], data["expected_deployment"])
    return {"status": report.status.value}


def _decision(data: Mapping[str, Any]) -> dict[str, Any]:
    decision = evaluate_admission(data["current"], data["increment"], data["limit"])
    return {"action": decision.action.value}


def _redelivery(data: Mapping[str, Any]) -> dict[str, Any]:
    # One batch is one isolated tenant/store.
    store = EvidenceStore.memory("conformance")
    return {"outcomes": [record_event(store, e).status.value for e in data["events"]]}


def _verdict(data: Mapping[str, Any]) -> dict[str, Any]:
    return {"status": aggregate_verdict(data["mandatory"]).status.value}


OPERATIONS: dict[str, Callable[[Mapping[str, Any]], dict[str, Any]]] = {
    "coverage": _coverage,
    "decision": _decision,
    "redelivery": _redelivery,
    "verdict": _verdict,
}


def answer(request: Mapping[str, Any]) -> dict[str, Any]:
    """Answer one protocol request (raises KeyError for an unknown operation)."""
    return OPERATIONS[request["operation"]](request["input"])


def _input_error(out: TextIO, code: str, message: str, issues: Sequence[Issue] = ()) -> int:
    """Write the CLI's error shape for a malformed request; the exit status is 2."""
    body = {"code": code, "message": message, "issues": [dataclasses.asdict(i) for i in issues]}
    out.write(json.dumps({"error": body}) + "\n")
    return 2


def _read(inp: TextIO) -> str | bytes:
    """Standard input as bytes when the stream has them, so text that is not UTF-8 is reported
    by the strict reader instead of failing in the stream's own decoder."""
    buffer = getattr(inp, "buffer", None)
    data: str | bytes = buffer.read() if buffer is not None else inp.read()
    return data


def main(stdin: TextIO | None = None, stdout: TextIO | None = None) -> int:
    """Run the adapter once over stdin/stdout; returns the exit status."""
    inp, out = stdin or sys.stdin, stdout or sys.stdout
    try:
        request = loads_strict(_read(inp))
    except DhrithiError as exc:
        if exc.code == "invalid_json":
            return _input_error(out, exc.code, exc.message, exc.issues)
        # JSON whose values break the profile (a float, an unsafe integer, ...): an invalid input
        out.write(json.dumps({"error": {"code": exc.code, "message": exc.message}}) + "\n")
        return 1
    except (OSError, ValueError) as exc:
        return _input_error(out, "io_error", str(exc))
    if not isinstance(request, dict):
        return _input_error(out, "invalid_request", "the request must be a JSON object")
    op = request.get("operation")
    if not isinstance(op, str) or op not in OPERATIONS:
        return _input_error(out, "unknown_operation", f"{op!r}")
    if "input" not in request:
        return _input_error(out, "invalid_request", "the request has no 'input'")
    try:
        result = answer(request)
    except DhrithiError as exc:
        out.write(json.dumps({"error": {"code": exc.code, "message": exc.message}}) + "\n")
        return 1
    except (KeyError, TypeError) as exc:
        out.write(json.dumps({"error": {"code": "invalid_request", "message": str(exc)}}) + "\n")
        return 1
    out.write(json.dumps(result) + "\n")
    return 0
