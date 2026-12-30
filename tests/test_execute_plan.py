"""execute-plan HTML helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from support import load, run_script

if TYPE_CHECKING:
    from pathlib import Path

HELPERS = "execute-plan/helpers/"


def step(text: str, status: str = "pending") -> str:
    checked = " checked" if status == "done" else ""
    return (
        f'<li class="step" data-status="{status}">\n'
        f'<input type="checkbox"{checked} />\n'
        f'<span class="step-text">{text}</span>\n</li>'
    )


def task(number: str, *steps: str, extra: str = "", status: str = "pending") -> str:
    return (
        f'<article class="task" data-task-id="{number}" data-task-status="{status}">'
        f"{extra}{''.join(steps)}</article>"
    )


def plan(*tasks: str, status: str = "planning") -> str:
    return f'<header class="hero" data-status="{status}"></header>{"".join(tasks)}'


@pytest.mark.parametrize(
    ("script", "argv"),
    [
        ("archive-plan-html.py", ["missing.html"]),
        ("mark-done-html.py", ["missing.html", "x"]),
        ("next-task-html.py", ["missing.html"]),
    ],
)
def test_bad_input_exits_2(script: str, argv: list[str]) -> None:
    usage = run_script(HELPERS + script)
    assert (usage.code, "usage:" in usage.err) == (2, True)
    missing = run_script(HELPERS + script, *argv)
    assert (missing.code, "plan not found" in missing.err) == (2, True)


def test_archive_marks_done_and_moves(work: Path) -> None:
    source = work / "p.html"
    source.write_text(plan(status="in_progress"))
    result = run_script(HELPERS + "archive-plan-html.py", str(source))
    target = work / "done" / "p.html"
    assert result.out.strip() == str(target.resolve())
    assert target.read_text() == plan(status="done")
    assert not source.exists()


def test_mark_done_updates_step_task_and_hero(work: Path) -> None:
    path = work / "p.html"
    path.write_text(
        plan(task("1", step("Run <code>a &amp; b</code>")), task("2", step("Other")))
    )
    script = HELPERS + "mark-done-html.py"
    first = run_script(script, str(path), "`a & B`")
    assert (first.code, first.out) == (0, "marked: Run a & b\n")
    assert path.read_text() == plan(
        task("1", step("Run <code>a &amp; b</code>", "done"), status="done"),
        task("2", step("Other")),
        status="in_progress",
    )
    assert run_script(script, str(path), "other").code == 0
    assert '<header class="hero" data-status="done">' in path.read_text()


def test_mark_done_rejects_zero_or_many_matches(work: Path) -> None:
    path = work / "p.html"
    text = plan(task("1", step("Same one"), step("Same two")))
    path.write_text(text)
    script = HELPERS + "mark-done-html.py"
    none = run_script(script, str(path), "nope")
    assert (none.code, "no pending step matches" in none.err) == (1, True)
    many = run_script(script, str(path), "same")
    assert many.code == 1
    assert "2 pending steps match" in many.err
    assert "  - Same two" in many.err
    assert path.read_text() == text


def test_hero_is_untouched_without_finished_steps() -> None:
    text = plan(task("1", step("a")))
    assert load(HELPERS + "mark-done-html.py").recompute_hero_status(text) == text


def test_next_task_prints_first_pending(work: Path) -> None:
    path = work / "p.html"
    extra = (
        '<span class="task-name">Build &lt;it&gt;</span>'
        '<div class="files"><b>Files</b> Create: a.py ·  · Modify: b.py</div>'
    )
    path.write_text(
        plan(task("1", step("x", "done")), task("2", step("Do <b>y</b>"), extra=extra))
    )
    result = run_script(HELPERS + "next-task-html.py", str(path))
    assert result.code == 0
    assert result.out == (
        "TASK: Task 2: Build <it>\nFILES:\n  - Create: a.py\n  - Modify: b.py\n"
        "STEP: - [ ] Do y\n"
    )


def test_next_task_without_metadata_or_steps(work: Path) -> None:
    path = work / "p.html"
    path.write_text(plan(task("1", step("x"))))
    result = run_script(HELPERS + "next-task-html.py", str(path))
    assert "TASK: Task 1: \nFILES:\n  - (none specified)\n" in result.out
    path.write_text(plan(task("1", step("x", "done"))))
    assert run_script(HELPERS + "next-task-html.py", str(path)).code == 1
