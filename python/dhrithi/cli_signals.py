"""CLI subcommands for the Stage B signal records: ``obs``, ``slo``, ``bind`` and ``regress``.

Each reads one JSON request (``-`` for stdin), picks the operation from its ``schema`` and prints
the result document. Exit status follows the main CLI: 0 success, 1 a negative outcome, 2 an
input error, 3 an inconclusive outcome (no usable number, missing evidence).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from dhrithi import _native
from dhrithi._bridge import result
from dhrithi.errors import DhrithiError

EXIT_OK, EXIT_NEGATIVE, EXIT_INCONCLUSIVE = 0, 1, 3

# (command, accepted request schemas)
FAMILIES: dict[str, tuple[str, ...]] = {
    "obs": ("dhrithi.obs-window/1", "dhrithi.obs-events/1", "dhrithi.obs-series/1"),
    "slo": (
        "dhrithi.slo-window/1",
        "dhrithi.slo-alert/1",
        "dhrithi.slo-experiment/1",
        "dhrithi.slo-fixtures/1",
        "dhrithi.slo-series/1",
    ),
    "bind": ("dhrithi.bind-request/1",),
    "regress": (
        "dhrithi.regression-candidate/1",
        "dhrithi.case-evaluation/1",
        "dhrithi.evaluation-manifest/1",
        "dhrithi.causal-check/1",
        "dhrithi.oracle-review/1",
    ),
}

_NEGATIVE = {"definition_mismatch", "firing", "aborted", "fail", "refused"}
_INCONCLUSIVE = {
    "unknown",
    "incomplete",
    "stale",
    "zero_traffic",
    "insufficient_traffic",
    "inconclusive",
}


def _read(path: str) -> str:
    if path == "-":
        return sys.stdin.read()
    return Path(path).read_text(encoding="utf-8")


def _emit(value: Any) -> None:
    sys.stdout.write(json.dumps(value, indent=2, sort_keys=True) + "\n")


def _schema_of(text: str, command: str) -> str:
    try:
        doc = json.loads(text)
    except ValueError:
        doc = None  # the native reader reports the exact JSON error
    schema = doc.get("schema") if isinstance(doc, dict) else None
    if isinstance(schema, str) and schema.rsplit("/", 1)[0] not in {
        s.rsplit("/", 1)[0] for s in FAMILIES[command]
    }:
        raise DhrithiError(
            "invalid_request",
            f"dhrithi {command} reads {', '.join(FAMILIES[command])}; found {schema!r}",
        )
    return schema if isinstance(schema, str) else ""


def _status_exit(d: dict[str, Any]) -> int:
    keys = ("condition", "status", "verdict")
    status = next((d[k] for k in keys if isinstance(d.get(k), str)), None)
    if status in _NEGATIVE:
        return EXIT_NEGATIVE
    if status in _INCONCLUSIVE:
        return EXIT_INCONCLUSIVE
    return EXIT_OK


def _cmd_family(a: argparse.Namespace) -> int:
    text = _read(a.file)
    _schema_of(text, a.command)
    d: dict[str, Any] = result(_native.signal_dispatch(text))
    _emit(d)
    if a.command == "bind":
        states = {b["status"] for b in d["bindings"]}
        if "unresolved" in states:
            return EXIT_INCONCLUSIVE
        return EXIT_NEGATIVE if "rejected" in states else EXIT_OK
    if d.get("schema") == "dhrithi.obs-event-normalization/1":
        return EXIT_OK if d["counts"]["unusable_for_ordering"] == 0 else EXIT_INCONCLUSIVE
    if d.get("schema") == "dhrithi.case-result/1" and d.get("holds") is False:
        return EXIT_NEGATIVE
    return _status_exit(d)


def _cmd_regress(a: argparse.Namespace) -> int:
    text = _read(a.file)
    if _schema_of(text, "regress") != "dhrithi.oracle-review/1":
        return _cmd_family(a)
    if not a.book:
        raise DhrithiError("invalid_request", "an oracle review needs --book FILE")
    book_path = Path(a.book)
    book = book_path.read_text(encoding="utf-8") if book_path.exists() else ""
    d: dict[str, Any] = result(_native.review_oracle(book, text))
    book_path.write_text(json.dumps(d["book"], indent=2, sort_keys=True) + "\n", "utf-8")
    _emit({k: v for k, v in d.items() if k != "book"} | {"book": str(book_path)})
    return EXIT_OK


def register(sub: Any) -> None:
    """Add the signal subcommands to the main parser's subparsers."""
    helps = {
        "obs": "observation windows, event timestamp quality and counter series (DHR-OBS)",
        "slo": "SLO windows, multi-window alerts, fault experiments and fixture quality (DHR-SLO)",
        "bind": "pinned capability binding under each grant (DHR-BIND)",
    }
    for command, text in helps.items():
        s = sub.add_parser(command, help=text)
        s.add_argument("file")
        s.set_defaults(func=_cmd_family)
    s = sub.add_parser(
        "regress",
        help="sanitize incidents, evaluate cases and manifests, review oracles (DHR-REGRESS)",
    )
    s.add_argument("file")
    s.add_argument("--book", help="oracle book file for a review (created when absent, rewritten)")
    s.set_defaults(func=_cmd_regress)
