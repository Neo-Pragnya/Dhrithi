"""DHR-WIRE and the v1 wire profile through the public Python API."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import pytest

import dhrithi
from tests.fixtures import FIXTURE_DIGEST, REPO, wire, wire_text

DEPLOYMENT = dhrithi.DeploymentRef("guide-canary-01")

# SHA-256 of the specification's schema files; the shipped copies must stay byte-identical.
SPEC_SCHEMA_SHA256 = {
    "dhrithi-contract-v1.schema.json": "2ac3b9709788e59ac2a196cbe73fb7a0ebf2a5dec1fbe83c382153bff27de9ad",
    "dhrithi-decision-v1.schema.json": "7b9e1c659d230b8293e4f2356a5bfa433cd6fbe84f4aa778013649c95b75f29d",
    "dhrithi-receipt-v1.schema.json": "74dd33ae582a8a08be62f842656352d328f6fd0de86f0a0c40f3d01f2d8078af",
}


def test_dhr_wire_ac02_observe_only_receipt_passes_shape_but_fails_preventive_coverage() -> None:
    """DHR-WIRE-AC02: a shape-valid observe-only receipt for a mandatory preventive rule.

    Shape validation passes; preventive coverage fails (0 of 1) and the rule is reported as
    observation-only with the mode mismatch named.
    """
    receipt = wire("receipt")
    receipt["coverage"][0]["mode"] = "observe"
    assert dhrithi.validate(receipt).valid
    report = dhrithi.assess_coverage(wire("contract"), receipt, DEPLOYMENT)
    assert report.status is dhrithi.CoverageStatus.INSUFFICIENT_COVERAGE
    assert report.preventive == dhrithi.Ratio(0, 1)
    assert report.observational == dhrithi.Ratio(1, 1)
    rule = report.rules[0]
    assert rule.assessment is dhrithi.RuleAssessment.OBSERVE_ONLY
    assert rule.mismatches == (dhrithi.Mismatch("mode", "enforce", "observe"),)


def test_dhr_wire_ac02_enforce_claim_at_export_is_not_preventive() -> None:
    """DHR-WIRE-AC02 (R08 shape): an `enforce` claim after export names the enforcement point."""
    receipt = wire("receipt")
    receipt["coverage"][0]["enforcement_point"] = "after_export"
    assert dhrithi.validate(receipt).valid
    report = dhrithi.assess_coverage(wire("contract"), receipt, DEPLOYMENT)
    assert report.status is dhrithi.CoverageStatus.INSUFFICIENT_COVERAGE
    assert report.rules[0].assessment is dhrithi.RuleAssessment.UNSUPPORTED
    assert [m.field for m in report.rules[0].mismatches] == ["enforcement_point"]


def test_dhr_wire_ac01_matching_receipt_is_eligible_for_a_preventive_gate() -> None:
    """DHR-WIRE-AC01: bundle and receipt agree on rule, mode, scope and deployment → supported 1/1.

    The report labels this a capability claim: exercised is not assessed without events and
    completeness is never assessed here.
    """
    report = dhrithi.assess_coverage(wire("contract"), wire("receipt"), DEPLOYMENT)
    assert report.status is dhrithi.CoverageStatus.SUPPORTED
    assert report.preventive == dhrithi.Ratio(1, 1)
    assert report.bundle_sha256 == FIXTURE_DIGEST
    assert report.evidence == {
        "supported": "claimed_by_receipt",
        "exercised": "not_assessed",
        "complete": "not_assessed",
    }
    assert report.rules[0].exercised is None


def test_exercised_is_counted_separately_from_supported() -> None:
    """Supported (claimed) and exercised (an event demonstrates a case) are reported separately."""
    stray = dict(wire("decision"), deployment_id="guide-canary-02", event_id="evt-x")
    report = dhrithi.assess_coverage(
        wire("contract"), wire("receipt"), DEPLOYMENT, [wire("decision"), stray]
    )
    assert report.rules[0].exercised == 1
    assert report.unmatched_events == 1
    assert report.evidence["exercised"] == "assessed_from_events"
    # An observe-only receipt can be exercised yet still not be preventive coverage.
    receipt = wire("receipt")
    receipt["coverage"][0]["mode"] = "observe"
    report = dhrithi.assess_coverage(wire("contract"), receipt, DEPLOYMENT, [wire("decision")])
    assert report.rules[0].exercised == 1
    assert report.preventive == dhrithi.Ratio(0, 1)


def test_dhr_wire_ac05_unknown_major_rejected_before_semantics_with_reason_code() -> None:
    """DHR-WIRE-AC05: a receipt with schema major 2 → unsupported_major before any comparison.

    Other defects in the record (wrong deployment, unknown field) are not evaluated or reported.
    The importer refuses a major-2 decision with the same code and keeps it in its rejection log.
    """
    receipt = dict(wire("receipt"), schema="dhrithi.receipt/2", deployment_id="elsewhere", extra=1)
    report = dhrithi.assess_coverage(wire("contract"), receipt, DEPLOYMENT)
    assert report.status is dhrithi.CoverageStatus.UNSUPPORTED_MAJOR
    assert [(r.code, r.field) for r in report.reasons] == [
        ("unsupported_major", "$.receipt.schema")
    ]
    assert report.rules == () and report.preventive is None
    assert dhrithi.validate(receipt).codes == ("unsupported_major",)
    store = dhrithi.EvidenceStore.memory("t")
    with pytest.raises(dhrithi.UnsupportedVersionError) as exc:
        dhrithi.record_event(store, dict(wire("decision"), schema="dhrithi.decision/2"))
    assert exc.value.code == "unsupported_major"
    assert [r.code for r in store.rejections()] == ["unsupported_major"]
    assert store.events() == ()


def test_shape_invalid_receipt_raises_validation_error_with_paths() -> None:
    receipt = dict(wire("receipt"), extra_key="x")
    with pytest.raises(dhrithi.ValidationError) as exc:
        dhrithi.assess_coverage(wire("contract"), receipt, DEPLOYMENT)
    assert exc.value.code == "unknown_field"
    assert exc.value.issues[0].path == "$.receipt.extra_key"


def test_fixture_bundle_digest_reproduced_through_the_canonical_serializer() -> None:
    """The fixture digest from Specs/wire/contract.json, from text and from a parsed object."""
    assert dhrithi.content_digest(wire_text("contract").encode()) == FIXTURE_DIGEST
    assert dhrithi.content_digest(wire("contract")) == FIXTURE_DIGEST
    canonical = dhrithi.canonical_bytes(wire("contract"))
    assert hashlib.sha256(canonical).hexdigest() == FIXTURE_DIGEST
    assert canonical == json.dumps(wire("contract"), sort_keys=True, separators=(",", ":")).encode()


STRICT_REJECTIONS: list[tuple[str, str]] = [
    ('{"a":1,"a":1}', "duplicate_key"),
    ('{"a":1.0}', "float_not_allowed"),
    ('{"a":2e1}', "float_not_allowed"),
    ('{"a":"café"}', "non_ascii_string"),
    ('{"a":"\\u00e9"}', "non_ascii_string"),
    ('{"a":9007199254740992}', "unsafe_integer"),
    ('{"a":-9007199254740992}', "unsafe_integer"),
    ('{"a":NaN}', "invalid_json"),
    ('{"a":1', "invalid_json"),
    ("[" * 64 + "]" * 64, "nesting_too_deep"),
]


@pytest.mark.parametrize(("text", "code"), STRICT_REJECTIONS)
def test_strict_reader_rejects_out_of_profile_text_with_stable_codes(text: str, code: str) -> None:
    with pytest.raises(dhrithi.ValidationError) as exc:
        dhrithi.loads_strict(text)
    assert exc.value.code == code


def test_strict_reader_size_bound_and_round_trip() -> None:
    with pytest.raises(dhrithi.ValidationError) as exc:
        dhrithi.loads_strict('"' + "a" * (17 << 20) + '"')
    assert exc.value.code == "input_too_large"
    assert dhrithi.loads_strict(b'{"b":[1,true,null],"a":"x"}') == {"a": "x", "b": [1, True, None]}
    with pytest.raises(dhrithi.ValidationError):
        dhrithi.loads_strict(b"\xff")


@pytest.mark.parametrize(
    ("value", "code"),
    [
        ({"a": 0.5}, "float_not_allowed"),
        ({"a": "☃"}, "non_ascii_string"),
        ({"a": 2**53}, "unsafe_integer"),
        ({1: "x"}, "invalid_type"),
        ({"a": [{2: 1}]}, "invalid_type"),
        ({"a": {1, 2}}, "invalid_type"),
    ],
)
def test_python_values_outside_the_profile_are_rejected(value: Any, code: str) -> None:
    with pytest.raises(dhrithi.ValidationError) as exc:
        dhrithi.canonical_bytes(value)
    assert exc.value.code == code


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [
        ("time", "2026-02-30T00:00:00Z", "invalid_time"),
        ("time", "2026-01-01T00:00:00+00:00", "invalid_time"),
        ("time", "2026-01-01T00:00:60Z", "invalid_time"),
        ("schema", "unexpected/2", "unsupported_major"),
        ("schema", "dhrithi.decision/2", "unsupported_major"),
        ("extra_key", "unrecognized", "unknown_field"),
        ("current", -1, "out_of_range"),
        ("requested_increment", 0, "out_of_range"),
        ("current", "3", "invalid_type"),
        ("bundle_sha256", "ABC", "invalid_digest"),
        ("event_id", "-bad", "invalid_identifier"),
        ("scope", "worker", "invalid_value"),
        ("action", "admit_before_dispatch", "action_contradicts_limit"),
    ],
)
def test_decision_negative_controls(field: str, value: Any, code: str) -> None:
    report = dhrithi.validate(dict(wire("decision"), **{field: value}))
    assert not report.valid
    assert report.codes[0] == code


def test_wire_examples_validate_and_kinds_are_inferred() -> None:
    for name in ("contract", "receipt", "decision"):
        report = dhrithi.validate(wire_text(name))
        assert report.valid and report.kind == name and report.schema == f"dhrithi.{name}/1"
    assert dhrithi.validate(wire("contract"), "receipt").codes == ("unsupported_major",)
    assert dhrithi.validate("[1,2]").codes == ("unsupported_major",)
    assert dhrithi.validate('{"a":1.5}').codes == ("float_not_allowed",)
    assert dhrithi.validate(dict(wire("contract"), rules=[])).codes == ("empty_array",)
    assert dhrithi.validate(dict(wire("receipt"), coverage="x")).codes == ("invalid_type",)
    assert dhrithi.validate(dict(wire("receipt"), coverage=[1])).codes == ("not_an_object",)
    with pytest.raises(dhrithi.ValidationError):
        dhrithi.validate(wire("contract"), "bundle")


def test_shipped_schemas_are_byte_identical_to_the_specification() -> None:
    schemas = Path(dhrithi.__file__).parent / "schemas"
    for name, digest in SPEC_SCHEMA_SHA256.items():
        assert hashlib.sha256((schemas / name).read_bytes()).hexdigest() == digest


def test_shipped_schemas_agree_with_the_native_validator() -> None:
    """Cross-check: the Draft 2020-12 schemas and the Rust validator accept and reject alike."""
    jsonschema = pytest.importorskip("jsonschema")
    schemas = Path(dhrithi.__file__).parent / "schemas"
    checker = jsonschema.FormatChecker()
    checker.checks("date-time")(
        lambda v: isinstance(v, str) and dhrithi.validate(dict(wire("decision"), time=v)).valid
    )
    for name in ("contract", "receipt", "decision"):
        schema = json.loads((schemas / f"dhrithi-{name}-v1.schema.json").read_text())
        validator = jsonschema.Draft202012Validator(schema, format_checker=checker)
        item = wire(name)
        variants = [
            item,
            dict(item, schema="unexpected/2"),
            dict(item, extra_key="x"),
            dict(item, subject=""),
        ]
        if name == "decision":
            variants += [dict(item, time="2026-02-30T00:00:00Z"), dict(item, limit_inclusive=-1)]
        for v in variants:
            assert validator.is_valid(v) == dhrithi.validate(v, name).valid, v


def test_vendored_vectors_match_the_specification_when_available() -> None:
    """The vendored vectors, wire examples and v1 schema files are the specification's own bytes.

    Needs the specification vault: set ``SPEC_VAULT`` to the folder that holds ``Specs/`` and
    ``Lab/``. Without it the test is skipped; the vendored copies in ``conformance/`` and the shipped
    schemas are still exercised by every other test.
    """
    root = os.environ.get("SPEC_VAULT", "").strip()
    if not root:
        pytest.skip("SPEC_VAULT is not set; the specification comparison needs the vault")
    vault = Path(root) / "Specs"
    if not vault.is_dir():
        pytest.skip(f"SPEC_VAULT={root} has no Specs/ folder")
    spec = json.loads((vault / "fixtures" / "conformance.json").read_text())
    keep = [v for v in spec if v["operation"] in ("coverage", "decision", "redelivery", "verdict")]
    ours = json.loads((REPO / "conformance" / "vectors" / "dhrithi-v1.json").read_text())
    assert ours == keep
    for name in ("contract", "receipt", "decision"):
        spec_bytes = (vault / "wire" / f"{name}.json").read_bytes()
        assert spec_bytes == (REPO / "conformance" / "wire" / f"{name}.json").read_bytes()
        schema = f"dhrithi-{name}-v1.schema.json"
        spec_schema = (vault / "schemas" / schema).read_bytes()
        assert spec_schema == (REPO / "python" / "dhrithi" / "schemas" / schema).read_bytes()


@pytest.mark.parametrize("kind", ["contract", "receipt", "decision"])
def test_validate_report_schema_echoes_the_record_for_a_newer_major(kind: str) -> None:
    """Open question 22, decided in 0.1.2: when ``validate`` refuses a record for a newer major,
    the report's ``schema`` is the record's own value, and the supported version stays in the
    ``unsupported_major`` issue's message. Before 0.1.2 ``schema`` was the supported version. Every
    validating entry point (``validate``, ``validate_bytes``, ``validate_many`` and
    ``RecordCheck.report``) gives the same report."""
    record = dict(wire(kind), schema=f"dhrithi.{kind}/2")
    report = dhrithi.validate(record)
    assert (report.valid, report.kind, report.schema) == (False, kind, f"dhrithi.{kind}/2")
    assert [(i.code, i.path, i.message) for i in report.issues] == [
        (
            "unsupported_major",
            "$.schema",
            f'schema "dhrithi.{kind}/2"; this reader supports "dhrithi.{kind}/1" only',
        )
    ]
    raw = json.dumps(record).encode()
    check = dhrithi.validate_bytes(raw)
    assert check.schema == f"dhrithi.{kind}/2"
    assert check.report() == report
    (many,) = dhrithi.validate_many([raw])
    assert many.schema == f"dhrithi.{kind}/2" and many.report() == report
    assert dhrithi.validate(raw) == report
    assert dhrithi.validate(json.dumps(record)) == report


def test_validate_report_schema_for_other_refusals_is_unchanged() -> None:
    """Only a refusal because of the record's ``schema`` value echoes it. A valid record, a record
    with other issues, a missing ``schema`` and an unknown record kind report what they did
    before: the supported version, or null when no kind is known."""
    assert dhrithi.validate(wire("contract")).schema == "dhrithi.contract/1"
    bad = dict(wire("receipt"), deployment_id="")
    assert dhrithi.validate(bad).schema == "dhrithi.receipt/1"
    missing = {k: v for k, v in wire("decision").items() if k != "schema"}
    report = dhrithi.validate(missing, kind="decision")
    assert (report.schema, report.codes) == ("dhrithi.decision/1", ("unsupported_major",))
    assert dhrithi.validate({"schema": "other.thing/1"}).schema is None
    # An explicit kind and a record naming another schema: the record's value is what arrived.
    other = dhrithi.validate(wire("receipt"), kind="contract")
    assert (other.kind, other.schema, other.codes) == (
        "contract",
        "dhrithi.receipt/1",
        ("unsupported_major",),
    )
