"""exa-cli/cli.py against a fake SDK."""

from __future__ import annotations

import importlib
import json
import sys
import typing
from types import ModuleType, SimpleNamespace
from typing import TYPE_CHECKING, ClassVar

import pytest
from support import Result, load, run_script

if TYPE_CHECKING:
    from pathlib import Path

CLI = "exa-cli/cli.py"


class FakeExa:
    """Record calls and return canned results."""

    calls: ClassVar[list[tuple[str, tuple[object, ...], dict[str, object]]]] = []
    legacy = False
    output: object = None
    results: ClassVar[list[object]] = []
    citations: list[object] | None = None

    def __init__(self, api_key: str) -> None:
        self.api_key = api_key

    def _reply(self, name: str, *args: object, **kwargs: object) -> SimpleNamespace:
        type(self).calls.append((name, args, kwargs))
        return SimpleNamespace(
            results=self.results,
            output=self.output,
            answer="42",
            citations=self.citations,
        )

    def search(self, query: str, **kwargs: object) -> SimpleNamespace:
        if self.legacy:
            raise TypeError("unexpected keyword argument 'contents'")
        return self._reply("search", query, **kwargs)

    def search_and_contents(self, query: str, **kwargs: object) -> SimpleNamespace:
        return self._reply("search_and_contents", query, **kwargs)

    def answer(self, question: str, **kwargs: object) -> SimpleNamespace:
        return self._reply("answer", question, **kwargs)

    def get_contents(self, urls: list[str], **kwargs: object) -> SimpleNamespace:
        return self._reply("get_contents", urls, **kwargs)


@pytest.fixture(autouse=True)
def fake_sdk(monkeypatch: pytest.MonkeyPatch) -> type[FakeExa]:
    client = type("Client", (FakeExa,), {"calls": []})
    sdk = ModuleType("exa_py")
    sdk.__dict__["Exa"] = client
    monkeypatch.setitem(sys.modules, "exa_py", sdk)
    monkeypatch.setenv("EXA_API_KEY", "test-key")
    return client


def exa(*argv: str) -> Result:
    return run_script(CLI, *argv)


def test_missing_key_exits_2(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EXA_API_KEY")
    result = exa("search", "q")
    assert result.code == 2
    assert "EXA_API_KEY not set" in result.err


def test_missing_sdk_exits_2(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "exa_py", None)
    result = exa("search", "q")
    assert result.code == 2
    assert "exa_py not importable" in result.err


def test_search_defaults_and_compact_json(fake_sdk: type[FakeExa]) -> None:
    fake_sdk.results = [
        {"title": "T", "url": "u", "publishedDate": "2026", "summary": "", "score": 0},
        SimpleNamespace(title=None, url="v", highlights=["h"]),
    ]
    result = exa("search", "q")
    assert result.code == 0
    assert json.loads(result.out) == {
        "results": [
            {"title": "T", "url": "u", "published_date": "2026", "score": 0},
            {"url": "v", "highlights": ["h"]},
        ]
    }
    assert fake_sdk.calls == [
        (
            "search",
            ("q",),
            {"type": "auto", "num_results": 10, "contents": {"highlights": True}},
        )
    ]


def test_search_options_reach_the_sdk(fake_sdk: type[FakeExa], work: Path) -> None:
    (work / "schema.json").write_text('{"type": "object"}')
    fake_sdk.output = {"content": {"a": 1}, "grounding": []}
    result = exa(
        *("search", "q", "--deep", "--num", "3", "--content", "text"),
        *("--text-max", "50", "--max-age-hours", "0", "--system-prompt", "be brief"),
        *("--include-domains", "a.com", "b.com", "--exclude-domains", "c.com"),
        *("--schema", "schema.json"),
    )
    assert json.loads(result.out)["output"] == {"content": {"a": 1}, "grounding": []}
    assert fake_sdk.calls[0][2] == {
        "type": "deep",
        "num_results": 3,
        "contents": {"text": {"max_characters": 50}, "max_age_hours": 0},
        "include_domains": ["a.com", "b.com"],
        "exclude_domains": ["c.com"],
        "system_prompt": "be brief",
        "output_schema": {"type": "object"},
    }


def test_search_falls_back_for_older_sdks(fake_sdk: type[FakeExa]) -> None:
    fake_sdk.legacy = True
    assert exa("search", "q", "--content", "summary").code == 0
    assert fake_sdk.calls == [
        (
            "search_and_contents",
            ("q",),
            {"type": "auto", "num_results": 10, "summary": True},
        )
    ]


def test_unknown_content_mode_requests_nothing() -> None:
    assert load(CLI).build_contents("none", 1, None) == {}


def test_attr_defaults_for_missing_objects() -> None:
    assert load(CLI)._attr(None, "x", "fallback") == "fallback"


def test_answer_with_and_without_schema(fake_sdk: type[FakeExa], work: Path) -> None:
    (work / "s.json").write_text("{}")
    fake_sdk.citations = [{"title": "C", "url": "c"}]
    assert json.loads(exa("answer", "why").out) == {
        "answer": "42",
        "citations": [{"title": "C", "url": "c"}],
    }
    fake_sdk.citations = None
    assert json.loads(exa("answer", "why", "--schema", "s.json").out)["citations"] == []
    assert [c[2] for c in fake_sdk.calls] == [
        {"text": True},
        {"text": True, "output_schema": {}},
    ]


def test_contents_params_are_top_level(fake_sdk: type[FakeExa]) -> None:
    exa("contents", "u1", "u2")
    exa(*("contents", "u1", "--content", "text", "--max-age-hours", "5"))
    assert [c[1:] for c in fake_sdk.calls] == [
        ((["u1", "u2"],), {"highlights": True}),
        ((["u1"],), {"text": {"max_characters": 8000}, "max_age_hours": 5}),
    ]


def test_human_output(fake_sdk: type[FakeExa]) -> None:
    fake_sdk.results = [{"url": "u", "highlights": ["a", "b", "c"]}, {"title": "T"}]
    assert exa("search", "q", "--human").out == (
        "(no title)\n  u\n  a … b\nT\n  None\n"
    )
    fake_sdk.citations = [{"url": "c"}]
    assert exa("answer", "q", "--human").out == "42\n  - c\n"


def test_unusable_result_list_is_an_error(fake_sdk: type[FakeExa]) -> None:
    fake_sdk.output = None
    with pytest.raises(TypeError, match="expected a list of results, got int"):
        load(CLI)._items(3)


def test_type_error_surfaces_when_there_is_no_older_method(
    fake_sdk: type[FakeExa], monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_sdk.legacy = True
    monkeypatch.setattr(fake_sdk, "search_and_contents", None)
    with pytest.raises(TypeError, match="contents"):
        exa("search", "q")


def test_pinned_sdk_has_the_methods_the_cli_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delitem(sys.modules, "exa_py")
    importlib.import_module("exa_py")
    monkeypatch.setattr(typing, "TYPE_CHECKING", True)
    client = load(CLI).Exa
    for method in ("search", "answer", "get_contents"):
        assert callable(getattr(client, method))
