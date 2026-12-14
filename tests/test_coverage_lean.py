"""One ``assess_coverage`` call returns its report through a lean native result.

The lean path hands the report's fields to Python as tuples instead of JSON text that is then
parsed again. These tests prove it gives exactly the report the full JSON envelope gives (the
envelope is still produced by ``_native.assess_coverage``), and the same exception for every
refused input.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Iterator
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import dhrithi
from dhrithi import _native
from dhrithi._bridge import result, to_text
from dhrithi.types import CoverageReport
from tests.fixtures import vectors, wire

Case = tuple[Any, Any, str, list[Any] | None]


def _full(bundle: Any, receipt: Any, dep: str, events: list[Any] | None) -> CoverageReport:
    """The report decoded from the full JSON envelope (the path the lean one must equal)."""
    ev = "" if events is None else to_text(list(events))
    return CoverageReport.from_json(
        result(_native.assess_coverage(to_text(bundle), to_text(receipt), dep, ev))
    )


def _outcome(fn: Any, *args: Any) -> Any:
    try:
        return ("ok", fn(*args))
    except dhrithi.DhrithiError as exc:
        return ("error", type(exc), exc.code, str(exc), exc.issues)


def _assert_same(case: Case) -> None:
    bundle, receipt, dep, events = case
    lean = _outcome(dhrithi.assess_coverage, bundle, receipt, dep, events)
    full = _outcome(_full, bundle, receipt, dep, events)
    assert lean == full


def _big_pair(n: int) -> tuple[dict[str, Any], dict[str, Any]]:
    bundle = wire("contract")
    rule = bundle["rules"][0]
    bundle["rules"] = [dict(rule, rule_id=f"rule-{i}", limit_inclusive=i) for i in range(n)]
    receipt = wire("receipt")
    claim = receipt["coverage"][0]
    receipt["coverage"] = [dict(claim, rule_id=f"rule-{i}") for i in range(n)]
    receipt["bundle_sha256"] = dhrithi.content_digest(bundle)
    return bundle, receipt


def _cases() -> Iterator[Case]:
    for v in vectors("coverage"):
        i = v["input"]
        yield i["bundle"], i["receipt"], i["expected_deployment"], None
    bundle, receipt = wire("contract"), wire("receipt")
    dep = receipt["deployment_id"]
    event = wire("decision")
    yield bundle, receipt, dep, None
    yield json.dumps(bundle), json.dumps(receipt).encode(), dep, None
    yield bundle, receipt, dep, []
    yield bundle, receipt, dep, [event, event, dict(event, rule_id="other-rule")]
    yield bundle, receipt, "another-deployment", [event]
    for field, value in [
        ("mode", "observe"),
        ("mode", "unsupported"),
        ("unit", "completed_calls"),
        ("scope", "worker"),
        ("enforcement_point", "after_dispatch"),
        ("operation", "write"),
        ("rule_id", "unknown-rule"),
    ]:
        r = copy.deepcopy(receipt)
        r["coverage"][0][field] = value
        yield bundle, r, dep, None
    r = copy.deepcopy(receipt)
    r["coverage"][0].update(mode="observe", enforcement_point="after_export")
    yield bundle, r, dep, None
    r = copy.deepcopy(receipt)
    r["coverage"].append(dict(r["coverage"][0], rule_id="extra-rule"))
    yield bundle, r, dep, None
    for field, value in [
        ("subject", "other-agent"),
        ("release_id", "other-release"),
        ("bundle_sha256", "0" * 64),
        ("deployment_id", "other-deployment"),
    ]:
        yield bundle, dict(receipt, **{field: value}), dep, None
    yield dict(bundle, schema="dhrithi.contract/2"), receipt, dep, None
    yield bundle, dict(receipt, schema="dhrithi.receipt/9"), dep, None
    yield dict(bundle, schema="dhrithi.contract/2"), dict(receipt, schema="x"), dep, None
    obs = copy.deepcopy(bundle)
    obs["rules"][0]["required_mode"] = "observe"
    yield obs, dict(receipt, bundle_sha256=dhrithi.content_digest(obs)), dep, None
    big_bundle, big_receipt = _big_pair(300)
    big_receipt["coverage"][7]["mode"] = "observe"
    del big_receipt["coverage"][11]
    yield big_bundle, big_receipt, dep, [dict(event, rule_id="rule-3")]
    # refused inputs: the same exception, code, message and issues
    yield bundle, dict(receipt, coverage=[]), dep, None
    yield bundle, dict(receipt, extra=1), dep, None
    yield dict(bundle, rules="x"), receipt, dep, None
    yield bundle, receipt, "not an identifier", None
    yield bundle, receipt, dep, [dict(event, time="yesterday")]
    yield "{", receipt, dep, None
    yield bundle, '{"a":1,"a":2}', dep, None
    yield bundle, dict(receipt, producer="café"), dep, None


@pytest.mark.parametrize("case", list(_cases()))
def test_lean_coverage_equals_the_full_envelope(case: Case) -> None:
    _assert_same(case)


def test_assess_coverage_takes_the_lean_native_result() -> None:
    bundle, receipt = wire("contract"), wire("receipt")
    lean, err = _native.assess_coverage_lean(
        to_text(bundle), to_text(receipt), receipt["deployment_id"], ""
    )
    assert err is None and lean is not None
    assert lean[0] == "supported"
    lean, err = _native.assess_coverage_lean(to_text(bundle), "{", "d", "")
    assert lean is None and err is not None
    assert json.loads(err)["error"]["code"] == "invalid_json"


claim_field = st.sampled_from(
    ["rule_id", "operation", "scope", "unit", "enforcement_point", "mode"]
)
claim_value = st.sampled_from(
    [
        "retrieval-attempt-ceiling",
        "retrieve",
        "root_run",
        "worker",
        "reserved_attempts",
        "completed_calls",
        "before_dispatch",
        "after_dispatch",
        "after_export",
        "enforce",
        "observe",
        "unsupported",
        "other",
    ]
)


@settings(max_examples=200, deadline=None)
@given(
    edits=st.lists(st.tuples(st.integers(0, 3), claim_field, claim_value), max_size=6),
    with_events=st.booleans(),
)
def test_lean_coverage_equals_the_full_envelope_for_mutated_receipts(
    edits: list[tuple[int, str, str]], with_events: bool
) -> None:
    bundle, receipt = _big_pair(4)
    for i, field, value in edits:
        receipt["coverage"][i][field] = value
    events = [dict(wire("decision"), rule_id="rule-1")] if with_events else None
    _assert_same((bundle, receipt, receipt["deployment_id"], events))
