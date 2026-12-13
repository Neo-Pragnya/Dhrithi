"""Packaging: one version source, typed package, shipped schemas, no runtime dependencies."""

from __future__ import annotations

import hashlib
import importlib.metadata
import itertools
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import dhrithi
from tests.fixtures import REPO


def test_version_agrees_across_cargo_metadata_and_module() -> None:
    cargo = tomllib.loads((REPO / "Cargo.toml").read_text())["workspace"]["package"]["version"]
    assert dhrithi.__version__ == cargo
    assert importlib.metadata.version("dhrithi") == cargo
    pyproject = tomllib.loads((REPO / "pyproject.toml").read_text())
    assert pyproject["project"]["dynamic"] == ["version"]


def test_typed_package_and_package_data() -> None:
    pkg = Path(dhrithi.__file__).parent
    assert (pkg / "py.typed").exists()
    assert (pkg / "_native.pyi").exists()
    shipped = {p.name for p in (pkg / "schemas").glob("*.json")}
    assert {
        "dhrithi-contract-v1.schema.json",
        "dhrithi-decision-v1.schema.json",
        "dhrithi-receipt-v1.schema.json",
    } <= shipped
    assert len(shipped) == len(dhrithi.schema_names())  # every file is a named record


def test_no_runtime_dependencies() -> None:
    assert importlib.metadata.requires("dhrithi") in (None, [])
    pyproject = tomllib.loads((REPO / "pyproject.toml").read_text())
    assert pyproject["project"]["dependencies"] == []


def test_python_m_dhrithi_and_public_names() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "dhrithi", "--version"], capture_output=True, text=True, check=False
    )
    assert proc.returncode == 0 and proc.stdout.strip() == f"dhrithi {dhrithi.__version__}"
    for name in dhrithi.__all__:
        assert hasattr(dhrithi, name), name


# SHA-256 of names the repository must not contain (a third-party runtime product, an outside
# individual). Stored as digests so that this test does not itself name them.
_BANNED_DIGESTS = frozenset(
    {
        "793486c915f2823406eaf32f0b9b305b7f3dd26970f07225484076cda311f53a",
        "f663563d379892015e43490aa5916a65a1aaad08bbaec304b8afb94db20279fd",
    }
)


def _named(text: str) -> bool:
    words = re.findall(r"[a-z]+", text.lower())
    candidates = set(words) | {a + b for a, b in itertools.pairwise(words)}
    return any(hashlib.sha256(w.encode()).hexdigest() in _BANNED_DIGESTS for w in candidates)


def test_banned_name_check_passes_neutral_wording() -> None:
    assert not _named("an agent runtime and a runtime adapter")


def test_no_named_third_party_runtime_product_in_tracked_files() -> None:
    """The repository describes Dhrithi in its own words (no external runtime product names)."""
    files = subprocess.run(
        ["git", "ls-files"], cwd=REPO, capture_output=True, text=True, check=True
    ).stdout.split()
    hits = [
        f for f in files if (REPO / f).is_file() and _named((REPO / f).read_text(errors="ignore"))
    ]
    assert hits == []
