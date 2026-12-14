"""The figure palette, copied from the site's theme layer (website/src/styles/dhrithi.css, light theme).

Figures draw on their own solid card in these colours, so a figure reads the same on GitHub (light or dark), on
PyPI and on the site. ``check_palette()`` compares every value with the CSS file; the figure check fails when the
theme changes and this file does not.
"""

from __future__ import annotations

import re
from pathlib import Path

THEME_CSS = Path(__file__).resolve().parents[2] / "website" / "src" / "styles" / "dhrithi.css"

# CSS custom property (without the leading --) -> value. Light theme only: figures carry their own ground.
PALETTE: dict[str, str] = {
    "bg": "#f6f4ee",
    "bg-2": "#efebe1",
    "surface": "#ffffff",
    "surface-2": "#f4f1e9",
    "ink": "#1b2333",
    "muted": "#535a69",
    "line": "#e2ddd0",
    "brand": "#1f3f7a",
    "code-bg": "#f2efe6",
    "lapis": "#2f5aa8",
    "lapis-soft": "#e2e9f6",
    "lapis-ink": "#1f3f7a",
    "ochre": "#c88a2c",
    "ochre-soft": "#f7ebd5",
    "ochre-ink": "#74490a",
    "sage": "#5f8f6c",
    "sage-soft": "#e1eee4",
    "sage-ink": "#2c5638",
    "slate": "#66768d",
    "slate-soft": "#e5e9ef",
    "slate-ink": "#364357",
    "clay": "#b45c45",
    "clay-soft": "#f5e1da",
    "clay-ink": "#873724",
}


class P:
    """Attribute access to the palette: ``P.lapis``, ``P.lapis_soft``, ``P.ink`` ..."""

    bg = PALETTE["bg"]
    bg_2 = PALETTE["bg-2"]
    surface = PALETTE["surface"]
    surface_2 = PALETTE["surface-2"]
    ink = PALETTE["ink"]
    muted = PALETTE["muted"]
    line = PALETTE["line"]
    brand = PALETTE["brand"]
    code_bg = PALETTE["code-bg"]
    lapis = PALETTE["lapis"]
    lapis_soft = PALETTE["lapis-soft"]
    lapis_ink = PALETTE["lapis-ink"]
    ochre = PALETTE["ochre"]
    ochre_soft = PALETTE["ochre-soft"]
    ochre_ink = PALETTE["ochre-ink"]
    sage = PALETTE["sage"]
    sage_soft = PALETTE["sage-soft"]
    sage_ink = PALETTE["sage-ink"]
    slate = PALETTE["slate"]
    slate_soft = PALETTE["slate-soft"]
    slate_ink = PALETTE["slate-ink"]
    clay = PALETTE["clay"]
    clay_soft = PALETTE["clay-soft"]
    clay_ink = PALETTE["clay-ink"]


# Meaning of colour, used the same way in every figure:
#   lapis  - the record or line that holds (a contract, a passing gate)
#   ochre  - a limit, a boundary, the focus of the moment
#   sage   - accepted, covered, pass
#   clay   - refused, missing, fail (drawn dashed where it is a path)
#   slate  - neutral, not assessed, waiting
TONES: dict[str, tuple[str, str, str]] = {
    # tone -> (strong, soft fill, ink on soft)
    "lapis": (P.lapis, P.lapis_soft, P.lapis_ink),
    "ochre": (P.ochre, P.ochre_soft, P.ochre_ink),
    "sage": (P.sage, P.sage_soft, P.sage_ink),
    "slate": (P.slate, P.slate_soft, P.slate_ink),
    "clay": (P.clay, P.clay_soft, P.clay_ink),
}

# Terminal walkthrough theme (term_flow keys), from the same palette: a dark ink panel on the stone card.
TERM_THEME: dict[str, str] = {
    "bg": P.bg,
    "panel": P.ink,
    "bar": "#273145",
    "ink": "#eef1f6",
    "muted": "#a8b0bf",
    "accent": "#e3b264",
    "accent2": "#9fbaf0",
    "ok": "#8fc19c",
    "warn": "#e3b264",
    "err": "#e39a85",
    "card": P.surface,
    "card_on": P.lapis_soft,
    "line": P.line,
    "title": P.ink,
    "card_muted": P.muted,
}


def check_palette(css_path: Path = THEME_CSS) -> list[str]:
    """Differences between PALETTE and the light-theme block of the site's CSS (empty when they agree)."""
    css = css_path.read_text(encoding="utf-8")
    block = re.search(r":root\s*\{(.*?)\}", css, re.S)
    if block is None:
        return [f"{css_path}: no :root block"]
    found = dict(re.findall(r"--([a-z0-9-]+)\s*:\s*(#[0-9a-fA-F]{3,8})\s*;", block.group(1)))
    problems = []
    for key, value in sorted(PALETTE.items()):
        if found.get(key, "").lower() != value:
            problems.append(
                f"palette {key}: figures use {value}, {css_path.name} has {found.get(key)}"
            )
    return problems
