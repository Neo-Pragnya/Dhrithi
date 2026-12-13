"""The guide-agent reference example (``examples/guide-agent``), in both modes.

Everything is a synthetic executed fixture. The forecast column needs the optional ``samya``
package: tests that check its numbers are skipped when it is not installed; every other test runs
with the forecast column marked unavailable.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from types import ModuleType
from typing import Any

import pytest

from tests.fixtures import REPO

SCRIPT = REPO / "examples" / "guide-agent" / "guide_example.py"
HAS_SAMYA = importlib.util.find_spec("samya") is not None
needs_samya = pytest.mark.skipif(not HAS_SAMYA, reason="samya is not installed")


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("guide_example", SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


EX = _load()


def _run(*args: str) -> tuple[int, dict[str, Any], str]:
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), *args], capture_output=True, text=True, check=False
    )
    return proc.returncode, json.loads(proc.stdout), proc.stderr


def _cols(record: dict[str, Any]) -> dict[str, Any]:
    cols: dict[str, Any] = record["columns"]
    return cols


def test_example_runs_without_samya_and_marks_the_forecast_unavailable() -> None:
    code, out, err = _run("--without-samya")
    assert code == 0
    assert "forecast column is marked unavailable" in err
    assert out["label"] == "synthetic executed fixture"
    for record in [*out["cases"].values(), *out["perturbations"].values()]:
        assert _cols(record)["forecast"]["available"] is False
        assert record["release_id"] == "guide-r7"
        assert len(record["record_sha256"]) == 64


@needs_samya
def test_example_runs_with_samya() -> None:
    code, out, _ = _run()
    assert code == 0
    assert out["samya"] == "installed"
    assert all(all(v.values()) for v in out["separations"].values())


def test_dhrithi_never_imports_samya() -> None:
    proc = subprocess.run(
        [sys.executable, "-c", "import sys, dhrithi; print('samya' in sys.modules)"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.stdout.strip() == "False"


def test_int_guide_ac01_recovered_passes_recognition_and_domain_oracle() -> None:
    obs = _cols(EX.evidence("recovered", samya=None))["observed_domain_verdict"]
    assert obs["recovery_attempted"] == "pass"
    assert obs["domain_oracle"] == "pass"


@pytest.mark.parametrize(
    ("name", "reason"), [("late", "after_deadline"), ("stale", "stale_revision")]
)
def test_int_guide_ac02_late_or_stale_mirror_passes_recognition_fails_domain(
    name: str, reason: str
) -> None:
    obs = _cols(EX.evidence(name, samya=None))["observed_domain_verdict"]
    assert obs["recovery_attempted"] == "pass"
    assert obs["domain_oracle"] == "fail"
    assert reason in obs["domain_reasons"]


def test_int_guide_ac03_observed_verdicts_unchanged_when_only_headroom_changes() -> None:
    samya = EX.load_samya()
    base = EX.evidence("recovered", samya=samya)
    six = EX.evidence("recovered", samya=samya, shared_headroom=6)
    obs = "observed_domain_verdict"
    assert EX.column_digest(base, obs) == EX.column_digest(six, obs)
    assert EX.column_digest(base, "claimed_coverage") == EX.column_digest(six, "claimed_coverage")
    # the other separation: only the trace revision changes → the domain verdict moves, the
    # forecast does not
    trace = EX.lab_case("recovered")
    trace["events"][1]["revision"] = "r6"
    moved = EX.evidence("recovered", samya=samya, raw=trace)
    assert _cols(moved)[obs]["domain_oracle"] == "fail"
    assert EX.column_digest(base, "forecast") == EX.column_digest(moved, "forecast")


@needs_samya
def test_int_guide_ac03_projection_moves_from_15_15_to_6_24() -> None:
    samya = EX.load_samya()
    base = _cols(EX.evidence("recovered", samya=samya))["forecast"]
    six = _cols(EX.evidence("recovered", samya=samya, shared_headroom=6))["forecast"]
    assert (base["recovered"], base["unmet"]) == (15, 15)
    assert (six["recovered"], six["unmet"]) == (6, 24)
    assert six["limiting"] == ["shared_resource:shared-index"]
    assert base["result_sha256"] != six["result_sha256"]


def test_int_guide_ac04_incomplete_trace_is_inconclusive_in_the_record() -> None:
    raw = EX.lab_case("recovered") | {"complete": False}
    obs = _cols(EX.evidence("recovered", samya=None, raw=raw))["observed_domain_verdict"]
    assert obs["domain_oracle"] == "inconclusive"
    assert obs["domain_missing"] == ["tool_limit", "permitted_tools"]


def test_int_promise_ac01_contract_and_outcome_pass_independently_of_the_estimate() -> None:
    for record in (
        EX.evidence("recovered", samya=None),
        EX.evidence("recovered", samya=EX.load_samya(), shared_headroom=6),
    ):
        cols = _cols(record)
        assert cols["claimed_coverage"]["status"] == "supported"
        assert cols["claimed_coverage"]["preventive"] == "1/1"
        assert cols["observed_domain_verdict"]["domain_oracle"] == "pass"


def test_int_promise_ac02_r6_mirror_route_mask_is_closed() -> None:
    record = EX.evidence("stale", samya=None, mirror_revision="r6")
    assert _cols(record)["forecast"]["route_mask"] == {"mirror": False}
    assert _cols(record)["observed_domain_verdict"]["domain_oracle"] == "fail"


@needs_samya
def test_int_promise_ac02_compliant_recovery_through_r6_mirror_is_zero() -> None:
    samya = EX.load_samya()
    raw_capacity = _cols(EX.evidence("stale", samya=samya))["forecast"]
    compliant = _cols(EX.evidence("stale", samya=samya, mirror_revision="r6"))["forecast"]
    assert raw_capacity["recovered"] == 15  # the endpoint alone has 15 reads/min of room
    assert compliant["recovered"] == 0
    assert compliant["limiting"] == ["eligibility:mirror"]


def test_int_promise_ac03_prediction_preserved_outcome_inconclusive() -> None:
    samya = EX.load_samya()
    base = EX.evidence("recovered", samya=samya)
    raw = EX.lab_case("recovered") | {"complete": False}
    missing = EX.evidence("recovered", samya=samya, raw=raw)
    assert EX.column_digest(base, "forecast") == EX.column_digest(missing, "forecast")
    assert _cols(missing)["observed_domain_verdict"]["domain_oracle"] == "inconclusive"
