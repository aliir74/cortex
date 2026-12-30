"""create-plan/helpers/render-plan.py."""

from __future__ import annotations

import json

import pytest
from support import load, run_script

SCRIPT = "create-plan/helpers/render-plan.py"


def test_full_plan_renders_every_section() -> None:
    plan = {
        "feature_name": "A & B",
        "date": "2026-01-02",
        "slug": "a-b",
        "architecture": "Two <parts>",
        "architecture_diagram": {"svg": "<svg id='arch'/>"},
        "tdd": True,
        "phases": [
            {
                "name": "Build",
                "tasks": [
                    {
                        "id": "1.1",
                        "name": "Do it",
                        "files": ["Create: a.py", "Modify: <b>"],
                        "steps": ["Run `x < y` now"],
                        "notes": {
                            "rationale": "Because",
                            "risks": ["R1", " "],
                            "links": ["[[p/q|Q]]", "[[Raw]]", "https://e.x/?a&b", "t"],
                        },
                        "compare": {
                            "before": "same\nold value",
                            "after": "same\nold values\n\nnew",
                            "file": "a.py:1",
                            "lang": "Python",
                        },
                    }
                ],
            }
        ],
        "diagrams": [{"caption": "Cap", "svg": "<svg id='d1'/>"}, {}],
    }
    result = run_script(SCRIPT, stdin=json.dumps(plan))
    assert result.code == 0
    for expected in (
        "A &amp; B",
        "Two &lt;parts&gt;",
        "<section class=\"architecture-diagram\"><svg id='arch'/></section>",
        "Create: a.py · Modify: &lt;b&gt;",
        "Run <code>x &lt; y</code> now",
        "<p>Because</p>",
        "<li>R1</li>",
        "<li>Q</li>",
        "<li>Raw</li>",
        '<a href="https://e.x/?a&amp;b" target="_blank"',
        "<li>t</li>",
        '<span class="line">same</span>',
        '<span class="line del">old value</span>',
        '<span class="line add">old values</span>',
        '<span class="line add"> </span>',
        "Python · unified diff",
        '<p class="caption">Cap</p>',
        "<svg id='d1'/>",
        " with-notes",
    ):
        assert expected in result.out
    assert "{{" not in result.out


def test_minimal_plan_uses_placeholders() -> None:
    plan = {
        "feature_name": "F",
        "date": "D",
        "slug": "S",
        "phases": [{"name": "P", "tasks": [{"id": "1", "name": "N"}]}],
    }
    result = run_script(SCRIPT, stdin=json.dumps(plan))
    assert "<em>(none specified)</em>" in result.out
    assert "<em>(fill in before execution)</em>" in result.out
    assert "no TDD" in result.out


@pytest.mark.parametrize(
    "notes", [None, {}, {"rationale": " ", "risks": [""], "links": [None]}]
)
def test_empty_notes(notes: dict[str, object] | None) -> None:
    assert load(SCRIPT).render_notes(notes) == ("", "")


def test_partial_notes() -> None:
    module = load(SCRIPT)
    assert "Risks" not in module.render_notes({"rationale": "x"})[0]
    assert "Rationale" not in module.render_notes({"risks": ["x"]})[0]


@pytest.mark.parametrize("compare", [None, {"before": "", "after": None}])
def test_empty_compare(compare: dict[str, object] | None) -> None:
    assert load(SCRIPT).render_compare(compare) == ""


def test_one_sided_compare_has_default_header() -> None:
    module = load(SCRIPT)
    added = module.render_compare({"after": "x"})
    assert '<span class="diff-file">Diff</span>' in added
    assert "line del" not in added
    assert "line add" not in module.render_compare({"before": "x"})


def test_blank_architecture_diagram() -> None:
    assert load(SCRIPT).render_architecture_diagram({"svg": " "}) == ""
