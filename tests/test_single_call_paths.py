"""The lean single-call paths give the same answers as the general ones.

- ``to_text`` writes plain trees natively (``_native.dumps_plain``) and falls back to the general
  conversion for anything else, so errors are reported exactly as before.
- ``assess_coverage`` reuses the previous call's parsed bundle when the bundle text is the same.
- ``evaluate_slo_window`` returns its fields natively and parses the full record only on demand.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import dhrithi
from dhrithi import _native
from dhrithi._signals import call
from tests.fixtures import wire
from tests.signals_fixtures import slo_window

ascii_text = st.text(alphabet=st.characters(min_codepoint=0, max_codepoint=127), max_size=12)
plain = st.recursive(
    st.none() | st.booleans() | st.integers(-(2**63), 2**63 - 1) | ascii_text,
    lambda inner: st.lists(inner, max_size=4) | st.dictionaries(ascii_text, inner, max_size=4),
    max_leaves=20,
)


@settings(max_examples=300, deadline=None)
@given(plain)
def test_native_dumps_of_a_plain_tree_parses_back_to_the_same_value(value: Any) -> None:
    text = _native.dumps_plain(value)
    assert text is not None
    assert json.loads(text) == value
    assert text.isascii()


def _escaped(s: str) -> str:
    """The string form ``dumps_plain`` has always written: short escapes for ``"``, ``\\``,
    newline, carriage return and tab; ``\\u00XX`` for other control characters and DEL."""
    short = {'"': '\\"', "\\": "\\\\", "\n": "\\n", "\r": "\\r", "\t": "\\t"}
    out = []
    for c in s:
        if c in short:
            out.append(short[c])
        elif ord(c) < 0x20 or ord(c) == 0x7F:
            out.append(f"\\u{ord(c):04x}")
        else:
            out.append(c)
    return '"' + "".join(out) + '"'


@settings(max_examples=500, deadline=None)
@given(st.lists(ascii_text, min_size=1, max_size=4))
def test_native_dumps_writes_strings_byte_for_byte_as_before(parts: list[str]) -> None:
    value = {p: p for p in parts}
    expected = "{" + ",".join(f"{_escaped(k)}:{_escaped(v)}" for k, v in value.items()) + "}"
    assert _native.dumps_plain(value) == expected
    assert _native.dumps_plain(["", '"\\\x00\x1f\x7f a\tb']) == (
        '["","\\"\\\\\\u0000\\u001f\\u007f a\\tb"]'
    )


@pytest.mark.parametrize(
    "value",
    [
        {"a": 1.5},
        {1: "int key"},
        {"name": "café"},
        [float("nan")],
        {"big": 2**64},
        {"set": {1, 2}},
        [b"bytes"],
    ],
)
def test_anything_not_plain_falls_back_to_the_general_path(value: Any) -> None:
    assert _native.dumps_plain(value) is None


def test_errors_are_reported_as_before_on_the_fallback() -> None:
    with pytest.raises(dhrithi.ValidationError) as non_str_key:
        dhrithi.validate({1: "x"}, "decision")  # type: ignore[dict-item]
    assert non_str_key.value.code == "invalid_type"
    report = dhrithi.validate(dict(wire("decision"), limit_inclusive=1.5), "decision")
    assert not report.valid and "float_not_allowed" in report.codes


def test_coverage_with_a_reused_bundle_equals_a_fresh_read() -> None:
    bundle, receipt = wire("contract"), wire("receipt")
    dep = receipt["deployment_id"]
    other = dict(bundle, release_id="rel-other")
    texts = [json.dumps(bundle), json.dumps(other), json.dumps(bundle), json.dumps(bundle)]
    reports = [dhrithi.assess_coverage(t, receipt, dep) for t in texts]
    assert reports[0] == reports[2] == reports[3]
    assert reports[1].status != reports[0].status  # the other bundle is not served from the cache
    assert reports[0].bundle_sha256 == dhrithi.content_digest(bundle)
    assert reports[1].bundle_sha256 == dhrithi.content_digest(other)


def test_lean_slo_window_equals_the_full_record() -> None:
    for eligible, bad in [(1000, 6), (0, 0), (10000, 144)]:
        req = slo_window(eligible, bad)
        full = call("slo_window", req)
        r = dhrithi.evaluate_slo_window(req)
        assert r.raw == full["window"] | {"burn_rate": full["burn_rate"]}
        assert r.definition_sha256 == full["definition"]["sha256"]
        assert (r.window_id, r.status.value) == (
            full["window"]["window_id"],
            full["window"]["status"],
        )
        assert (r.eligible, r.bad) == (eligible, bad)
        expect = full["burn_rate"]
        assert (r.burn_rate is None) == (expect is None)
        if r.burn_rate is not None:
            assert r.burn_rate.reduced == expect["reduced"]
            assert r.burn_rate.decimal == expect["decimal"]
    with pytest.raises(dhrithi.ValidationError):
        dhrithi.evaluate_slo_window(dict(slo_window(1, 0), objective="1.5"))
