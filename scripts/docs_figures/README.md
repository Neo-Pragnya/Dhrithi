# Docs figure kit

Everything the docs show that came from running Dhrithi is generated here: animated SVG figures, terminal
walkthroughs, the data the site's explainers step through, and the checks that keep examples and doc code blocks
true. Standard library plus `dhrithi` only.

**Truth rule.** Every number, status, field name, command and output line in a figure, walkthrough, explainer or
page comes from running the package. Nothing is invented, rounded for looks, or "illustrative". If the real output
is awkward to show, choose a different real input.

## Commands

Run with a Python that has this version of `dhrithi` installed (`DOCS_PYTHON=...` for `make`; the project venv by
default).

| Command | Does |
| --- | --- |
| `make docs-figures` | Regenerate `docs/assets/figures/`, `docs/assets/flows/` and `website/src/data/` from fresh runs |
| `make docs-figures-check` | Regenerate into a temp folder, re-run every walkthrough command, fail on any difference |
| `make docs-flows-capture` | Re-run walkthrough sessions and record their real output in `flows/*.json` |
| `make examples-check` | Run every example and every checked doc block; fail on any difference |
| `make examples-update` | Rewrite expected outputs and checked doc blocks from fresh runs (review the diff) |
| `python scripts/docs_figures/build.py list` | What is registered |

`tests/test_docs_figures.py` runs both checks and the SVG checker under pytest, so CI covers them.

## Files

