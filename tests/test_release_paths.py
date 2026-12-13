"""The publish guard: a wheel that embeds this machine's home directory (a local build's SBOM or native
module) is refused; a CI-built wheel, whose paths name the runner's home, passes."""

from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "check_release_paths.py"


def wheel(path: Path, members: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w") as z:
        for name, data in members.items():
            z.writestr(name, data)
    return path


def run(home: Path, *files: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--home", str(home), *map(str, files)],
        capture_output=True,
        text=True,
        check=False,
    )


def test_a_wheel_naming_the_local_home_is_refused(tmp_path: Path) -> None:
    home = tmp_path / "Users" / "someone"
    sbom = b'{"components":[{"purl":"pkg:cargo/x","properties":[{"value":"%s/.cargo/x"}]}]}'
    bad = wheel(
        tmp_path / "dhrithi-0.1.0-cp311-abi3-macosx_11_0_arm64.whl",
        {
            "dhrithi/_native.abi3.so": b"\x7fELF ok",
            "dhrithi-0.1.0.dist-info/sboms/dhrithi-python.cyclonedx.json": sbom
            % str(home).encode(),
        },
    )
    done = run(home, bad)
    assert done.returncode == 1, done
    assert "sboms/dhrithi-python.cyclonedx.json" in done.stderr
    assert "CI-built" in done.stderr


def test_a_native_module_naming_the_local_home_is_refused(tmp_path: Path) -> None:
    home = tmp_path / "home" / "dev"
    bad = wheel(
        tmp_path / "dhrithi-0.1.0-cp311-abi3-manylinux2014_x86_64.whl",
        {"dhrithi/_native.abi3.so": b"panic at " + str(home).encode() + b"/src/lib.rs"},
    )
    done = run(home, bad)
    assert done.returncode == 1, done
    assert "_native.abi3.so" in done.stderr


def test_a_ci_built_wheel_passes(tmp_path: Path) -> None:
    home = tmp_path / "Users" / "someone"
    ci = wheel(
        tmp_path / "dhrithi-0.1.0-cp311-abi3-manylinux2014_x86_64.whl",
        {
            "dhrithi/_native.abi3.so": b"/home/runner/work/dhrithi/src/lib.rs",
            "dhrithi-0.1.0.dist-info/sboms/dhrithi-python.cyclonedx.json": (
                b'{"x":"/home/runner/.cargo/registry/src"}'
            ),
        },
    )
    sdist = tmp_path / "dhrithi-0.1.0.tar.gz"
    sdist.write_bytes(b"not scanned")
    done = run(home, ci, sdist)
    assert done.returncode == 0, done


def test_no_wheel_is_an_error(tmp_path: Path) -> None:
    assert run(tmp_path / "h").returncode == 2
