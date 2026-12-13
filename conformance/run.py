"""Run the vendored Dhrithi golden vectors against a conformance adapter.

Same protocol and comparison as the specification's black-box runner: one fresh process per
vector, started with this interpreter; the output must equal the expected JSON in values and types.

    python conformance/run.py [--suite coverage|decision|redelivery|verdict|all] [--adapter PATH]
    python conformance/run.py --schemas      # also check the wire examples against the shipped schemas

The vectors are `vectors/dhrithi-v1.json`, a byte-for-byte subset (the Dhrithi suites) of the
specification's fixture file. Exit status 0 when every selected vector passes.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SUITES = ("coverage", "decision", "redelivery", "verdict")


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in pairs:
        if k in out:
            raise ValueError(f"duplicate JSON key: {k}")
        out[k] = v
    return out


def run_adapter(adapter: Path, operation: str, data: Any) -> Any:
    """One request through the adapter in a fresh process."""
    proc = subprocess.run(
        [sys.executable, str(adapter)],
        input=json.dumps({"operation": operation, "input": data}),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if proc.returncode:
        raise RuntimeError(
            f"adapter exited {proc.returncode}: {proc.stdout[:300]} {proc.stderr[:300]}"
        )
    return json.loads(proc.stdout, object_pairs_hook=_unique)


def check_schemas() -> int:
    """Validate the three wire examples against the shipped Draft 2020-12 schemas, with negatives."""
    from jsonschema import Draft202012Validator, FormatChecker

    from dhrithi import validate

    schemas = Path(__import__("dhrithi").__file__).parent / "schemas"
    checker = FormatChecker()
    checker.checks("date-time")(_wire_time)
    count = 0
    for name in ("contract", "receipt", "decision"):
        schema = json.loads(
            (schemas / f"dhrithi-{name}-v1.schema.json").read_text(encoding="utf-8")
        )
        item = json.loads((HERE / "wire" / f"{name}.json").read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema, format_checker=checker)
        validator.validate(item)
        negatives = [dict(item, schema="unexpected/2"), dict(item, extra_key="unrecognized")]
        if name == "decision":
            negatives += [
                dict(item, time="2026-02-30T00:00:00Z"),
                dict(item, time="2026-01-01T00:00:00+00:00"),
            ]
        for bad in negatives:
            if validator.is_valid(bad):
                raise ValueError(f"{name} schema accepted a negative control")
            if validate(bad).valid:
                raise ValueError(f"dhrithi.validate accepted a negative control for {name}")
        count += 1 + len(negatives)
    return count


def _wire_time(value: object) -> bool:
    """Calendar-valid UTC whole seconds, decided by the package's own decision validator."""
    from dhrithi import validate

    item = json.loads((HERE / "wire" / "decision.json").read_text(encoding="utf-8"))
    return isinstance(value, str) and validate(dict(item, time=value)).valid


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--suite", choices=[*SUITES, "all"], default="all")
    p.add_argument("--adapter", type=Path, default=HERE / "adapter.py")
    p.add_argument("--schemas", action="store_true")
    opts = p.parse_args(argv)
    vectors = json.loads(
        (HERE / "vectors" / "dhrithi-v1.json").read_text(encoding="utf-8"),
        object_pairs_hook=_unique,
    )
    selected = [v for v in vectors if opts.suite in ("all", v["operation"])]
    for v in selected:
        actual = run_adapter(opts.adapter.resolve(), v["operation"], v["input"])
        if json.dumps(actual, sort_keys=True) != json.dumps(v["expected"], sort_keys=True):
            print(f"FAIL {v['id']}: expected {v['expected']!r}, got {actual!r}")
            return 1
    by_suite = {s: sum(1 for v in selected if v["operation"] == s) for s in SUITES}
    summary: dict[str, Any] = {
        "passing_vectors": len(selected),
        "by_suite": by_suite,
        "suite": opts.suite,
    }
    if opts.schemas:
        summary["schema_checks"] = check_schemas()
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
