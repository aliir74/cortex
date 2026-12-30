"""helpers/: skill audit and instruction corpus measurement."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from support import load, run_script

if TYPE_CHECKING:
    from pathlib import Path

AUDIT = "helpers/audit-skill-corpus.py"
MEASURE = "helpers/measure-instruction-corpus.py"


def write_skill(root: Path, name: str, text: str) -> Path:
    path = root / name / "SKILL.md"
    path.parent.mkdir(parents=True)
    path.write_text(text)
    return path


def test_audit_flags_integrity_and_shape(work: Path) -> None:
    root = work / "s"
    write_skill(root, "good", "---\nname: good\ndescription: Use when x\n---\nBody")
    write_skill(root, "bare", "Body only")
    write_skill(root, "open", "---\nname: open")
    write_skill(root, "empty", "---\ntitle: t\ntriggers: a\ndescription: >\n---\n")
    write_skill(root, "none", "---\nname: none\n---\n")
    long_text = "Fetches, builds and sends " + "z" * 400
    write_skill(root, "wordy", f"---\nname: w\ndescription: {long_text}\n---\n")
    (root / "not-a-skill").mkdir()
    result = run_script(AUDIT, "--dir", "s", "--json", "o.json")
    assert result.code == 0
    saved = json.loads((work / "o.json").read_text())["corpus"]
    assert saved["count"] == 6
    assert saved["integrity"] == [
        ["bare", "NO FRONTMATTER: cannot auto-trigger"],
        ["empty", "missing `name:`"],
        ["empty", "uses `title:`; the spec field is `name:`"],
        ["empty", "trigger phrases in a `triggers:` field the loader ignores"],
        ["empty", "missing or empty `description:`"],
        ["none", "missing or empty `description:`"],
        ["open", "NO FRONTMATTER: cannot auto-trigger"],
    ]
    [[name, reasons, _]] = saved["shape"]
    assert name == "wordy"
    assert reasons == [
        "no trigger phrase",
        "3 action verbs before any trigger",
        "426 chars, over the 400 soft cap",
    ]
    assert "INTEGRITY  (7 problems)" in result.out


def test_audit_block_scalar_descriptions() -> None:
    read = load(AUDIT).read_description
    assert read("description: >\n  one\n\n  two\nname: x\n") == "one two"
    assert read('description: "quoted"\n') == "quoted"


def test_audit_compares_two_corpora(work: Path) -> None:
    head = "---\nname: a\ndescription: Use when x\n---\n"
    write_skill(work / "mine", "a", head)
    write_skill(work / "theirs", "a", head + "The Iron Law\n")
    result = run_script(AUDIT, "--dir", "mine", "--compare", "theirs")
    assert "all skills load with a name and a description" in result.out
    assert "every description names its triggers" in result.out
    assert "iron law                 yours   0%  theirs 100%   (+100 points)" in (
        result.out
    )
    assert result.out.endswith("  a\n")
    (work / "none").mkdir()
    empty = run_script(AUDIT, "--dir", "none", "--compare", "none").out
    assert "none above the 25-point threshold" in empty
    assert "no name overlap" in empty


def test_audit_rejects_a_missing_directory() -> None:
    result = run_script(AUDIT, "--dir", "gone")
    assert (result.code, "not a directory" in result.err) == (1, True)


def test_measure_counts_loads_and_violations(home: Path, work: Path) -> None:
    claude = home / ".claude"
    (claude / "rules").mkdir(parents=True)
    (claude / "CLAUDE.md").write_text(f"@extra.md\n@gone.md\n@{home}/abs.md\n")
    (claude / "extra.md").write_text("line\n" * 200)
    (home / "abs.md").write_text("")
    (claude / "rules/scoped.md").write_text("---\npaths: src\n---\n")
    (claude / "rules/loose.md").write_text("---\nname: x\n---\n")
    (claude / "rules/binary.md").write_bytes(b"\xff")
    (claude / "rules/notes.txt").write_text("skip")
    (work / "CLAUDE.md").write_text("root")
    for name, body in (("sub", b"sub"), ("bad", b"\xff"), ("node_modules", b"skip")):
        (work / name).mkdir()
        (work / name / "CLAUDE.md").write_bytes(body)
    skills = work / "skills"
    write_skill(
        skills, "big", f"---\ndescription: {'d' * 1600}\n---\n" + "\n" * 500
    ).with_name("ref.md").touch()
    write_skill(skills, "plain", "---\nopen")
    write_skill(skills, "bare", "")
    write_skill(skills, "binary", "").write_bytes(b"\xff")
    argv = ("--skills-dir", "skills", "--skills-dir", "skills", "--skills-dir", "gone")

    report = json.loads(run_script(MEASURE, "--json", *argv).out)
    data = report["data"]
    assert [s["lines"] for s in data["global"]] == [4, 201, 0]
    assert [s["paths_scoped"] for s in data["user_rules"]] == [False, True]
    assert [s["is_root"] for s in data["project_claude_md"]] == [True, False]
    assert [s["name"] for s in data["skills"]] == ["bare", "big", "plain"]
    assert report["totals"]["skills_with_reference_files"] == 1
    assert [v[0] for v in report["violations"]] == [
        "claude_md_over_200",
        "skill_over_500",
        "listing_entry_over_1536",
        "rule_not_path_scoped",
    ]

    text = run_script(MEASURE, *argv).out
    assert "~/.claude/extra.md" in text
    assert "(project root)" in text
    assert "ON-DEMAND INSTRUCTION FILES" in text
    assert "rule_not_path_scoped" in text


@pytest.mark.parametrize("binary", [True, False])
def test_measure_empty_setup(home: Path, binary: bool) -> None:
    if binary:
        (home / ".claude").mkdir()
        (home / ".claude/CLAUDE.md").write_bytes(b"\xff")
    text = run_script(MEASURE, "--project-root", str(home)).out
    assert "ON-DEMAND" not in text
    assert "VIOLATIONS\n" + "=" * 74 + "\n  none\n" in text


def test_measure_leaves_non_paths_alone() -> None:
    assert load(MEASURE).short("name") == "name"
