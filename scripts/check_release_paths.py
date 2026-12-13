#!/usr/bin/env python3
"""Refuse to publish a wheel that embeds this machine's home directory.

Releases are published from CI-built artifacts only. A wheel built on a developer machine embeds that
machine's paths: maturin's SBOM (``*.dist-info/sboms/*.json``) lists cargo-registry paths under the
home directory, and the native module may too. This check runs before ``make publish-pypi`` and
``make publish-testpypi`` and fails on any wheel member that contains the home directory path. A
CI-built wheel names the runner's home (``/home/runner/...``) and passes. Other files (the sdist) are
not scanned.

Usage: check_release_paths.py [--home DIR] FILE...   exit 0 clean, 1 refused, 2 no wheel given
"""

from __future__ import annotations

import argparse
import os
import sys
import zipfile
from pathlib import Path


def spellings(home: Path) -> list[bytes]:
    """The ways the path can be written inside a file: as is, with forward slashes, and JSON-escaped."""
    text = str(home)
    return [s.encode() for s in sorted({text, home.as_posix(), text.replace("\\", "\\\\")})]


def leaks(wheel: Path, needles: list[bytes]) -> list[str]:
    with zipfile.ZipFile(wheel) as z:
        return [
            n
            for n in z.namelist()
            if any(needle in data for data in [z.read(n)] for needle in needles)
        ]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--home", default=os.path.expanduser("~"), help="path that must not appear")
    ap.add_argument("files", nargs="*", type=Path)
    args = ap.parse_args(argv)
    home = Path(args.home)
    # an absolute path at least two levels below the root, on any platform ("/Users/x", "C:\\Users\\x")
    if not home.is_absolute() or len(home.parts) < 3:
        print(f"check_release_paths: refusing to check against home {args.home!r}", file=sys.stderr)
        return 2
    wheels = [f for f in args.files if f.suffix == ".whl"]
    if not wheels:
        print("check_release_paths: no wheel given", file=sys.stderr)
        return 2
    refused = False
    for w in wheels:
        hits = leaks(w, spellings(home))
        if hits:
            refused = True
            print(f"{w.name}: contains {home} in:", file=sys.stderr)
            for h in hits:
                print(f"  {h}", file=sys.stderr)
    if refused:
        print(
            "Refused: these wheels were built on this machine. Publish only the CI-built wheels and "
            "sdist (download them from the release workflow's artifacts into dist/).",
            file=sys.stderr,
        )
        return 1
    print(f"check_release_paths: {len(wheels)} wheel(s) clean")
    return 0


if __name__ == "__main__":
    sys.exit(main())
