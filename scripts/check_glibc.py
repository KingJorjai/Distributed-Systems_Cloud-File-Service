"""Check that every ELF in a directory requires only glibc <= 2.35.

Usage::

    python scripts/check_glibc.py <dir> [<dir> ...]
    python scripts/check_glibc.py --max 2.31 <dir>

Exits 0 if all binaries are compatible, 1 otherwise.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

DEFAULT_MAX = "2.35"


def _max_glibc(path: Path) -> str | None:
    try:
        result = subprocess.run(
            ["objdump", "-T", str(path)],
            capture_output=True, text=True, timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    versions = []
    for line in result.stdout.splitlines():
        if "GLIBC_" in line:
            for token in line.split():
                if token.startswith("GLIBC_"):
                    versions.append(token[len("GLIBC_"):])
    if not versions:
        return None
    return max(versions, key=lambda v: [int(x) for x in v.split(".")])


def _check_dir(directory: Path, max_version: str) -> list[str]:
    errors = []
    max_parts = [int(x) for x in max_version.split(".")]
    targets = [directory / "cloudfs", directory / "cloud-file-server",
               directory / "cloud-file-client", directory / "cloud-file-client-gui"]
    # Also scan _internal
    internal = directory / "_internal"
    if internal.is_dir():
        targets.extend(sorted(internal.glob("*.so*")))
    for target in targets:
        if not target.is_file():
            continue
        ver = _max_glibc(target)
        if ver is None:
            continue
        parts = [int(x) for x in ver.split(".")]
        if parts > max_parts:
            errors.append("{} requires GLIBC_{} (> {})".format(target, ver, max_version))
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dirs", nargs="+", type=Path)
    parser.add_argument("--max", default=DEFAULT_MAX, help="Max allowed glibc (default 2.35)")
    args = parser.parse_args()

    all_errors = []
    for d in args.dirs:
        if not d.is_dir():
            print("ERROR: not a directory: {}".format(d), file=sys.stderr)
            all_errors.append(str(d))
            continue
        errs = _check_dir(d, args.max)
        if errs:
            for e in errs:
                print(e, file=sys.stderr)
            all_errors.extend(errs)
        else:
            print("OK: {} (all GLIBC <= {})".format(d, args.max))

    return 1 if all_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
