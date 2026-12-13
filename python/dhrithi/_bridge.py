"""Conversion between Python values and the JSON text the native module reads and writes.

No domain rule lives here: the profile checks (floats, non-ASCII, unsafe integers, duplicate keys)
all happen in the Rust reader. This module only turns Python objects into JSON text and envelopes
back into results or typed exceptions.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from dhrithi import _native
from dhrithi.errors import FAMILIES, DhrithiError, Issue, ValidationError


def _keys_are_strings(value: Any) -> bool:
    """True when every object key under ``value`` is a ``str`` (no path strings are built)."""
    if type(value) is dict or isinstance(value, Mapping):
        for key, item in value.items():
            if not isinstance(key, str):
                return False
            if (type(item) is dict or type(item) is list or isinstance(item, Mapping | tuple)) and (
                not _keys_are_strings(item)
            ):
                return False
        return True
    if isinstance(value, list | tuple):
        for item in value:
            if (type(item) is dict or type(item) is list or isinstance(item, Mapping | tuple)) and (
                not _keys_are_strings(item)
            ):
                return False
    return True


def _check_keys(value: Any, path: str) -> None:
    """Reject object keys that are not strings (``json.dumps`` would silently stringify them)."""
    if _keys_are_strings(value):
        return
    _check_keys_located(value, path)


def _check_keys_located(value: Any, path: str) -> None:
    """The located check: raises for the first non-string key, with its path."""
    if isinstance(value, Mapping):
        for key, item in value.items():
            if not isinstance(key, str):
                where = f"{path}.{key!r}"
                raise ValidationError(
                    "invalid_type",
                    f"object keys must be strings, found {type(key).__name__}",
                    (Issue("invalid_type", where, "object keys must be strings"),),
                )
            _check_keys_located(item, f"{path}.{key}")
    elif isinstance(value, list | tuple):
        for i, item in enumerate(value):
            _check_keys_located(item, f"{path}[{i}]")


def check_encodable(
    text: str, what: str = "document", code: str = "invalid_json", path: str = "$"
) -> None:
    """Refuse a ``str`` holding a lone surrogate (it has no UTF-8 form, so the native module
    cannot be handed it) with a typed error instead of a bare ``UnicodeEncodeError``."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValidationError(
            code,
            f"{what} is not valid Unicode text: {exc.reason} at index {exc.start}",
            (Issue(code, path, f"lone surrogate at index {exc.start}"),),
        ) from None


def text_arg(value: Any, what: str, code: str = "invalid_identifier") -> Any:
    """A ``str`` argument handed to the native module (an identifier, a kind, a path), checked
    for a lone surrogate first. Anything that is not a non-ASCII ``str`` is returned unchanged."""
    if isinstance(value, str) and not value.isascii():
        check_encodable(value, what, code, f"$.{what}")
    return value


def to_text(value: Any, *, str_is_text: bool = True) -> str:
    """JSON text for a document argument.

    ``str`` is passed through unchanged as JSON text (parsed strictly by the native reader) unless
    ``str_is_text`` is false, in which case it is a JSON string value; ``bytes`` is always JSON
    text and must be UTF-8. Anything with a ``to_json()`` method is converted first. Mappings and sequences
    are serialized with ``json.dumps`` (ASCII escapes, NaN kept as a token) so the native reader
    sees, and rejects with its own reason code, any float, non-ASCII string or unsafe integer.
    """
    if isinstance(value, str) and str_is_text:
        if not value.isascii():
            check_encodable(value)
        return value
    if isinstance(value, bytes | bytearray):
        try:
            return bytes(value).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValidationError(
                "invalid_json", "document is not UTF-8", (Issue("invalid_json", "$", str(exc)),)
            ) from None
    if type(value) is dict or type(value) is list:
        # plain trees are written by the native module in one walk; None means "not plain"
        # (a non-str key, a float, a non-ASCII string, another type) and the general path below
        # reports it exactly as before
        fast = _native.dumps_plain(value)
        if fast is not None:
            return fast
    to_json = getattr(value, "to_json", None)
    if callable(to_json):
        value = to_json()
    try:
        _check_keys(value, "$")
        return json.dumps(value, ensure_ascii=True, allow_nan=True)
    except RecursionError:
        # nesting far beyond the profile's bound (or a reference cycle): the native reader would
        # refuse it as too deep, so report that instead of letting the interpreter's error escape
        raise ValidationError(
            "nesting_too_deep",
            "the value nests deeper than the interpreter can serialize (or contains a cycle)",
            (Issue("nesting_too_deep", "$", "nesting too deep"),),
        ) from None
    except (TypeError, ValueError) as exc:
        raise ValidationError(
            "invalid_type",
            f"value is not JSON-serializable: {exc}",
            (Issue("invalid_type", "$", str(exc)),),
        ) from None


def error_from(envelope: Mapping[str, Any]) -> DhrithiError:
    """The typed exception for an error envelope."""
    err = envelope["error"]
    issues = tuple(Issue(i["code"], i["path"], i["message"]) for i in err.get("issues", ()))
    cls = FAMILIES.get(err.get("family", "validation"), DhrithiError)
    return cls(err["code"], err["message"], issues)


def result(envelope_text: str) -> Any:
    """Unwrap a native envelope, raising the typed exception on error."""
    envelope = json.loads(envelope_text)
    if envelope["ok"]:
        return envelope["result"]
    raise error_from(envelope)
