"""One script inventory for checks, package validation and coverage."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

from coverage import CoverageData

ROOT = Path(__file__).resolve().parents[1]


def language(path: Path) -> str | None:
    if path.suffix == ".py":
        return "python"
    if path.suffix in {".sh", ".bash"}:
        return "shell"
    with path.open("rb") as stream:
        head = stream.readline(512)
    if head.startswith(b"#!"):
        if re.search(rb"(?:/|\s)(?:python[0-9.]*|uv\s+run)(?:\s|$)", head):
            return "python"
        if re.search(rb"(?:/|\s)(?:ba|da|k|z)?sh(?:\s|$)", head):
            return "shell"
    return None


def inventory() -> list[tuple[str, Path]]:
    listing = subprocess.check_output(
        ["git", "ls-files", "-z", "-co", "--exclude-standard"], cwd=ROOT
    )
    paths = [Path(os.fsdecode(name)) for name in listing.split(b"\0") if name]
    return [
        (kind, path)
        for path in sorted(paths)
        if (ROOT / path).is_file() and (kind := language(ROOT / path))
    ]


def verify_coverage(scripts: list[Path], measured: set[str]) -> None:
    covered = {Path(name).resolve() for name in measured}
    missing = [str(p) for p in scripts if p.resolve() not in covered]
    if missing or not scripts:
        raise SystemExit(f"Missing Python coverage: {missing}")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        data = CoverageData(basename=os.environ["COVERAGE_FILE"])
        data.read()
        verify_coverage(
            [Path(p) for p in sys.argv[1:] if p.startswith("plugins/")],
            data.measured_files(),
        )
    else:
        for kind, path in inventory():
            sys.stdout.buffer.write(os.fsencode(f"{kind}:{path}") + b"\0")
