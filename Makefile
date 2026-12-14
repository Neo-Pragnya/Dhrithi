.PHONY: help check-uv install develop fmt fmt-check rust-lint rust-test deny audit lint format format-check typecheck \
        test coverage conformance conformance-spec traceability py-compat py-compat-wheel verify wheel build \
        build-check dist dist-linux sbom trivy-scan security scan scan-dist acceptance acceptance-wheel \
        acceptance-dist conformance-wheel bench release-paths-check publish-testpypi publish-pypi docs-site docs-check \
        docs-figures docs-figures-check docs-flows-capture examples-check examples-update clean

UV := uv
# cargo lives in ~/.cargo/bin; zig (for dist-linux) is installed into the project venv
export PATH := $(HOME)/.cargo/bin:$(CURDIR)/.venv/bin:$(PATH)
# maturin refuses to build while a conda environment is active
unexport CONDA_PREFIX

VERSION := $(shell sed -n 's/^version = "\(.*\)"/\1/p' Cargo.toml | head -1)
PY_MIN := $(shell sed -n 's/^requires-python = ">=\(.*\)"/\1/p' pyproject.toml | head -1)
PYTHON := .venv/bin/python
# The specification vault (read-only; not part of this repository). Set SPEC_VAULT to the folder holding
# Specs/ and Lab/ to also run the specification's own runner and the byte comparison with the vendored
# copies. Unset, those two steps are skipped and everything in conformance/ still runs.
SPEC_VAULT ?=
export SPEC_VAULT
SUITES := coverage decision redelivery verdict
# The wheel this machine can install, for scan-dist (dist/ may hold every platform's wheel)
HOST_WHEEL_TAG := $(if $(filter Darwin,$(shell uname -s)),macosx,manylinux*_$(shell uname -m))

help:
	@echo "make install | verify | acceptance-wheel | dist | dist-linux | bench | scan | clean"

# ── Toolchain ────────────────────────────────────────────────────────────────────────────────────────────────
check-uv:
	@command -v $(UV) >/dev/null || { echo "Install uv: https://docs.astral.sh/uv/"; exit 1; }
	@command -v cargo >/dev/null || { echo "Install Rust: https://rustup.rs"; exit 1; }

# uv sync builds the extension through maturin (editable install); [tool.uv] cache-keys rebuild it after Rust edits
install: check-uv
	$(UV) sync

develop:
	VIRTUAL_ENV=$(CURDIR)/.venv .venv/bin/maturin develop -q --uv

# ── Rust quality ─────────────────────────────────────────────────────────────────────────────────────────────
fmt:
	cargo fmt --all
fmt-check:
	cargo fmt --all -- --check
rust-lint:
	cargo clippy --workspace --all-targets -- -D warnings
rust-test:
	cargo test --workspace
deny:
	cargo deny check
audit:
	cargo audit

# Docs kit and examples; term_flow.py is vendored byte for byte apart from its marked local changes
DOCS_LINT := $(filter-out scripts/docs_figures/term_flow.py,$(wildcard scripts/docs_figures/*.py)) \
  $(filter-out examples/guide-agent/%,$(wildcard examples/*.py examples/*/*.py))

# ── Python quality ───────────────────────────────────────────────────────────────────────────────────────────
lint:
	$(UV) run ruff check python tests conformance scripts/traceability.py scripts/check_release_paths.py benchmarks acceptance $(DOCS_LINT)
format:
	$(UV) run ruff format python tests conformance scripts/traceability.py scripts/check_release_paths.py benchmarks acceptance $(DOCS_LINT)
format-check:
	$(UV) run ruff format --check python tests conformance scripts/traceability.py scripts/check_release_paths.py benchmarks acceptance $(DOCS_LINT)
typecheck:
	$(UV) run mypy
test:
	$(UV) run pytest
coverage:
	$(UV) run pytest --cov=dhrithi --cov-report=term --cov-report=xml --cov-fail-under=85

# The vendored vectors through conformance/adapter.py, plus the Draft 2020-12 schema cross-check
conformance:
	$(PYTHON) conformance/run.py --schemas
# The specification's own runner, four suites, through the adapter (skipped when the vault is absent)
conformance-spec:
	@if [ -z "$(SPEC_VAULT)" ]; then \
	  echo "SPEC_VAULT is not set; skipping the specification runner (the vendored vectors in conformance/ still run)"; \
	elif [ -f "$(SPEC_VAULT)/Lab/check_specs.py" ]; then \
	  for s in $(SUITES); do \
	    out=$$($(PYTHON) "$(SPEC_VAULT)/Lab/check_specs.py" --suite $$s --adapter $(CURDIR)/conformance/adapter.py) || exit 1; \
	    echo "spec runner: $$(echo "$$out" | tr -d ' \n')"; done; \
	  if $(PYTHON) -c 'import jsonschema' 2>/dev/null; then \
	    $(PYTHON) "$(SPEC_VAULT)/Lab/check_specs.py" --schemas >/dev/null && echo "spec runner --schemas: pass" || exit 1; \
	  else echo "spec runner --schemas: skipped (jsonschema not installed in this environment)"; fi; \
	else echo "SPEC_VAULT=$(SPEC_VAULT) has no Lab/check_specs.py" >&2; exit 1; fi

