"""Build the plugin as users receive it, then validate and run that copy."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tarfile
from typing import TYPE_CHECKING

import pytest
import yaml
from support import ROOT

if TYPE_CHECKING:
    from pathlib import Path

# Load every shipped Python script the way python3 on the user's machine would.
SMOKE = """
import importlib.util, sys
from importlib.machinery import SourceFileLoader
assert sys.version_info[:2] == (3, 9), sys.version
sys.dont_write_bytecode = True
for number, path in enumerate(sys.argv[1:]):
    name = f"m{number}"
    spec = importlib.util.spec_from_loader(name, SourceFileLoader(name, path))
    module = sys.modules[name] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
print(len(sys.argv) - 1)
"""
SELF_TESTS = [
    "helpers/set-skill-description.py",
    "helpers/skill-contracts.py",
    "how-to-html/install_collapse_layer.py",
    "how-to-html/install_report_nav.py",
    "how-to-html/verify_diagrams.py",
]


@pytest.fixture(scope="session")
def package(tmp_path_factory: pytest.TempPathFactory, tool_dir: Path) -> Path:
    """Archive the files git would ship, and unpack them somewhere else."""
    directory = tmp_path_factory.mktemp("package")
    listing = subprocess.run(
        [
            tool_dir / "git",
            "ls-files",
            "-co",
            "--exclude-standard",
            ".claude-plugin",
            "plugins",
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    archive = directory / "cortex.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        for name in listing:
            if (ROOT / name).exists():
                tar.add(ROOT / name, arcname=name)
    unpacked = directory / "unpacked"
    with tarfile.open(archive) as tar:
        tar.extractall(unpacked, filter="data")
    return unpacked


def scripts(package: Path, *interpreters: bytes) -> list[Path]:
    files = [p for p in package.rglob("*") if p.is_file() and p.suffix != ".md"]
    heads = {p: p.read_bytes().split(b"\n", 1)[0] for p in files}
    return sorted(
        p
        for p, head in heads.items()
        if head.startswith(b"#!") and head.endswith(interpreters)
    )


def test_manifests_agree(package: Path) -> None:
    market = json.loads((package / ".claude-plugin/marketplace.json").read_text())
    [entry] = market["plugins"]
    root = package / entry["source"]
    plugin = json.loads((root / ".claude-plugin/plugin.json").read_text())
    assert plugin["name"] == entry["name"] == market["name"]
    assert plugin["version"] == entry["version"] == market["version"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", plugin["version"])


def test_hooks_and_script_references_exist(package: Path) -> None:
    root = package / "plugins/cortex"
    text = (root / "hooks/hooks.json").read_text()
    json.loads(text)
    targets = re.findall(r"\$\{CLAUDE_PLUGIN_ROOT\}/([\w./-]+)", text)
    assert targets
    for path in root.rglob("*.md"):
        targets += re.findall(
            r"\$\{CLAUDE_PLUGIN_ROOT\}/([\w./-]+\.(?:py|sh|html|css|json))",
            path.read_text(),
        )
    assert [t for t in targets if not (root / t).is_file()] == []


def test_skills_have_loadable_frontmatter(package: Path) -> None:
    skills = sorted((package / "plugins/cortex/skills").iterdir())
    assert skills
    for skill in skills:
        text = (skill / "SKILL.md").read_text()
        assert text.startswith("---\n"), skill.name
        fields = yaml.safe_load(text.split("\n---", 1)[0])
        assert fields["description"], skill.name
        assert fields.get("name", skill.name) == skill.name


def test_scripts_are_executable(package: Path) -> None:
    found = scripts(package, b"bash", b"python3")
    assert found
    assert [p.name for p in found if not os.access(p, os.X_OK)] == []


def test_python_scripts_run_on_the_oldest_supported_python(package: Path) -> None:
    python = shutil.which(os.environ["PYTHON39"])
    assert python
    found = scripts(package, b"python3")
    loaded = subprocess.run(
        [python, "-I", "-c", SMOKE, *map(str, found)],
        check=True,
        capture_output=True,
        text=True,
    )
    assert loaded.stdout == f"{len(found)}\n"
    for script in SELF_TESTS:
        path = package / "plugins/cortex/skills" / script
        subprocess.run([python, "-IB", path, "--self-test"], check=True)
