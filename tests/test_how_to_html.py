"""how-to-html density lint and installers."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from support import invoke, load, run_script

if TYPE_CHECKING:
    from pathlib import Path

DENSITY = "how-to-html/check_density.py"
NAV = "how-to-html/install_report_nav.py"
COLLAPSE = "how-to-html/install_collapse_layer.py"
PAGE = "<html><head><style>a{}</style></head><body><p>Hi</p></body></html>"


def test_density_within_budget_ignores_frontmatter_and_directives(work: Path) -> None:
    path = work / "a.content.md"
    path.write_text(
        "---\ntitle: many words that must not count here\n---\n"
        "# Findings\none two [note]\n\n- three four\n> chart: skipped words\n"
        "| skipped | table |\n```\n# not a heading\n```\n"
    )
    result = run_script(DENSITY, str(path))
    assert result.code == 0
    assert "    10  Findings" in result.out
    assert "TOTAL (budget 460 = 400 + 60 x 1 findings)" in result.out
    assert "not count" not in result.out
    assert "within budget" in result.out


def test_density_reports_every_kind_of_breach(work: Path) -> None:
    path = work / "a.content.md"
    path.write_text(
        "---\nunclosed frontmatter\n"
        "# Overview\nshort\n"
        f"## Two-minute version\n{'w ' * 200}\n"
        f"## Rest\n{('w ' * 50 + chr(10) + chr(10)) * 5}\n"
    )
    result = run_script(DENSITY, str(path))
    assert result.code == 1
    for expected in (
        "banned heading: 'Overview'",
        "section over budget: 'Two-minute version' 200w > 180w",
        "two-minute version 200w > 120w",
        "block 200w > 55w under 'Two-minute version'",
        "file over budget:",
    ):
        assert expected in result.out
    assert "under 'Rest'" not in result.out


def test_density_usage_and_empty_file(work: Path) -> None:
    assert run_script(DENSITY).code == 2
    (work / "empty.md").write_text("")
    assert run_script(DENSITY, "empty.md").code == 0


@pytest.mark.parametrize("script", [NAV, COLLAPSE])
def test_self_tests_pass(script: str) -> None:
    result = run_script(script, "--self-test")
    assert (result.code, "FAIL" in result.out) == (0, False)


def test_nav_self_test_can_fail(monkeypatch: pytest.MonkeyPatch) -> None:
    nav = load(NAV)
    monkeypatch.setattr(nav, "audit_spine", lambda _src: [])
    result = invoke(nav.main, "--self-test")
    assert result.code == 1
    assert "FAIL  spine audit flags a bare page" in result.out


def test_collapse_self_test_can_fail(monkeypatch: pytest.MonkeyPatch) -> None:
    layer = load(COLLAPSE)
    monkeypatch.setattr(layer, "settings_from", lambda _src: {})
    result = invoke(layer.main, "--self-test")
    assert result.code == 1
    assert "FAIL  upgrade preserved COLLAPSIBLE" in result.out


@pytest.mark.parametrize("script", [NAV, COLLAPSE])
def test_installers_need_a_target(script: str) -> None:
    assert run_script(script).code == 2


@pytest.mark.parametrize("script", [NAV, COLLAPSE])
def test_installers_refuse_bad_input_without_writing(script: str, work: Path) -> None:
    path = work / "r.html"
    path.write_text("<p>fragment</p>")
    result = run_script(script, "r.html")
    assert (result.code, "no </body>" in result.err) == (1, True)
    path.write_text(PAGE)
    result = run_script(script, "r.html", "--alias", "paper")
    assert (result.code, "bad --alias 'paper'" in result.err) == (1, True)
    assert path.read_text() == PAGE


@pytest.mark.parametrize("script", [NAV, COLLAPSE])
@pytest.mark.parametrize("head", ["<head></head>", ""])
def test_installers_add_a_style_block_when_absent(
    script: str, head: str, work: Path
) -> None:
    path = work / "r.html"
    path.write_text(f"<html>{head}<body></body></html>")
    result = run_script(script, "r.html", "--alias=--paper=--card")
    assert result.code == 0
    text = path.read_text()
    assert "--paper: var(--card);" in text
    assert text.index("<style>") < text.index("<body>")


def test_nav_check_audits_without_writing(work: Path) -> None:
    path = work / "r.html"
    path.write_text(PAGE)
    result = run_script(NAV, "r.html", "--check")
    assert "report nav ABSENT" in result.out
    assert "no signal found for: middle marker, orientation" in result.out
    assert path.read_text() == PAGE
    path.write_text(
        '<!-- report-middle: x --><p class="orient"><p class="tldr">'
        '<p class="actions" id="rnav">'
    )
    result = run_script(NAV, "r.html", "--check")
    assert "report nav PRESENT" in result.out
    assert "all parts present" in result.out


def test_nav_dark_alias_and_empty_aliases() -> None:
    nav = load(NAV)
    assert nav.alias_css({}) == ""
    css = nav.alias_css({"rule-2": "#ccc"})
    assert "  --rule-2: #ccc;" in css
    assert "prefers-color-scheme: dark" in css


def test_collapse_lifecycle(work: Path) -> None:
    path = work / "r.html"
    path.write_text(PAGE)
    assert "no collapse layer" in run_script(COLLAPSE, "r.html", "--check").out
    assert run_script(COLLAPSE, "r.html", "--upgrade").code == 1
    assert run_script(COLLAPSE, "r.html", "--uninstall").code == 1
    assert (
        run_script(
            *(COLLAPSE, "r.html", "--default", "expanded", "--no-keep-first-open")
        ).code
        == 0
    )
    assert "collapse layer v1" in run_script(COLLAPSE, "r.html", "--check").out
    assert run_script(COLLAPSE, "r.html").code == 1
    upgraded = run_script(COLLAPSE, "r.html", "--upgrade", "--keep-first-open")
    assert "upgraded to v1" in upgraded.out
    text = path.read_text()
    assert 'var COLLAPSE_DEFAULT = "expanded";' in text
    assert "var KEEP_FIRST_OPEN = true;" in text
    assert run_script(COLLAPSE, "r.html", "--uninstall").code == 0
    assert "collapse-layer:installed" not in path.read_text()


def test_collapse_missing_file() -> None:
    result = run_script(COLLAPSE, "gone.html", "--check")
    assert (result.code, "no such file" in result.err) == (1, True)


def test_collapse_refuses_to_guess_on_damaged_layers(work: Path) -> None:
    path = work / "r.html"
    damaged = f"<!-- collapse-layer:installed -->{PAGE}"
    path.write_text(damaged)
    upgrade = run_script(COLLAPSE, "r.html", "--upgrade")
    assert (upgrade.code, "cannot upgrade safely" in upgrade.err) == (1, True)
    remove = run_script(COLLAPSE, "r.html", "--uninstall")
    assert (remove.code, "cannot remove safely" in remove.err) == (1, True)
    assert path.read_text() == damaged

    path.write_text(PAGE)
    run_script(COLLAPSE, "r.html")
    doubled = path.read_text() + "<!-- collapse-layer:installed:v1 stray -->"
    path.write_text(doubled)
    leftover = run_script(COLLAPSE, "r.html", "--upgrade")
    assert (leftover.code, "left collapse-layer traces" in leftover.err) == (1, True)
    assert path.read_text() == doubled


def test_collapse_empty_aliases_and_settings() -> None:
    layer = load(COLLAPSE)
    assert layer.alias_css({}) == ""
    assert layer.settings_from("") == {}
    assert layer.installed_version("collapse-layer:installed") == 1


@pytest.mark.parametrize("script", [NAV, COLLAPSE])
def test_broken_template_fails_loudly(script: str) -> None:
    with pytest.raises(ValueError, match="no match for"):
        load(script).template_block("<style>(.*)</style>", "<p>")
