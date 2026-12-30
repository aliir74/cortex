"""Every owned script is importable without side effects."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from support import SKILLS, load


def python_scripts() -> list[str]:
    files = [p for p in SKILLS.rglob("*") if p.is_file() and p.suffix != ".md"]
    return sorted(
        str(p.relative_to(SKILLS))
        for p in files
        if p.suffix == ".py" or p.read_bytes().startswith(b"#!/usr/bin/env python3")
    )


@pytest.mark.parametrize("script", python_scripts())
def test_import_has_no_side_effects(
    script: str, home: Path, work: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    load(script)
    assert capsys.readouterr() == ("", "")
    assert list(home.iterdir()) == list(work.iterdir()) == []


def test_sandbox_hides_real_programs() -> None:
    with pytest.raises(FileNotFoundError):
        subprocess.run(["curl", "--version"], check=False)
    assert "pytest" in str(Path.home())
