# Contributing to Dhrithi

1. Read [AGENTS.md](AGENTS.md): it holds the boundaries every change keeps.
2. `make install` (needs [uv](https://docs.astral.sh/uv/) and [Rust](https://rustup.rs)); it builds the extension
   through maturin. After a Rust edit, `uv sync` or `make develop` rebuilds it (`[tool.uv] cache-keys` watch the
   Rust sources).
3. `make verify` must pass. It needs no files outside this repository. To also run the specification's own
   runner and the byte comparison with the specification, set `SPEC_VAULT` to a copy of the specification
   vault (the folder that holds `Specs/` and `Lab/`). Without it, those two steps are skipped with a message.
4. When user-facing behaviour changes, add a scenario in `acceptance/features/` and run `make acceptance-wheel`.
   The gate must not say BLOCK.
5. A new or changed acceptance criterion needs a named test and a row in `scripts/traceability.py`; run
   `.venv/bin/python scripts/traceability.py` to regenerate `docs/traceability.md`.
6. Update `CHANGELOG.md` under *Unreleased*. Use Conventional Commits (`feat:`, `fix:`, `docs:`, `build:`).
7. Releases are published from CI-built wheels and the CI-built sdist only, never from local builds: a local
   build embeds this machine's paths in the wheel's SBOM. `make publish-pypi` refuses such a wheel.

## How this repo differs from the pure-Python house layout

- **maturin, not hatchling.** The wheel is built by maturin from `crates/dhrithi-python`; the version lives only
  in the workspace `Cargo.toml` (`dynamic = ["version"]`), and a test checks Cargo, the wheel metadata and
  `dhrithi.__version__` agree. The Python sources are in `python/dhrithi/`, not `src/`.
- **Host wheel selection.** `dist/` can hold wheels for several platforms (`make dist-linux` adds manylinux
  wheels). `scripts/scan_dist.py` installs what it scans, so `make scan-dist` copies only the wheel this machine
  can install, plus the sdist, into `target/scan-dist/`. `make acceptance-dist` and `make conformance-wheel` use
  `--no-index --find-links dist`, which picks the compatible wheel by itself.
- **Rust gates.** `cargo fmt`, `cargo clippy -D warnings`, `cargo test` and `cargo deny` are part of `make verify`;
  `make audit` runs `cargo audit`.
- `acceptance/harness.py`, `scripts/scan_dist.py` and `scripts/prepush_scan.py` are byte-identical copies from
  Ananke Plexus. Change them there.
