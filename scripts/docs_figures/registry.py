"""Where figure generators and explainer-data generators register themselves.

    from registry import figure, explainer

    @figure("canonical-bytes")            # writes docs/assets/figures/canonical-bytes.svg
    def canonical_bytes() -> str:
        ...call dhrithi, draw with svgkit.Figure, return fig.render()

    @explainer("validation-gates")        # writes website/src/data/validation-gates.json
    def validation_gates() -> dict:
        ...call dhrithi for each scenario, return the recorded runs

Generators live in modules named ``fig_*.py``, ``explain_*.py`` or ``ev_*.py`` in this folder; ``build.py``
imports every such module, so registering is all a new generator needs. Names are unique across modules.
A name may contain one ``/`` to place the output in a subfolder (``ev/redelivery``).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

FigureFn = Callable[[], str]
ExplainerFn = Callable[[], dict[str, Any]]

FIGURES: dict[str, FigureFn] = {}
EXPLAINERS: dict[str, ExplainerFn] = {}

_NAME = re.compile(r"^(?:[a-z0-9]+/)?[a-z0-9][a-z0-9-]*$")


def _check(name: str, table: dict[str, Any]) -> None:
    if not _NAME.match(name):
        raise ValueError(
            f"name {name!r}: use lowercase letters, digits and hyphens (optionally one folder/)"
        )
    if name in table:
        raise ValueError(f"name {name!r} is registered twice")


def figure(name: str) -> Callable[[FigureFn], FigureFn]:
    """Register a function returning the SVG text of ``docs/assets/figures/<name>.svg``."""

    def deco(fn: FigureFn) -> FigureFn:
        _check(name, FIGURES)
        FIGURES[name] = fn
        return fn

    return deco


def explainer(name: str) -> Callable[[ExplainerFn], ExplainerFn]:
    """Register a function returning the recorded runs written to ``website/src/data/<name>.json``."""

    def deco(fn: ExplainerFn) -> ExplainerFn:
        _check(name, EXPLAINERS)
        EXPLAINERS[name] = fn
        return fn

    return deco
