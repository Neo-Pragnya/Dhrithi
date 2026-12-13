"""Property tests: the Rust canonical form against the standard-library reference serializer."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

import dhrithi

SAFE = 9_007_199_254_740_991
ascii_text = st.text(alphabet=st.characters(min_codepoint=0, max_codepoint=127), max_size=12)
profile_values: st.SearchStrategy[Any] = st.recursive(
    st.none() | st.booleans() | st.integers(-SAFE, SAFE) | ascii_text,
    lambda inner: st.lists(inner, max_size=5) | st.dictionaries(ascii_text, inner, max_size=5),
    max_leaves=30,
)


def reference_digest(value: Any) -> str:
    text = json.dumps(
        value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@settings(max_examples=300, deadline=None)
@given(profile_values)
def test_digest_matches_the_reference_serializer(value: Any) -> None:
    """Differential: Rust canonical bytes equal the reference `json.dumps(sort_keys, ensure_ascii)`."""
    assert dhrithi.content_digest(value) == reference_digest(value)


@settings(max_examples=200, deadline=None)
@given(profile_values)
def test_canonical_is_idempotent_and_round_trips(value: Any) -> None:
    once = dhrithi.canonical_bytes(value)
    assert dhrithi.loads_strict(once) == value
    assert dhrithi.canonical_bytes(once) == once


@settings(max_examples=100, deadline=None)
@given(st.integers(0, 50), st.integers(1, 50), st.integers(0, 100))
def test_admission_is_inclusive(current: int, increment: int, limit: int) -> None:
    d = dhrithi.evaluate_admission(current, increment, limit)
    assert d.admitted == (current + increment <= limit)
    assert d.used_after == (current + increment if d.admitted else current)


@settings(max_examples=100, deadline=None)
@given(st.lists(st.sampled_from(["pass", "fail", "unknown"]), min_size=1, max_size=8))
def test_verdict_is_order_independent(statuses: list[str]) -> None:
    a = dhrithi.aggregate_verdict(statuses).status
    b = dhrithi.aggregate_verdict(list(reversed(statuses))).status
    assert a == b