traceability:
	$(PYTHON) scripts/traceability.py --check

# The oldest Python the wheel claims: source compiles there, and the built wheel imports and runs there
py-compat:
	$(UV) run -q --no-project --python $(PY_MIN) python -I -m compileall -q python
py-compat-wheel:
	$(UV) run -q --no-project --isolated --no-cache --python $(PY_MIN) --no-index --find-links dist --with dhrithi==$(VERSION) \
	  python -I scripts/py_compat.py

# Rust fmt/clippy/test/deny, ruff, mypy strict, pytest with the coverage floor, conformance, traceability,
# and the built wheel on the oldest supported Python
verify: fmt-check rust-lint rust-test deny lint format-check typecheck coverage conformance conformance-spec \
        traceability py-compat wheel py-compat-wheel

# ── Build ────────────────────────────────────────────────────────────────────────────────────────────────────
# Build-machine paths (the cargo registry, the toolchain, this checkout) would otherwise be embedded in
# the shipped binary's panic locations; map them to neutral prefixes for every wheel build
REMAP_PATHS := --remap-path-prefix=$(HOME)/.cargo/registry/src=/cargo-registry \
  --remap-path-prefix=$(HOME)/.rustup=/rustup --remap-path-prefix=$(CURDIR)=/dhrithi
# The host wheel only (dist/ may also hold Linux wheels from dist-linux)
wheel:
	find python -name __pycache__ -type d -prune -exec rm -rf {} +
	RUSTFLAGS="$(REMAP_PATHS)" VIRTUAL_ENV=$(CURDIR)/.venv .venv/bin/maturin build --release --out dist
build: wheel
build-check: build
	$(UV) run --with twine twine check dist/dhrithi-$(VERSION)*
dist: wheel
	VIRTUAL_ENV=$(CURDIR)/.venv .venv/bin/maturin sdist --out dist
# manylinux2014 wheels via zig, including the bundled SQLite (needs ziglang in the venv: make install)
dist-linux:
	rustup target add x86_64-unknown-linux-gnu aarch64-unknown-linux-gnu
	find python -name __pycache__ -type d -prune -exec rm -rf {} +
	RUSTFLAGS="$(REMAP_PATHS)" VIRTUAL_ENV=$(CURDIR)/.venv .venv/bin/maturin build --release --zig \
	  --target x86_64-unknown-linux-gnu --compatibility manylinux2014 --out dist
	RUSTFLAGS="$(REMAP_PATHS)" VIRTUAL_ENV=$(CURDIR)/.venv .venv/bin/maturin build --release --zig \
	  --target aarch64-unknown-linux-gnu --compatibility manylinux2014 --out dist
# Kept out of dist/ so a publish never uploads it
sbom:
	mkdir -p target/sbom
	$(UV) run --with cyclonedx-bom cyclonedx-py environment --output-format json --output-file target/sbom/dhrithi-$(VERSION).cdx.json

# ── Security ─────────────────────────────────────────────────────────────────────────────────────────────────
trivy-scan:
	trivy fs . --exit-code 1 --severity CRITICAL,HIGH --ignore-unfixed --ignorefile .trivyignore --format table \
	  --skip-dirs target --skip-dirs .venv --skip-dirs .acceptance-venv --skip-dirs .conformance-venv
security: trivy-scan deny audit
# scan_dist.py installs each wheel to inspect it, so it is given the host wheel and the sdist only (see CONTRIBUTING.md)
scan: dist scan-dist
scan-dist:
	rm -rf target/scan-dist && mkdir -p target/scan-dist
	cp "$$(ls -t dist/dhrithi-$(VERSION)-*$(HOST_WHEEL_TAG)*.whl | head -1)" dist/dhrithi-$(VERSION).tar.gz target/scan-dist/
	$(UV) run --no-project python scripts/scan_dist.py --dist target/scan-dist --out scan-report $(SCAN_ARGS)

# ── Acceptance (capability scenarios + release gate) ─────────────────────────────────────────────────────────
ACCEPTANCE_VENV := .acceptance-venv
CONFORMANCE_VENV := .conformance-venv
ACCEPTANCE_ARGS ?=
acceptance:
	$(UV) run pytest acceptance -n auto -p no:cacheprovider $(ACCEPTANCE_ARGS)
acceptance-wheel: wheel acceptance-dist conformance-wheel
# The suite against the built wheel in a fresh venv; --no-index picks this machine's wheel from dist/ and
# --no-cache stops uv reusing an earlier build of the same version from its cache
acceptance-dist:
	rm -rf $(ACCEPTANCE_VENV)
	$(UV) venv -q --python 3.12 $(ACCEPTANCE_VENV)
	$(UV) pip install -q --python $(ACCEPTANCE_VENV)/bin/python pytest pytest-bdd pytest-xdist pyyaml
	$(UV) pip install -q --no-cache --python $(ACCEPTANCE_VENV)/bin/python --no-index --find-links dist dhrithi==$(VERSION)
	ACCEPTANCE_BIN_DIR=$(CURDIR)/$(ACCEPTANCE_VENV)/bin $(ACCEPTANCE_VENV)/bin/python -m pytest acceptance \
	  -n auto -p no:cacheprovider $(ACCEPTANCE_ARGS)
