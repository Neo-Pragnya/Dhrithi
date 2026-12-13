# Releasing Dhrithi

The version lives only in the workspace `Cargo.toml`. `tests/test_packaging.py` checks that Cargo, the wheel
metadata and `dhrithi.__version__` agree.

## Before tagging

```bash
make verify              # Rust and Python gates, conformance, traceability, the wheel on Python 3.11
make acceptance-wheel    # capability scenarios against the built wheel; the gate must not say BLOCK
make dist dist-linux     # host wheel, sdist, manylinux2014 x86_64 and aarch64 (zig)
make scan                # distribution scan of the host wheel and sdist
```

Move the *Unreleased* entries in `CHANGELOG.md` under `## [X.Y.Z] — YYYY-MM-DD`.

## The release workflow

Pushing a tag `vX.Y.Z` runs `.github/workflows/release-pypi.yml`:

1. **version**: the tag must equal the Cargo version.
2. **build** (`wheels.yml`): abi3 wheels for manylinux2014 x86_64 and aarch64, macOS arm64 and x86_64, Windows
   x86_64, plus the sdist. Each wheel the runner can execute is smoke-tested on Python 3.11 and runs the
   conformance vectors.
3. **acceptance**, **dist-scan** and **trivy** on the exact artifacts.
4. **provenance**: build attestations.
5. **publish**: OIDC Trusted Publishing to PyPI, falling back to a `UV_PUBLISH_TOKEN` or `PYPI_API_TOKEN` secret in
   the `pypi` environment; then a GitHub release with the changelog section as notes.

`release-testpypi.yml` does the same for TestPyPI once the repository variable `TESTPYPI_ENABLED` is `true`.

## Publishing by hand

Releases are published from CI-built artifacts only (the wheels and sdist of the release workflow), never from
local builds: a wheel built on a developer machine embeds that machine's paths (under the home directory) in its
SBOM, `*.dist-info/sboms/*.json`. The SBOM stays on.

`make publish-testpypi` and `make publish-pypi` read only the token line from the local, git-ignored `.env` and
never print it. Use them only when the workflow cannot run, after downloading the workflow's artifacts into an
emptied `dist/`. Both first run `scripts/check_release_paths.py`, which refuses the upload when any wheel in
`dist/` contains the home directory path.
