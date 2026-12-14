"""The ``dhrithi`` command line. JSON in, JSON out; ``-`` reads stdin.

Exit status: 0 success (valid, supported, admitted, pass, every import recorded); 1 a negative
outcome (invalid record, coverage not supported, rejected admission, fail verdict); 2 an input
error (unreadable file, malformed JSON, bad arguments); 3 an inconclusive verdict.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from collections.abc import Sequence
from enum import Enum
from pathlib import Path
from typing import Any

from dhrithi import _schema, api, conformance
from dhrithi._native import version
from dhrithi.errors import DhrithiError
from dhrithi.types import CoverageStatus, ImportStatus, VerdictStatus

EXIT_OK, EXIT_NEGATIVE, EXIT_INPUT, EXIT_INCONCLUSIVE = 0, 1, 2, 3


def _plain(value: Any) -> Any:
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: _plain(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, tuple | list):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    return value


def _emit(value: Any) -> None:
    sys.stdout.write(json.dumps(_plain(value), indent=2, sort_keys=True) + "\n")


def _read(path: str) -> str:
    if path == "-":
        return sys.stdin.read()
    return Path(path).read_text(encoding="utf-8")


def _cmd_validate(a: argparse.Namespace) -> int:
    report = api.validate(_read(a.file), a.kind)
    _emit(report)
    return EXIT_OK if report.valid else EXIT_NEGATIVE


def _cmd_digest(a: argparse.Namespace) -> int:
    text = _read(a.file).encode("utf-8")
    _emit(
        {"sha256": api.content_digest(text), "canonical": api.canonical_bytes(text).decode("ascii")}
    )
    return EXIT_OK


def _cmd_compile(a: argparse.Namespace) -> int:
    bundle = api.compile_contract(_read(a.requirements), a.release)
    if a.out:
        Path(a.out).write_text(json.dumps(bundle.bundle, indent=2, sort_keys=True) + "\n", "utf-8")
    _emit(bundle)
    return EXIT_OK


def _cmd_target(a: argparse.Namespace) -> int:
    report = api.check_target(_read(a.bundle), api.loads_strict(_read(a.target)))
    _emit(report)
    return EXIT_OK if report.compatible else EXIT_NEGATIVE


def _cmd_coverage(a: argparse.Namespace) -> int:
    events = api.loads_strict(_read(a.events)) if a.events else None
    report = api.assess_coverage(_read(a.bundle), _read(a.receipt), a.deployment, events)
    _emit(report)
    return EXIT_OK if report.status is CoverageStatus.SUPPORTED else EXIT_NEGATIVE


def _cmd_import(a: argparse.Namespace) -> int:
    store = (
        api.EvidenceStore.memory(a.tenant, a.deployment)
        if a.store is None
        else api.EvidenceStore.open(a.store, a.tenant, a.deployment)
    )
    bundle = _read(a.bundle) if a.bundle else None
    results: list[dict[str, Any]] = []
    worst = EXIT_OK
    for path in a.files:
        try:
            outcome = api.record_event(store, _read(path), bundle=bundle)
            results.append({"file": path, **_plain(outcome)})
            if outcome.status is ImportStatus.CONFLICT:
                worst = max(worst, EXIT_NEGATIVE)
        except DhrithiError as exc:
            results.append(
                {"file": path, "status": "rejected", "code": exc.code, "message": exc.message}
            )
            worst = max(worst, EXIT_NEGATIVE)
    _emit({"results": results})
    return worst


def _cmd_admission(a: argparse.Namespace) -> int:
    d = api.evaluate_admission(a.current, a.increment, a.limit)
    _emit(d)
    return EXIT_OK if d.admitted else EXIT_NEGATIVE


def _cmd_verdict(a: argparse.Namespace) -> int:
    doc = api.loads_strict(_read(a.file))
    if not isinstance(doc, dict):
        raise DhrithiError("invalid_request", "expected an object with a mandatory list")
    v = api.aggregate_verdict(doc.get("mandatory", []), doc.get("advisory", ()))
    _emit(v)
    return {VerdictStatus.PASS: EXIT_OK, VerdictStatus.FAIL: EXIT_NEGATIVE}.get(
        v.status, EXIT_INCONCLUSIVE
    )


def _cmd_schema(a: argparse.Namespace) -> int:
    if a.name is None:
        sys.stdout.write("\n".join(_schema.schema_names()) + "\n")
        return EXIT_OK
    try:
        text = _schema.schema_text(a.name)
    except KeyError as exc:
        sys.stderr.write(f"dhrithi: {exc.args[0]}\n")
        return EXIT_INPUT
    sys.stdout.write(text if text.endswith("\n") else text + "\n")
    return EXIT_OK


def _cmd_adapter(_: argparse.Namespace) -> int:
    return conformance.main()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="dhrithi", description="Dhrithi contract conformance tools.")
    p.add_argument("--version", action="version", version=f"dhrithi {version()}")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("validate", help="validate a v1 contract, receipt or decision")
    s.add_argument("file")
    s.add_argument("--kind", choices=["contract", "receipt", "decision"])
    s.set_defaults(func=_cmd_validate)

    s = sub.add_parser("digest", help="canonical bytes and SHA-256 of a profile JSON document")
    s.add_argument("file")
    s.set_defaults(func=_cmd_digest)

    s = sub.add_parser("compile", help="compile a requirement set into a contract bundle")
    s.add_argument("requirements")
    s.add_argument("--release", required=True)
    s.add_argument("--out", help="also write the bare bundle to this file")
    s.set_defaults(func=_cmd_compile)

    s = sub.add_parser("target", help="compare a bundle with a target's declared capabilities")
    s.add_argument("--bundle", required=True)
    s.add_argument("--target", required=True)
    s.set_defaults(func=_cmd_target)

    s = sub.add_parser("coverage", help="assess a receipt against a bundle")
    s.add_argument("--bundle", required=True)
    s.add_argument("--receipt", required=True)
    s.add_argument("--deployment", required=True)
    s.add_argument("--events", help="JSON array of decision events (counts exercised cases)")
    s.set_defaults(func=_cmd_coverage)

    s = sub.add_parser("import", help="import decision events into an evidence store")
    s.add_argument("files", nargs="+")
    s.add_argument("--store", help="SQLite store file (default: in memory, for a dry run)")
    s.add_argument("--tenant", required=True)
    s.add_argument("--deployment", help="pin the store to one deployment")
    s.add_argument("--bundle", help="require each event to join to this bundle")
    s.set_defaults(func=_cmd_import)

    s = sub.add_parser("admission", help="evaluate the inclusive admission boundary")
    s.add_argument("--current", type=int, required=True)
    s.add_argument("--increment", type=int, required=True)
    s.add_argument("--limit", type=int, required=True)
    s.set_defaults(func=_cmd_admission)

    s = sub.add_parser("verdict", help="aggregate mandatory checks into a hard-gate verdict")
    s.add_argument("file")
    s.set_defaults(func=_cmd_verdict)

    s = sub.add_parser("conformance-adapter", help="answer one runner request on stdin")
    s.set_defaults(func=_cmd_adapter)

    s = sub.add_parser("schema", help="print a shipped JSON Schema (no name: list the records)")
    s.add_argument(
        "name", nargs="?", help="record name, for example dhrithi.obs-window/1 or obs-window"
    )
    s.set_defaults(func=_cmd_schema)

    from dhrithi import cli_ledger, cli_signals

    cli_ledger.register(sub, _emit, _read)
    cli_signals.register(sub)
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        status: int = args.func(args)
    except DhrithiError as exc:
        _emit({"error": {"code": exc.code, "message": exc.message, "issues": list(exc.issues)}})
        return EXIT_INPUT
    except OSError as exc:
        _emit({"error": {"code": "io_error", "message": str(exc), "issues": []}})
        return EXIT_INPUT
    return status
