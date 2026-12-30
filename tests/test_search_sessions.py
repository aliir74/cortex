"""find-session/search-sessions.py over fixture transcripts."""

from __future__ import annotations

import json
import os
from typing import TYPE_CHECKING

import pytest
from support import Result, invoke, load, run_script

if TYPE_CHECKING:
    from pathlib import Path

SCRIPT = "find-session/search-sessions.py"
OLD = 1_700_000_000
NEW = OLD + 86_400 * 100


def message(role: str, content: object, **extra: object) -> str:
    return json.dumps({"type": role, "message": {"content": content}, **extra})


@pytest.fixture
def projects(home: Path) -> Path:
    root = home / ".claude/projects"
    alpha = root / "-code-alpha"
    tree = root / "-code-beta--claude-worktrees-fix"
    empty = root / "empty"
    for directory in (alpha, tree, empty):
        directory.mkdir(parents=True)
    (alpha / "s1.jsonl").write_text(
        "\n".join(
            [
                "not json",
                json.dumps({"type": "summary"}),
                message("user", "<system-reminder>docker</system-reminder>"),
                message("user", 5),
                message(
                    "user",
                    [
                        {"type": "text", "text": "Deploy docker\nnow"},
                        {"type": "text", "text": "<system>docker"},
                        {"type": "tool_result"},
                        "stray",
                    ],
                    cwd="/code/alpha",
                    timestamp="2026-01-02T03:04:05Z",
                ),
                message("assistant", "ok"),
                message("assistant", "docker compose done"),
                json.dumps({"type": "user", "message": "not a dict"}),
            ]
        )
    )
    (tree / "s2.jsonl").write_text(message("assistant", "docker only"))
    os.utime(alpha / "s1.jsonl", (OLD, OLD))
    os.utime(tree / "s2.jsonl", (NEW, NEW))
    return root


def search(*argv: str) -> Result:
    return run_script(SCRIPT, *argv)


def test_no_projects_directory() -> None:
    assert search("x").out == "No sessions found matching: x\n"


def test_help_and_project_list(projects: Path) -> None:
    assert projects.is_dir()
    assert "usage:" in search().out
    assert search("--list-projects").out == (
        "    1 sessions  /code/alpha\n    1 sessions  /code/beta//claude/worktrees/fix\n"
    )


@pytest.mark.usefixtures("projects")
def test_results_are_newest_first_with_resume_commands() -> None:
    text = search("DOCKER", "--verbose").out
    assert "Found 2 sessions (showing 2)" in text
    assert text.index("Session: s2") < text.index("Session: s1")
    assert "1 matches [worktree]" in text
    assert "Worktree: fix" in text
    assert "First message: (no user messages)" in text
    assert "Resume: claude --resume s2\n   WARNING: worktree session" in text
    assert "First message: Deploy docker now" in text
    assert "[assistant] docker compose done" in text
    assert "Resume: cd /code/alpha && claude --resume s1" in text


@pytest.mark.usefixtures("projects")
@pytest.mark.parametrize(
    ("argv", "found"),
    [
        (["docker", "compose"], ["s2", "s1"]),
        (["--all", "docker", "compose"], ["s1"]),
        (["--project", "ALPHA", "docker"], ["s1"]),
        (["--after", "2023-12-31", "docker"], ["s2"]),
        (["--before", "2023-12-31", "docker"], ["s1"]),
        (["--user-only", "docker"], ["s1"]),
        (["--limit", "1", "docker"], ["s2"]),
    ],
)
def test_filters(argv: list[str], found: list[str]) -> None:
    text = search(*argv).out
    assert [s for s in ("s2", "s1") if f"Session: {s}" in text] == found


@pytest.mark.usefixtures("projects")
def test_context_marks_the_first_match() -> None:
    text = search("compose", "--context", "1").out
    assert "       [assistant] ok\n   >>> [assistant] docker compose done\n" in text


@pytest.mark.usefixtures("projects")
def test_context_survives_a_session_that_changed_underneath(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = load(SCRIPT)
    monkeypatch.setattr(
        module, "search_session", lambda *_args: [{"role": "user", "text": "gone"}]
    )
    result = invoke(module.main, "gone", "--context", "1", "--project", "alpha")
    assert "Context around" not in result.out


def test_metadata_fallbacks(work: Path) -> None:
    module = load(SCRIPT)
    os.utime(work, (OLD, OLD))
    from_mtime = module.get_session_timestamp(work)
    assert from_mtime.startswith("2023-11-1")
    assert module.get_session_cwd(work) == ""
    assert module.extract_messages(work) == []
    path = work / "s.jsonl"
    path.write_text('bad\n{"timestamp": "never"}\n{"snapshot": {}}\n')
    os.utime(path, (OLD, OLD))
    assert module.get_session_timestamp(path) == from_mtime
    assert module.get_session_cwd(path) == ""


def test_worktree_from_cwd_and_plain_name(work: Path) -> None:
    info = load(SCRIPT).worktree_info
    assert info(work / "p", "/r/.claude/worktrees/fix/src") == (True, "fix")
    assert info(work / "worktree", "") == (True, "")
    assert info(work / "p", "") == (False, "")
