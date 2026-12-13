"""Smoke test for the installed wheel on the oldest supported Python.

Imports every module of the package, reproduces the fixture bundle digest, runs one vector of each
suite through the conformance adapter and starts the command line. Run with ``python -I`` from an
environment that holds only the wheel (``make py-compat-wheel``).
"""

from __future__ import annotations

import importlib
import io
import json
import pkgutil
import sys


def main() -> int:
    import dhrithi
    from dhrithi import cli, conformance

    for mod in pkgutil.iter_modules(dhrithi.__path__, "dhrithi."):
        if mod.name != "dhrithi.__main__":
            importlib.import_module(mod.name)
    bundle = {
        "schema": "dhrithi.contract/1",
        "subject": "guide-agent",
        "release_id": "guide-r7",
        "rules": [
            {
                "rule_id": "retrieval-attempt-ceiling",
                "source_id": "GUIDE-17@r7",
                "operation": "retrieve",
                "scope": "root_run",
                "unit": "reserved_attempts",
                "enforcement_point": "before_dispatch",
                "required_mode": "enforce",
                "limit_inclusive": 3,
            }
        ],
    }
    digest = dhrithi.content_digest(bundle)
    assert digest == "259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7", digest
    requests = [
        ({"operation": "decision", "input": {"current": 2, "increment": 1, "limit": 3}}, {"action": "admit_before_dispatch"}),
        ({"operation": "verdict", "input": {"mandatory": ["pass", "unknown"]}}, {"status": "inconclusive"}),
    ]
    for request, expected in requests:
        out = io.StringIO()
        assert conformance.main(io.StringIO(json.dumps(request)), out) == 0
        assert json.loads(out.getvalue()) == expected, out.getvalue()
    store = dhrithi.EvidenceStore.memory("smoke")
    assert dhrithi.evaluate_admission(3, 1, 3).used_after == 3
    assert store.events() == ()
    try:
        cli.main(["--version"])
    except SystemExit as exc:
        assert exc.code == 0
    print(f"dhrithi {dhrithi.__version__} OK on Python {sys.version.split()[0]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
