"""The shipped JSON Schema files: well-formed Draft 2020-12, closed, named after their record, and
reachable through ``dhrithi.schema`` and ``dhrithi schema``."""

from __future__ import annotations

import json
from typing import Any

import pytest
from jsonschema import Draft202012Validator

import dhrithi
from dhrithi import cli

#: Every versioned record a third party produces or consumes.
EXPECTED = {
    # v1 wire profile (the specification's files)
    "dhrithi.contract/1",
    "dhrithi.receipt/1",
    "dhrithi.decision/1",
    # budget ledger and provenance
    "dhrithi.reservation/1",
    "dhrithi.settlement/1",
    "dhrithi.manifest/1",
    "dhrithi.migration/1",
    # observation windows
    "dhrithi.obs-window/1",
    "dhrithi.obs-projection/1",
    "dhrithi.obs-events/1",
    "dhrithi.obs-event-normalization/1",
    "dhrithi.obs-series/1",
    "dhrithi.obs-series-projection/1",
    # SLO evaluation
    "dhrithi.slo-window/1",
    "dhrithi.slo-window-result/1",
    "dhrithi.slo-alert/1",
    "dhrithi.slo-alert-result/1",
    "dhrithi.slo-experiment/1",
    "dhrithi.slo-experiment-result/1",
    "dhrithi.slo-fixtures/1",
    "dhrithi.slo-fixture-quality/1",
    "dhrithi.slo-series/1",
    "dhrithi.slo-series-result/1",
    # capability binding
    "dhrithi.bind-request/1",
    "dhrithi.bind-result/1",
    # regression cases
    "dhrithi.regression-candidate/1",
    "dhrithi.regression-case/1",
    "dhrithi.case-evaluation/1",
    "dhrithi.case-result/1",
    "dhrithi.evaluation-manifest/1",
    "dhrithi.evaluation-result/1",
    "dhrithi.causal-check/1",
    "dhrithi.causal-check-result/1",
    "dhrithi.oracle-review/1",
    "dhrithi.oracle-book/1",
}

V1 = {"dhrithi.contract/1", "dhrithi.receipt/1", "dhrithi.decision/1"}


def test_every_record_has_a_shipped_schema() -> None:
    assert set(dhrithi.schema_names()) == EXPECTED


def _objects(node: Any, path: str = "$") -> list[tuple[str, dict[str, Any]]]:
    out: list[tuple[str, dict[str, Any]]] = []
    if isinstance(node, dict):
        if node.get("type") == "object" or "properties" in node:
            out.append((path, node))
        for k, v in node.items():
            out += _objects(v, f"{path}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            out += _objects(v, f"{path}[{i}]")
    return out


@pytest.mark.parametrize("name", sorted(EXPECTED - V1))
def test_schema_is_draft_2020_12_closed_and_names_its_record(name: str) -> None:
    s = dhrithi.schema(name)
    assert s["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    Draft202012Validator.check_schema(s)
    assert s["properties"]["schema"] == {"const": name}
    assert "schema" in s["required"]
    for path, obj in _objects(s):
        if "properties" in obj or obj.get("type") == "object":
            closed = obj.get("additionalProperties") is False or "patternProperties" in obj
            closed = closed or obj.get("unevaluatedProperties") is False
            closed = closed or isinstance(obj.get("additionalProperties"), dict)
            assert closed, f"{name}: object at {path} is open"


def test_name_forms_resolve_to_the_same_file() -> None:
    text = dhrithi.schema_text("dhrithi.obs-window/1")
    assert dhrithi.schema_text("obs-window/1") == text
    assert dhrithi.schema_text("obs-window") == text
    with pytest.raises(KeyError, match="known"):
        dhrithi.schema_text("dhrithi.nothing/1")


def test_cli_prints_a_shipped_schema(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["schema", "dhrithi.reservation/1"]) == 0
    printed = capsys.readouterr().out
    assert json.loads(printed) == dhrithi.schema("dhrithi.reservation/1")
    assert cli.main(["schema"]) == 0
    assert capsys.readouterr().out.split() == sorted(EXPECTED)
    assert cli.main(["schema", "dhrithi.nothing/1"]) == 2