# INT-RELEASE-AC02: a venv holding only the wheel (no numeric backend, no Ananke, no credentials) passes the
# vendored vectors and, when the vault is present, the specification runner's four suites
conformance-wheel:
	rm -rf $(CONFORMANCE_VENV)
	$(UV) venv -q --python 3.12 $(CONFORMANCE_VENV)
	$(UV) pip install -q --no-cache --python $(CONFORMANCE_VENV)/bin/python --no-index --find-links dist dhrithi==$(VERSION)
	$(UV) pip list --python $(CONFORMANCE_VENV)/bin/python
	env -u UV_PUBLISH_TOKEN -u UV_PUBLISH_TOKEN_TESTPYPI $(CONFORMANCE_VENV)/bin/python -I conformance/run.py
	$(MAKE) --no-print-directory conformance-spec PYTHON=$(CONFORMANCE_VENV)/bin/python

# ── Benchmarks ───────────────────────────────────────────────────────────────────────────────────────────────
# Rebuilds the extension in release mode first; writes benchmarks/results.json and benchmarks/RESULTS.md
bench:
	@test -n "$(SPEC_VAULT)" || { echo "make bench needs SPEC_VAULT (the reference functions live in the vault)"; exit 1; }
	VIRTUAL_ENV=$(CURDIR)/.venv .venv/bin/maturin develop -q --uv --release
	$(PYTHON) benchmarks/bench.py --spec-vault "$(SPEC_VAULT)"
.PHONY: bench-signals
# Window projection and SLO evaluation against a pure-Python reference; writes benchmarks/signals-RESULTS.md
bench-signals:
	VIRTUAL_ENV=$(CURDIR)/.venv .venv/bin/maturin develop -q --uv --release
	$(PYTHON) benchmarks/signals_bench.py

# ── Publish (run by hand after review; only the token line of .env is read, never printed) ──
# Only CI-built artifacts are published: a locally built wheel embeds this machine's paths in its SBOM,
# so the upload is refused when any wheel in dist/ contains the home directory
release-paths-check:
	$(PYTHON) scripts/check_release_paths.py dist/dhrithi-$(VERSION)*
publish-testpypi: release-paths-check py-compat-wheel
	@set -a; eval "$$(grep -E '^UV_PUBLISH_TOKEN_TESTPYPI=' .env)"; set +a; \
	  UV_PUBLISH_TOKEN="$$UV_PUBLISH_TOKEN_TESTPYPI" $(UV) publish --publish-url https://test.pypi.org/legacy/ \
	  dist/dhrithi-$(VERSION)*
publish-pypi: release-paths-check py-compat-wheel
	@set -a; eval "$$(grep -E '^UV_PUBLISH_TOKEN=' .env)"; set +a; $(UV) publish dist/dhrithi-$(VERSION)*

# ── Documentation site (website/: Astro, reads docs/ directly; needs Node 22) ─────────────────────────────────
# SITE_BASE=/Dhrithi/ builds the site as GitHub Pages serves it; unset, it is served from /.
docs-site:
	cd website && npm ci && $(if $(SITE_BASE),SITE_BASE=$(SITE_BASE) )npm run build
docs-check: docs-site
	python3 website/scripts/check_site.py website/dist --base $(or $(SITE_BASE),/)

# ── Documentation figures, walkthroughs and examples (scripts/docs_figures/, see its README) ──────────────────
# Each figure, walkthrough and explainer data file is generated from a real run of the package, so these need a
# Python with dhrithi installed: the project venv by default, or DOCS_PYTHON=/path/to/python (any venv with
# `pip install dhrithi` of this version). tests/test_docs_figures.py runs the two checks under pytest.
DOCS_PYTHON ?= $(PYTHON)
# Regenerate docs/assets/figures, docs/assets/flows and website/src/data from fresh runs
docs-figures:
	$(DOCS_PYTHON) scripts/docs_figures/build.py write
# Regenerate into a temp folder and re-run every walkthrough command; fail on any difference
docs-figures-check:
	$(DOCS_PYTHON) scripts/docs_figures/build.py check
# Re-run walkthrough sessions and record their real output in scripts/docs_figures/flows/*.json
docs-flows-capture:
	$(DOCS_PYTHON) scripts/docs_figures/build.py capture
# Run every example and every checked code block in docs/; fail on any difference
examples-check:
	$(DOCS_PYTHON) scripts/docs_figures/build.py examples
# Rewrite examples/**/expected/*.txt and the checked doc blocks from fresh runs (review the diff)
examples-update:
	$(DOCS_PYTHON) scripts/docs_figures/build.py examples --update

clean:
	rm -rf build dist .pytest_cache .mypy_cache .ruff_cache htmlcov coverage.xml .coverage trivy-* scan-report \
	  $(ACCEPTANCE_VENV) $(CONFORMANCE_VENV) acceptance/report target/scan-dist
