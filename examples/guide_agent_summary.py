"""Run the guide-agent example and print one line per evidence record.

The guide-agent example (examples/guide-agent/guide_example.py) writes one JSON document with seven
evidence records: four cases and three perturbations of the recovered case. This script runs it without the
optional forecast package, then prints the three columns of each record side by side.

    python examples/guide_agent_summary.py
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

EXAMPLE = Path(__file__).resolve().parent / "guide-agent" / "guide_example.py"


def main() -> None:
    run = subprocess.run(  # noqa: S603 - fixed argv: this interpreter and the repository example
        [sys.executable, "-I", str(EXAMPLE), "--without-samya"],
        capture_output=True,
        text=True,
        check=True,
    )
    doc = json.loads(run.stdout)
    print(f"label: {doc['label']}")
    # coverage: claimed_coverage.status; oracle: observed_domain_verdict.domain_oracle;
    # loose: observed_domain_verdict.recovery_attempted (the loose recovery-attempt check)
    print(f"{'record':<20} {'coverage':<10} {'oracle':<13} {'loose':<6} record_sha256")
    for kind, records in (("case", doc["cases"]), ("perturbation", doc["perturbations"])):
        print(f"{kind}s")
        for name, rec in records.items():
            cov = rec["columns"]["claimed_coverage"]
            obs = rec["columns"]["observed_domain_verdict"]
            print(
                f"  {name:<18} {cov['status']:<10} {obs['domain_oracle']:<13} "
                f"{obs['recovery_attempted']:<6} {rec['record_sha256'][:12]}..."
            )
    forecast = doc["cases"]["recovered"]["columns"]["forecast"]
    print(f"forecast column available: {str(forecast['available']).lower()}")


if __name__ == "__main__":
    main()