| File | What |
| --- | --- |
| `build.py` | The command line above. Imports every `fig_*.py`, `explain_*.py` and `ev_*.py` module here |
| `registry.py` | `@figure(name)` and `@explainer(name)` decorators |
| `svgkit.py` | Drawing and animation helpers (`Figure`, `text`, `box`, `pill`, `arrow`, `tick`, `cross`, ...) |
| `palette.py` | Colours from `website/src/styles/dhrithi.css` (checked against the file on every build) |
| `checker.py` | Refuses an SVG that breaks the rules below (`python checker.py FILE...`) |
| `flows.py` | Walkthrough specs: run, compare, draw (through `term_flow.py`) |
| `term_flow.py` | Vendored from the living-diagrams skill, local changes marked in its header |
| `examples.py` | Runs `examples/` and checks the marked code blocks in `docs/` |
| `realdata.py` | `load(name)` / `text(name)` for `examples/data/` (figures use the examples' inputs) |
| `fig_contracts.py`, `explain_contracts.py` | Contracts-side figures and explainer data |
| `flows/*.json` | Walkthrough specs with their recorded output |

## Rules for every figure

- **Self-contained.** CSS `@keyframes` in the SVG's own `<style>`. No `<script>`, no event attributes, no external
  references (fonts by name only, no images, no links, no `url()` except `url(#id)`). The checker refuses anything
  else.
- **The still picture is the story.** Draw the *finished* state; animation only moves things into it.
  `@media (prefers-reduced-motion: reduce)` and the `#static` fragment (`x.svg#static`, used by the site under
  `?motion=static`) both show that finished state. A printed page or a paused frame must be correct.
- **Words.** `<title>` and `<desc>` say in words what the picture shows, with its real values. Text is real
  `<text>`, escaped, at least 13 px at natural width. Natural width 960-1200 (use 960 unless you need more).
  Keep labels that carry the meaning at 15 px or more: on the site a figure is shown about 820 px wide, and on a
  phone it scrolls sideways at 720 px. If a figure is dense, split it in two.
- **Own card.** The figure draws its own rounded stone card (`Figure` does this), so it reads on GitHub light and
  dark, on PyPI and on the site.
- **Timing.** One loop of 8-20 s. At least 3 s of finished picture before the loop resets (`Figure.render` refuses
  less). Motion carries meaning: a digest travelling to the record that names it, a bar filling to its limit, a
  gate closing. Nothing moves for decoration.
- **Colour means the same thing everywhere.** lapis: the record or line that holds. ochre: a limit or the focus of
  the moment. sage: accepted, covered, pass. clay: refused, missing, fail (dashed when it is a path). slate:
  neutral, waiting, not assessed.
- **Deterministic.** Same code, same bytes on every platform: sorted iteration, `svgkit.num()` for numbers, no
  timestamps, files written with `newline="\n"`.
- **Fail loudly.** Use `expect(condition, "what the figure relies on")` for every fact the drawing assumes, so a
  change in the package fails the build instead of drawing a stale story.

## Add a figure

Put it in a `fig_*.py` module (Area B: `ev_*.py`), register it, call the package, draw:

```python
import dhrithi
from palette import P
from realdata import load
from registry import figure
from svgkit import Figure, box, expect, heading, ink, pill, text


@figure("my-figure")  # -> docs/assets/figures/my-figure.svg
def my_figure() -> str:
    bundle = dhrithi.compile_contract(load("requirements.json"), "guide-r7")  # a real run
    expect(len(bundle.bundle["rules"]) == 1, "the fixture has one rule")
    fig = Figure(
        "my-figure",
        width=960,
        height=300,
        loop=12,
        title="One rule, one digest",
        desc=f"The bundle digest starts {bundle.bundle_sha256[:12]}.",
    )
    heading(fig, "One rule, one digest", "Compiled from examples/data/requirements.json.")
    fig.add(
        box(36, 110, 400, 120, tone="lapis", cls="b"),
        text(56, 150, "Contract bundle", size=20, weight=700, fill=ink("lapis"), cls="b"),
    )
    fig.add(pill(56, 200, f"sha256 {bundle.bundle_sha256[:12]}…", tone="ochre", cls="seal"))
    fig.appear("b", at=0.4)  # fade in at 0.4 s
    fig.pop("seal", at=1.6)  # small scale-up at 1.6 s
    return fig.render()
```

Then `make docs-figures`, look at it (see "Look at it" below), and reference it from a page with a relative path:
`![what the picture shows, in words](../assets/figures/my-figure.svg)`.

### `svgkit` reference

Drawing (each returns SVG text; `cls` names a class to animate):
`text(x, y, s, size=16, weight=400, fill=P.ink, anchor="start", font="sans"|"mono"|"serif", cls=None, italic=False)`,
`rect(x, y, w, h, fill, stroke, width, rx, dash, cls)`, `box(x, y, w, h, tone, dash=False, cls)` (soft card in a
tone), `line(...)`, `path(d, ...)`, `arrow(x1, y1, x2, y2, stroke, width, dash, cls)`, `circle(cx, cy, r, ...)`,
`tick(cx, cy, tone="sage", cls)`, `cross(cx, cy, tone="clay", cls)`, `pill(x, y, s, tone, size=15, cls, mono=True)`
and `pill_width(s, size, mono)`, `group(cls, *children, transform=None)`, `heading(fig, title, subtitle)`.
Colours: `P.<name>` (`P.lapis`, `P.lapis_soft`, `P.lapis_ink`, ...), `strong(tone)`, `ink(tone)`.
Text: `short_digest(d, n=12)` (real prefix plus an ellipsis), `esc`, `attr`, `num`. Checks: `expect(cond, what)`.

Animation (on `Figure`; times in seconds on the shared loop): `appear(cls, at, dur=0.4)`,
`travel(cls, at, dur, dx=0, dy=0, show_at=None)` (arrives at the drawn position after moving by dx, dy),
`grow(cls, at, dur, axis="x", origin="left center")`, `pop(cls, at, dur=0.35)`, `flash(cls, at, dur=1.2)`
(visible only during the window; draw it with `opacity="0"`), `disappear(cls, at, dur)`, and raw
`anim(cls, [(t, "css"), ...], origin=None)`. A CSS animation replaces an element's `transform` attribute, so do
not animate an element that has one; wrap it in a `group` instead.

## Add a walkthrough

Write `flows/<id>.json` with commands only, then capture their real output:

```json
{
  "id": "validate-good-bad",
  "title": "dhrithi validate on a good and a bad file",
  "subtitle": "Real output, synthetic files from examples/data",
  "rows": 18,
  "files": {"contract.json": "examples/data/contract.json"},
  "steps": [{"title": "A good file", "text": "Exit 0, no issues."}],
  "session": [{"cmd": "dhrithi validate contract.json", "step": 0, "show_exit": true}]
}
```

`make docs-flows-capture` runs each command in a fresh empty folder holding only `files` (repository paths;
folders are copied), with `NO_COLOR=1 COLUMNS=100` and the tested Python's `bin/` first on `PATH`, and writes
`output` and `exit` into the spec. Then `make docs-figures` draws `docs/assets/flows/<id>.svg`. Per command:
`keep: [[start, end], ...]` draws only those output lines (an elision line counts the rest), `show_exit: true` adds
`# exit N`, `pause` holds after it, `note` adds a `#` narration line, `step` ticks a rail card. The check re-runs
every command and fails if the output or exit status changed. Keep it to 4-7 commands.

## Add an example

`examples/<name>.py` (Area B: `examples/evidence/<name>.py`) with a docstring that says what it shows. It runs from
its own folder with `python -I`, so read inputs as `data/<file>` (or `../data/<file>` from a subfolder) and print
nothing machine-specific (no temp paths, no times). Then:

```bash
make examples-update      # writes examples/expected/<name>.txt (or examples/<folder>/expected/<name>.txt)
make examples-check
```

Quote it in a page so the check keeps the page true. An HTML comment right before a fenced block ties the block to
something real (GitHub hides the comment, the site drops it):

````markdown
<!-- example: first_run.py -->
```python
```

<!-- expected: first_run.py -->
```text
```

<!-- console: data -->
```console
$ dhrithi validate requirements.json
$ echo $?
```
````

- `example: PATH` — the block is the file `examples/PATH`, byte for byte (any file, for example
  `data/receipt.json`).
- `expected: PATH` — the block is that example's expected output.
- `console: FOLDER` — each `$ ` line runs in a fresh copy of `examples/FOLDER` (one copy per block, commands in
  order), and the lines after it are exactly what it printed. `$ echo $?` prints the previous exit status.

Write the blocks empty (or with only the `$` lines) and run `make examples-update` to fill them.

## Add an explainer

An explainer steps through recorded runs on the site. Register a function that runs the package for each scenario
and returns the data; the site never computes a domain answer.

```python
from registry import explainer


@explainer("my-explainer")  # -> website/src/data/my-explainer.json (Area B: "ev/name")
def my_explainer() -> dict:
    report = dhrithi.validate(raw)  # a real run per scenario
    return {
        "kind": "stepper",  # or "finder" (a filterable table, see below)
        "title": "...",
        "intro": "...",
        "source": f"Recorded with dhrithi {dhrithi.__version__} by scripts/docs_figures/my_module.py",
        "rowsLabel": ["Gate", "Result"],  # column headings of the state table
        "scenarios": [
            {
                "id": "valid",
                "label": "A valid contract",
                "summary": "...",
                "input": raw,
                "inputLabel": "valid.json",  # optional, shown folded
                "steps": [
                    {
                        "title": "Strict read",
                        "text": "...",
                        "rows": [
                            {
                                "label": "Strict read",
                                "value": "passed",
                                "tone": "ok",
                                "note": "optional",
                            }
                        ],
                        "output": "real output text",
                        "outputLabel": "what produced it",
                    }
                ],
            }
        ],
    }
```

Row tones: `ok` (sage), `fail` (clay), `focus` (ochre), `wait` (dashed, muted), `info` (slate). A finder is
`{"kind": "finder", "title", "intro", "source", "columns": [...], "rows": [[...], ...], "filterColumn": i,
"codeColumns": [i, ...]}`.

Place it in a page with `<!-- explainer: my-explainer -->` on its own line (`<!-- explainer: ev/name -->` for a
subfolder). `website/src/lib/remark-explainers.ts` marks the spot, `rehype-explainers.ts` builds the markup from the
JSON, and `components/Explainers.astro` adds the picker, stepper and filters. Without JavaScript every scenario and
step is shown in order. Keyboard: Tab to the buttons, arrow keys step.

## Look at it

Reading the code is not checking it. Build the site (`SITE_BASE=/Dhrithi/ npm run build` in `website/`), serve
the parent of `dist` over `http://127.0.0.1` (never a `file://` URL), and drive the installed Chrome with
`Skills/living-diagrams/scripts/cdp_check.mjs`: 1400 px and 390 px wide, mid-animation and final, light and dark,
and `?motion=static`. Fix overlapping text, clipped labels and low contrast before committing.

## File names

- Figures: `docs/assets/figures/<name>.svg`; names are lowercase words joined by hyphens, saying what is shown
  (`three-records`, `canonical-bytes`). Area B: `ev-` prefix (`ev-redelivery`) or an `ev/` folder name.
- Walkthroughs: `scripts/docs_figures/flows/<id>.json` -> `docs/assets/flows/<id>.svg` (Area B: `ev-<id>`).
- Explainer data: `website/src/data/<name>.json` (Area B: `website/src/data/ev/<name>.json`).
- Examples: `examples/<snake_name>.py` + `examples/expected/<snake_name>.txt`; Area B in `examples/evidence/`.
