"""Every acceptance ID owned in this stage has a named test, and docs/traceability.md is current."""

from __future__ import annotations

import subprocess
import sys

from tests.fixtures import REPO


def test_traceability_is_complete_and_current() -> None:
    proc = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "traceability.py"), "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
