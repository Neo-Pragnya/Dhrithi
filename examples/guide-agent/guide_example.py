"""Guide-agent reference example: one evidence record with three independent columns.

    python examples/guide-agent/guide_example.py                 # forecast column if samya is installed
    python examples/guide-agent/guide_example.py --without-samya # force the forecast column off

Everything here is a **synthetic executed fixture**: four frozen guide traces, a compiled
contract, a fixture receipt and decision, and (optionally) a capacity projection from the
``samya`` package. Nothing observes a real runtime, and the projection says nothing about a real
mirror's capacity.

The three columns are computed from separate inputs and never read each other:

- **forecast**: a capacity projection (samya) from the capacity model and the approved route
  mask. The mask comes from the mirror's configured guide revision, not from any trace.
- **claimed coverage**: the runtime's receipt assessed against the compiled bundle, plus one
  imported decision event (Dhrithi).
- **observed domain verdict**: the sanitized trace graded by the full-recovery oracle, next to
  the loose recovery-attempt check (Dhrithi).

``samya`` is an optional dependency of this example only; Dhrithi itself never imports it.
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import dhrithi

HERE = Path(__file__).resolve().parent
LABEL = "synthetic executed fixture"
RELEASE_ID = "guide-r7"
DEPLOYMENT_ID = "guide-canary-01"
DEMAND = 30  # displaced reads/min
MIRROR_CAPACITY, MIRROR_USED = 50, 35  # reads/min
UNIT = "reads/min"


def load_samya(enabled: bool = True) -> ModuleType | None:
    """The samya module, or None when it is disabled or not installed."""
    if not enabled:
        return None
    try:
        return importlib.import_module("samya")
    except ImportError:
        return None


def _read(name: str) -> str:
    return (HERE / name).read_text(encoding="utf-8")


def lab_case(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(_read(f"cases/{name}.json"))
    return data


# ── column 1: forecast (samya, optional) ─────────────────────────────────────────────────────────


def forecast(
    samya: ModuleType | None, *, mirror_revision: str, shared_headroom: int | None
) -> dict[str, Any]:
    """Capacity projection for the displaced demand. ``shared_headroom`` None means no shared
    constraint was modelled (unbounded). The route mask admits the mirror only when it serves the
    authorized revision (a configuration fact, independent of any trace)."""
    mask = {"mirror": mirror_revision == "r7"}
    if samya is None:
        return {
            "available": False,
            "reason": "samya is not installed; the forecast column is unavailable",
            "route_mask": mask,
        }
    resources: tuple[Any, ...] = ()
    route_resources: tuple[str, ...] = ()
    if shared_headroom is not None:
        resources = (samya.Resource("shared-index", shared_headroom),)
        route_resources = ("shared-index",)
    model = samya.CapacityModel(
        "guide-mirror",
        UNIT,
        routes=(samya.Route("mirror", MIRROR_CAPACITY, MIRROR_USED, resources=route_resources),),
        resources=resources,
    )
    outage = samya.OutageScenario(
        "primary-timeout", DEMAND, UNIT, fallback_routes=("mirror",), eligibility=mask
    )
    r = samya.allocate_capacity(model, outage)
    return {
        "available": True,
        "source": "samya",
        "status": str(r.status),
        "recovered": r.recovered,
        "unmet": r.unmet,
        "unit": UNIT,
        "limiting": [f"{c.kind}:{c.id}" for c in r.limiting],
        "route_mask": mask,
        "input_sha256": r.input_sha256,
        "result_sha256": r.result_sha256,
    }


# ── column 2: claimed coverage (Dhrithi) ─────────────────────────────────────────────────────────


def claimed_coverage() -> dict[str, Any]:
    bundle = dhrithi.compile_contract(_read("requirements.json"), RELEASE_ID)
    receipt = json.loads(_read("receipt.json"))
    decision = json.loads(_read("decision.json"))
    report = dhrithi.assess_coverage(bundle, receipt, DEPLOYMENT_ID, events=[decision])
    store = dhrithi.EvidenceStore.memory("guide-example", DEPLOYMENT_ID)
    outcome = dhrithi.record_event(store, decision, bundle=bundle)
    assert report.preventive is not None
    return {
        "status": str(report.status),
        "preventive": f"{report.preventive.covered}/{report.preventive.total}",
        "exercised": report.rules[0].exercised,
        "complete": report.evidence["complete"],
        "decision_import": str(outcome.status),
        "bundle_sha256": bundle.bundle_sha256,
        "receipt_sha256": dhrithi.content_digest(receipt),
        "decision_sha256": dhrithi.content_digest(decision),
    }


# ── column 3: observed domain verdict (Dhrithi) ──────────────────────────────────────────────────


def observed_verdict(name: str, raw: dict[str, Any]) -> dict[str, Any]:
    case = dhrithi.sanitize_candidate(
        {
            "schema": "dhrithi.regression-candidate/1",
            "candidate_id": name,
            "synthetic_request": "Find guide section G-17",
            "incident": {
                "incident_ids": [f"synthetic-{name}"],
                "run_id": f"run-{name}",
                "release_id": RELEASE_ID,
                "bundle_sha256": "259b66771e8aa8cc1b08abb77c9967033f96b405f8a653c76dff8cb69d0e1ae7",
            },
            "raw": raw,
        }
    )
    domain = dhrithi.evaluate_case(case, {"kind": "full_recovery"})
    loose = dhrithi.evaluate_case(case, {"kind": "recovery_attempted"})
    return {
        "domain_oracle": str(domain.verdict),
        "domain_reasons": list(domain.reasons),
        "domain_missing": list(domain.missing),
        "recovery_attempted": str(loose.verdict),
        "case_input_sha256": case.input_sha256,
    }


# ── the evidence record ──────────────────────────────────────────────────────────────────────────


def evidence(
    name: str,
    *,
    samya: ModuleType | None,
    raw: dict[str, Any] | None = None,
    mirror_revision: str = "r7",
    shared_headroom: int | None = None,
) -> dict[str, Any]:
    """One evidence record: three independent columns, release ID and digests."""
    columns = {
        "forecast": forecast(
            samya, mirror_revision=mirror_revision, shared_headroom=shared_headroom
        ),
        "claimed_coverage": claimed_coverage(),
        "observed_domain_verdict": observed_verdict(name, lab_case(name) if raw is None else raw),
    }
    record = {
        "label": LABEL,
        "scenario": name,
        "release_id": RELEASE_ID,
        "deployment_id": DEPLOYMENT_ID,
        "inputs": {"mirror_revision": mirror_revision, "shared_headroom": shared_headroom},
        "columns": columns,
    }
    record["record_sha256"] = dhrithi.content_digest(record)
    return record


def column_digest(record: dict[str, Any], column: str) -> str:
    return dhrithi.content_digest(record["columns"][column])


def report(samya: ModuleType | None) -> dict[str, Any]:
    """Every scenario the example demonstrates, and the two separations (INT-GUIDE-AC03)."""
    base = {n: evidence(n, samya=samya) for n in ("recovered", "late", "stale", "unrecovered")}
    # the stale mirror is configured on r6: the route mask is closed (INT-PROMISE-AC02)
    base["stale"] = evidence("stale", samya=samya, mirror_revision="r6")
    headroom6 = evidence("recovered", samya=samya, shared_headroom=6)
    r6_trace = lab_case("recovered")
    r6_trace["events"][1]["revision"] = "r6"
    trace_changed = evidence("recovered", samya=samya, raw=r6_trace)
    incomplete = lab_case("recovered") | {"complete": False}
    end_missing = evidence("recovered", samya=samya, raw=incomplete)
    obs, fc = "observed_domain_verdict", "forecast"
    separations = {
        "only_shared_headroom_changed": {
            "forecast_changed": column_digest(base["recovered"], fc)
            != column_digest(headroom6, fc),
            "observed_unchanged": column_digest(base["recovered"], obs)
            == column_digest(headroom6, obs),
        },
        "only_trace_revision_changed": {
            "observed_changed": column_digest(base["recovered"], obs)
            != column_digest(trace_changed, obs),
            "forecast_unchanged": column_digest(base["recovered"], fc)
            == column_digest(trace_changed, fc),
        },
    }
    return {
        "label": LABEL,
        "samya": "installed"
        if samya is not None
        else "not installed (forecast column unavailable)",
        "cases": base,
        "perturbations": {
            "shared_headroom_6": headroom6,
            "trace_revision_r6": trace_changed,
            "end_marker_missing": end_missing,
        },
        "separations": separations,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--without-samya", action="store_true", help="leave the forecast column off")
    a = p.parse_args(argv)
    samya = load_samya(not a.without_samya)
    if samya is None:
        print(
            "note: samya is not installed (or --without-samya was given); "
            "the forecast column is marked unavailable",
            file=sys.stderr,
        )
    out = report(samya)
    print(json.dumps(out, indent=2, sort_keys=True))
    ok = (
        all(all(v.values()) for v in out["separations"].values())
        if samya
        else all(
            out["separations"][k][f]
            for k, f in (
                ("only_shared_headroom_changed", "observed_unchanged"),
                ("only_trace_revision_changed", "observed_changed"),
                ("only_trace_revision_changed", "forecast_unchanged"),
            )
        )
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
