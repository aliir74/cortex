"""how-to-html/verify_diagrams.py geometry checks."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from support import invoke, load, run_script

if TYPE_CHECKING:
    from pathlib import Path

SCRIPT = "how-to-html/verify_diagrams.py"
ARROW = 'marker-end="url(#a)"'


def svg(body: str, box: str = "0 0 100 100", attrs: str = 'class="chart"') -> str:
    return f'<svg {attrs} viewBox="{box}">{body}</svg>'


def kinds(body: str, box: str = "0 0 100 100") -> list[str]:
    return [v.kind for v in load(SCRIPT).check_html(svg(body, box))]


@pytest.mark.parametrize(
    "shape",
    [
        '<text x="90" y="50">too long</text>',
        '<text x="5" y="50" style="text-anchor:end">long</text>',
        '<text x="50" y="5" text-anchor="middle">a</text>',
        '<text x="10" y="99" style="font-size:20">a</text>',
        '<text x="10" y="8" font-size="20">a</text>',
        '<text x="10" y="8.5" class="chart-title">a</text>',
        '<rect x="90" y="0" width="20" height="5"/>',
        '<line x1="0" y1="0" x2="0" y2="110" stroke-width="2"/>',
        '<circle cx="50" cy="50" r="60"/>',
        '<ellipse cx="50" cy="50" rx="60" ry="1"/>',
        '<polyline points="0,0 50,120"/>',
        '<polygon points="0,0 -9,1"/>',
        (
            '<g transform="translate(60)"><g transform="translate(0,5)">'
            '<rect width="60" height="5"/></g></g>'
        ),
        '<rect y="96" width="5" height="1" style="stroke-width: 12"/>',
    ],
)
def test_shapes_outside_the_viewbox(shape: str) -> None:
    assert kinds(shape) == ["viewbox"]


@pytest.mark.parametrize(
    "body",
    [
        '<rect x="0" y="0" width="100" height="100"/>',
        '<defs><rect x="900" width="1" height="1"/></defs>',
        '<g transform="rotate(90)"><rect x="900" width="1" height="1"/></g>',
        "<polyline/>",
        '<rect x="auto" width="5" height="5"/>',
        '<path d="M0,0 L900,900"/>',
        '<rect width="90" height="90"/><text x="10" y="50"></text>',
    ],
)
def test_shapes_that_are_fine_or_not_checked(body: str) -> None:
    assert kinds(body) == []


@pytest.mark.parametrize(
    "text",
    [
        "<svg viewBox='0 0 1 1'><g></svg>",
        "<svg><rect x='9'/></svg>",
        svg("<rect/>", box="0 0 9"),
        svg('<rect x="900"/>', attrs=""),
        "no diagrams",
    ],
)
def test_unusable_svgs_are_skipped(text: str) -> None:
    assert load(SCRIPT).check_html(text) == []


def test_namespaced_svg_with_text_is_checked() -> None:
    text = svg('<text x="99">wide</text>', attrs='xmlns="http://www.w3.org/2000/svg"')
    assert [v.kind for v in load(SCRIPT).check_html(text)] == ["viewbox"]


def test_label_straddling_a_panel() -> None:
    panel = '<rect x="0" y="0" width="100" height="60"/>'
    assert kinds(f'{panel}<text x="10" y="64">abc</text>') == ["panel"]
    assert kinds(f'{panel}<text x="10" y="40">abc</text>') == []
    assert kinds(f'{panel}<text x="10" y="90">abc</text>') == []
    bar = '<rect x="0" y="35" width="20" height="9"/>'
    assert kinds(f'{bar}<text x="10" y="40">abc</text>') == []


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (f'<line x1="0" y1="0" x2="50" y2="50" {ARROW}/>', ["diagonal"]),
        (f'<path d="M0,0 L50,50" {ARROW}/>', ["diagonal"]),
        (f'<path d="M10,10 H40 Q50,10 50,20 V80 Z" {ARROW}/>', []),
        (f'<path d="M0,0 l50,50" {ARROW}/>', []),
        (f'<path d="M0,0" {ARROW}/>', []),
        (f'<path {ARROW}/><rect width="9" height="9" {ARROW}/>', []),
        (
            (
                f'<line x1="0" y1="50" x2="90" y2="50" {ARROW}/>'
                '<text x="10" y="52">on</text><text x="10" y="80">off</text>'
            ),
            ["label-on-connector"],
        ),
        (
            (
                f'<line x1="10" y1="10" x2="60" y2="10" {ARROW}/>'
                f'<line x1="10" y1="12" x2="10" y2="60" marker-start="url(#a)"/>'
            ),
            ["attach"],
        ),
        (
            (
                f'<line x1="0" y1="50" x2="90" y2="50" {ARROW}/>'
                f'<line x1="40" y1="55" x2="95" y2="55" {ARROW}/>'
            ),
            ["corridor"],
        ),
        (
            (
                f'<line x1="50" y1="0" x2="50" y2="80" {ARROW}/>'
                f'<line x1="55" y1="20" x2="55" y2="90" {ARROW}/>'
            ),
            ["corridor"],
        ),
        (
            (
                f'<path d="M5,95 H30 Q35,95 35,90 V75" {ARROW}/>'
                f'<line x1="50" y1="0" x2="50" y2="40" {ARROW}/>'
                f'<line x1="10" y1="60" x2="90" y2="60" {ARROW}/>'
                f'<line x1="10" y1="80" x2="90" y2="80" {ARROW}/>'
                f'<line x1="5" y1="5" x2="6" y2="6" {ARROW}/>'
            ),
            [],
        ),
    ],
)
def test_connector_craft(body: str, expected: list[str]) -> None:
    assert kinds(body) == expected


def test_connectors_behind_nodes() -> None:
    node = '<rect x="{}" y="35" width="20" height="30"/>'
    row = "".join(node.format(x) for x in (0, 40, 80))
    line = f'<line x1="20" y1="50" x2="80" y2="50" {ARROW}/>'
    assert kinds(row + line) == ["behind-node"]
    dashed = line.replace("<line", '<line stroke-dasharray="4"')
    assert kinds(row + dashed) == []
    styled = line.replace("<line", '<line style="stroke-dasharray: 4"')
    assert kinds(row + styled) == []
    around = f'<path d="M20,50 V10 H75 Q80,10 80,20 V50" {ARROW}/>'
    assert kinds(row + around) == []


def test_command_line(work: Path) -> None:
    assert "geometry linter" in run_script(SCRIPT).out
    good = work / "good.html"
    good.write_text(svg('<rect width="5" height="5"/>'))
    result = run_script(SCRIPT, "good.html", "gone.html")
    assert (result.code, "skip gone.html" in result.err) == (0, True)
    assert result.out == "No diagram overflow violations.\n"
    bad = work / "bad.html"
    bad.write_text(
        svg('<rect x="99" width="9" height="9"/>', attrs='class="chart" aria-label="Q"')
        + svg('<rect width="99" height="60"/><text x="10" y="64">abc</text>')
        + svg(f'<line x1="0" y1="0" x2="50" y2="50" {ARROW}/>')
    )
    result = run_script(SCRIPT, "bad.html")
    assert result.code == 1
    assert "3 diagram geometry violation(s) in bad.html" in result.out
    assert '[class 1] svg #0 (aria: "Q"): rect escapes viewBox' in result.out
    assert "[class 2] svg #1: text" in result.out
    assert "[class 3] svg #2: connector line -> diagonal segment" in result.out


def test_self_test_passes() -> None:
    result = run_script(SCRIPT, "--self-test")
    assert (result.code, "REGRESSION" in result.out) == (0, False)
    assert "all pass geometry check" in result.out


def test_self_test_catches_regressions(
    work: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = load(SCRIPT)
    monkeypatch.setattr(module, "__file__", str(work / "verify.py"))

    def self_test() -> str:
        result = invoke(lambda: module.main(["--self-test"]))
        assert result.code == 1
        return result.out

    assert "would pass vacuously" in self_test()
    (work / "SKILL.md").write_text(svg('<rect x="900" width="1" height="1"/>'))
    assert "escapes viewBox" in self_test()
    good, bad = module._GOOD_PANEL, module._BAD_PANEL
    monkeypatch.setattr(module, "_GOOD_PANEL", bad)
    assert "cleared-caption fixture was wrongly flagged" in self_test()
    monkeypatch.setattr(module, "_BAD_PANEL", good)
    monkeypatch.setattr(module, "_BAD_ATTACH", good)
    monkeypatch.setattr(module, "_GOOD_ELBOW", module._BAD_DIAGONAL)
    text = self_test()
    assert "panel-straddle fixture was NOT flagged" in text
    assert "shared attach point fixture was NOT flagged" in text
    assert "the _GOOD_ELBOW fixture was wrongly flagged" in text
