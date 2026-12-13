"""The conformance adapter protocol: read one ``{"operation": ..., "input": ...}`` object from
stdin, write exactly one JSON result to stdout, exit 0.

Operations: ``coverage``, ``decision``, ``redelivery``, ``verdict``. Each is answered through the
public API only. An invalid input writes ``{"error": {"code", "message"}}`` and exits 1; an
unknown operation exits 2.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Mapping
from typing import Any, TextIO

from dhrithi.api import (
    EvidenceStore,
    aggregate_verdict,
    assess_coverage,
    evaluate_admission,
    loads_strict,
    record_event,
)
from dhrithi.errors import DhrithiError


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


def main(stdin: TextIO | None = None, stdout: TextIO | None = None) -> int:
    """Run the adapter once over stdin/stdout; returns the exit status."""
    inp, out = stdin or sys.stdin, stdout or sys.stdout
    try:
        request = loads_strict(inp.read())
        op = request.get("operation") if isinstance(request, dict) else None
        if op not in OPERATIONS:
            out.write(
                json.dumps({"error": {"code": "unknown_operation", "message": f"{op!r}"}}) + "\n"
            )
            return 2
        result = answer(request)
    except DhrithiError as exc:
        out.write(json.dumps({"error": {"code": exc.code, "message": exc.message}}) + "\n")
        return 1
    except (KeyError, TypeError) as exc:
        out.write(json.dumps({"error": {"code": "invalid_request", "message": str(exc)}}) + "\n")
        return 1
    out.write(json.dumps(result) + "\n")
    return 0
