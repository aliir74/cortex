"""md-to-pdf with fake pandoc and Chrome."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

from support import FakeRun, invoke, load, run_script

if TYPE_CHECKING:
    from collections.abc import Sequence

    import pytest

SCRIPT = "md-to-pdf/md-to-pdf.py"


def test_find_chrome_order(work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module = load(SCRIPT)
    browser = work / "chrome"
    monkeypatch.setattr(module, "MAC_CHROME", str(browser))
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    assert module.find_chrome() is None
    browser.touch()
    assert module.find_chrome() == str(browser)
    monkeypatch.setattr(
        shutil, "which", lambda name: "/bin/c" if name == "chromium" else None
    )
    assert module.find_chrome() == "/bin/c"
    monkeypatch.setenv("CHROME_PATH", str(browser))
    assert module.find_chrome() == str(browser)
    monkeypatch.setenv("CHROME_PATH", str(work / "gone"))
    assert module.find_chrome() is None


def test_markdown_cleanup() -> None:
    module = load(SCRIPT)
    assert module.strip_frontmatter("---\na: 1\n---\n\nBody") == "Body"
    assert module.strip_frontmatter("Body") == "Body"
    assert module.strip_frontmatter("---\nopen") == "---\nopen"
    assert module.clean_wikilinks("[[a/b|B]] and [[x/y]]") == "B and y"
    source = "**Date:** today\nplain\n## H\n**Late:** value"
    assert module.add_metadata_breaks(source) == (
        "**Date:** today  \nplain\n## H\n**Late:** value"
    )


def test_errors(work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert run_script(SCRIPT).code == 2
    assert "Not found" in run_script(SCRIPT, "gone.md").err
    (work / "n.md").write_text("x")
    module = load(SCRIPT)
    monkeypatch.setattr(module, "MAC_CHROME", str(work / "none"))
    assert "pandoc not found" in invoke(module.main, "n.md").err
    monkeypatch.setattr(
        shutil, "which", lambda name: name if name == "pandoc" else None
    )
    result = invoke(module.main, "n.md")
    assert (result.code, "Chrome/Chromium not found" in result.err) == (1, True)


def test_convert(work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    def handler(cmd: Sequence[str]) -> tuple[int, str, str]:
        if cmd[0] == "pandoc":
            seen.append(Path(cmd[1]).read_text())
        return 0, "", ""

    fake = FakeRun(handler)
    monkeypatch.setattr(shutil, "which", lambda name: name)
    monkeypatch.setattr(subprocess, "run", fake)
    source = work / "n.md"
    source.write_text("---\nt: 1\n---\nSee [[a|B]]")
    pdf = work.resolve() / "n.pdf"
    assert run_script(SCRIPT, "n.md").out == f"{pdf}\n"
    assert seen == ["See B"]
    assert f"--resource-path={work.resolve()}" in fake.calls[0]
    assert f"--print-to-pdf={pdf}" in fake.calls[1]
    assert run_script(SCRIPT, "n.md", "o.pdf").out == f"{pdf.with_name('o.pdf')}\n"
