"""Subcommands of the ``dhrithi`` command line: the budget ledger and the evidence verifier.

Same conventions as :mod:`dhrithi.cli`: JSON in, JSON out, ``-`` reads stdin, and the exit status
0 success, 1 a negative outcome, 2 an input error, 3 inconclusive.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from typing import Any

from dhrithi import api, budget, provenance

EXIT_OK, EXIT_NEGATIVE, EXIT_INPUT, EXIT_INCONCLUSIVE = 0, 1, 2, 3

Emit = Callable[[Any], None]
Read = Callable[[str], str]


def _store(a: argparse.Namespace) -> api.EvidenceStore:
    return api.EvidenceStore.open(a.store, a.tenant, a.deployment)


def _store_args(s: argparse.ArgumentParser) -> None:
    s.add_argument("--store", required=True, help="SQLite store file")
    s.add_argument("--tenant", required=True)
    s.add_argument("--deployment", help="pin the store to one deployment")


def register(sub: Any, emit: Emit, read: Read) -> None:
    """Add the budget-ledger and verifier subcommands to the parser's subcommand set."""

    def reserve(a: argparse.Namespace) -> int:
        with_store = _store(a)
        out = budget.reserve(with_store, read(a.request).encode("utf-8"))
        emit(out)
        ok = out.status is budget.ReservationStatus.ADMITTED or (
            out.status is budget.ReservationStatus.REPLAY and out.admitted is True
        )
        return EXIT_OK if ok else EXIT_NEGATIVE

    def observe(a: argparse.Namespace) -> int:
        out = budget.observe(_store(a), read(a.command).encode("utf-8"))
        emit(out)
        good = (budget.ObservationStatus.RECORDED, budget.ObservationStatus.DUPLICATE)
        return EXIT_OK if out.status in good else EXIT_NEGATIVE

    def grant(a: argparse.Namespace) -> int:
        emit(
            {
                "run_id": a.run,
                "lease_id": a.lease,
                "epoch": budget.grant_epoch(_store(a), a.run, a.lease),
            }
        )
        return EXIT_OK

    def state(a: argparse.Namespace) -> int:
        emit(budget.budget_state(_store(a), a.run))
        return EXIT_OK

    b = sub.add_parser(
        "budget", help="root-run budget ledger (reserve, observe, grant-epoch, state)"
    )
    bsub = b.add_subparsers(dest="budget_command", required=True)

    s = bsub.add_parser("reserve", help="reserve one attempt (a dhrithi.reservation/1 request)")
    s.add_argument("request")
    _store_args(s)
    s.set_defaults(func=reserve)

    s = bsub.add_parser(
        "observe", help="record dispatch, outcome or release (dhrithi.settlement/1)"
    )
    s.add_argument("command")
    _store_args(s)
    s.set_defaults(func=observe)

    s = bsub.add_parser("grant-epoch", help="grant the next fencing epoch of a lease")
    s.add_argument("--run", required=True)
    s.add_argument("--lease", required=True)
    _store_args(s)
    s.set_defaults(func=grant)

    s = bsub.add_parser("state", help="ledger rows, reservations and audit log of a run")
    s.add_argument("--run", required=True)
    _store_args(s)
    s.set_defaults(func=state)

    def verify(a: argparse.Namespace) -> int:
        report = provenance.verify(a.path)
        emit(report)
        return {
            provenance.VerificationStatus.VERIFIED: EXIT_OK,
            provenance.VerificationStatus.MISSING_EVIDENCE: EXIT_INCONCLUSIVE,
        }.get(report.status, EXIT_NEGATIVE)

    def diff(a: argparse.Namespace) -> int:
        mig = read(a.migration) if a.migration else None
        d = provenance.semantic_diff(read(a.old), read(a.new), mig)
        emit(d)
        return EXIT_NEGATIVE if d.status is provenance.DiffStatus.MIGRATION_REQUIRED else EXIT_OK

    s = sub.add_parser(
        "verify",
        help="verify an evidence manifest offline (exit 0 verified, 1 conflict or invalid, 3 missing)",
    )
    s.add_argument("path", help="a dhrithi.manifest/1 file, or a directory holding manifest.json")
    s.set_defaults(func=verify)

    s = sub.add_parser(
        "diff", help="semantic diff of two bundles (exit 1 when a migration is required)"
    )
    s.add_argument("old")
    s.add_argument("new")
    s.add_argument("--migration", help="a dhrithi.migration/1 record covering the changes")
    s.set_defaults(func=diff)
