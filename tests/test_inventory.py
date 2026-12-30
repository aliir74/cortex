"""Every owned script is importable without side effects."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from script_inventory import inventory, language, verify_coverage
from support import ROOT, load


def python_scripts() -> list[str]:
    return [
        str(ROOT / path)
        for kind, path in inventory()
        if kind == "python" and path.parts[0] == "plugins"
    ]


@pytest.mark.parametrize(
    ("header", "kind"),
    [
        ("#!/bin/bash -e", "shell"),
        ("#!/usr/bin/env -S uv run --script", "python"),
        ("#!/usr/bin/python3", "python"),
        ("#!/usr/bin/env -S python3 -I", "python"),
    ],
)
def test_extensionless_scripts(tmp_path: Path, header: str, kind: str) -> None:
    script = tmp_path / "tool"
    script.write_text(header + "\n")
    assert language(script) == kind
    if kind == "python":
        with pytest.raises(SystemExit, match="Missing Python coverage"):
            verify_coverage([script], set())
        verify_coverage([script], {str(script)})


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
