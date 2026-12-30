"""figma-cli/figma with canned HTTP replies."""

from __future__ import annotations

import email.message
import io
import json
import urllib.error
import urllib.request
from typing import TYPE_CHECKING

import pytest
from support import FakeResponse, load, run_script

if TYPE_CHECKING:
    from pathlib import Path

SCRIPT = "figma-cli/figma"
TREE = {
    "name": "Page",
    "type": "FRAME",
    "id": "1:2",
    "children": [
        {"name": "T", "type": "TEXT", "id": "1:3", "characters": "a\nb"},
        {"children": None},
    ],
}


class Api:
    """Map URL prefixes to replies."""

    def __init__(self) -> None:
        self.replies: dict[str, bytes | Exception] = {}
        self.urls: list[str] = []

    def __call__(
        self, target: urllib.request.Request | str, timeout: int = 0
    ) -> FakeResponse:
        assert timeout
        if isinstance(target, str):
            url = target
        else:
            url = target.full_url
            assert target.get_header("X-figma-token") == "tok"
        self.urls.append(url)
        reply = next(v for k, v in self.replies.items() if url.startswith(k))
        if isinstance(reply, Exception):
            raise reply
        return FakeResponse(reply)


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> Api:
    fake = Api()
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    monkeypatch.setenv("FIGMA_TOKEN", " tok ")
    return fake


def test_token_file(home: Path) -> None:
    module = load(SCRIPT)
    with pytest.raises(SystemExit, match="No Figma token found"):
        module.load_token()
    env = home / ".figma.env"
    env.write_text("# note\n\nOTHER=1\nexport FIGMA_TOKEN = 'abc'\n")
    assert module.load_token() == "abc"
    env.write_text("OTHER=1\n")
    with pytest.raises(SystemExit):
        module.load_token()


def test_whoami_and_errors(api: Api) -> None:
    api.replies["https://api.figma.com/v1/me"] = b'{"id": "u"}'
    assert json.loads(run_script(SCRIPT, "whoami").out) == {"id": "u"}
    api.replies["https://api.figma.com/v1/me"] = urllib.error.HTTPError(
        "u", 403, "no", email.message.Message(), io.BytesIO(b"denied")
    )
    assert "Figma API 403 on /me: denied" in run_script(SCRIPT, "whoami").err
    api.replies["https://api.figma.com/v1/me"] = urllib.error.URLError("down")
    assert "Network error reaching Figma" in run_script(SCRIPT, "whoami").err


def test_tree_of_a_node(api: Api) -> None:
    api.replies["https://api.figma.com/v1/files/KEY/nodes"] = json.dumps(
        {"nodes": {"1:2": {"document": TREE}, "9:9": None}}
    ).encode()
    url = "https://www.figma.com/design/KEY/name?x=1"
    result = run_script(SCRIPT, "tree", url, "1-2", "--text")
    assert result.out == (
        "- Page  [FRAME] 1:2\n  - T  [TEXT] 1:3  «a ⏎ b»\n  - ?  [?] \n"
    )
    assert api.urls == ["https://api.figma.com/v1/files/KEY/nodes?ids=1%3A2"]
    shallow = run_script(SCRIPT, "tree", "KEY", "1:2", "--depth", "0")
    assert shallow.out == "- Page  [FRAME] 1:2\n"
    assert api.urls[-1].endswith("&depth=0")


def test_tree_of_a_file_and_empty_result(api: Api) -> None:
    api.replies["https://api.figma.com/v1/files/KEY/nodes"] = b'{"nodes": {}}'
    api.replies["https://api.figma.com/v1/files/KEY"] = json.dumps(
        {"document": TREE}
    ).encode()
    assert run_script(SCRIPT, "tree", "KEY").out.startswith("- Page")
    assert run_script(SCRIPT, "tree", "KEY", "--depth", "1").out.count("\n") == 3
    assert run_script(SCRIPT, "tree", "KEY", "7").out == "(no nodes returned)\n"


def test_nodes_and_file_print_raw_json(api: Api) -> None:
    api.replies["https://api.figma.com/v1/files/KEY"] = b'{"name": "\xc3\xa9"}'
    for argv in (["nodes", "KEY", "1-2", "3:4"], ["file", "KEY"]):
        assert run_script(SCRIPT, *argv).out == '{\n  "name": "é"\n}\n'
        assert run_script(SCRIPT, *argv, "--depth", "2").code == 0
    assert api.urls == [
        "https://api.figma.com/v1/files/KEY/nodes?ids=1%3A2%2C3%3A4",
        "https://api.figma.com/v1/files/KEY/nodes?ids=1%3A2%2C3%3A4&depth=2",
        "https://api.figma.com/v1/files/KEY",
        "https://api.figma.com/v1/files/KEY?depth=2",
    ]


def test_image_downloads_what_rendered(api: Api, work: Path) -> None:
    api.replies["https://api.figma.com/v1/images/KEY"] = json.dumps(
        {"images": {"1:2": "https://cdn/a", "3:4": None, "5:6": "https://bad/b"}}
    ).encode()
    api.replies["https://cdn/a"] = b"PNG"
    api.replies["https://bad/b"] = urllib.error.URLError("gone")
    result = run_script(SCRIPT, "image", "KEY", "1-2", "3-4", "5-6", "-o", "o")
    assert result.code == 0
    assert result.out.strip().endswith("o/1-2.png")
    assert (work / "o/1-2.png").read_bytes() == b"PNG"
    assert "(no render for 3:4)" in result.err
    assert "download failed for 5:6" in result.err


def test_image_failures(api: Api) -> None:
    api.replies["https://api.figma.com/v1/images/KEY"] = b'{"err": "bad scale"}'
    result = run_script(SCRIPT, "image", "KEY", "1-2")
    assert (result.code, "bad scale" in result.err) == (1, True)
    api.replies["https://api.figma.com/v1/images/KEY"] = b'{"images": null}'
    assert "No images downloaded" in run_script(SCRIPT, "image", "KEY", "1-2").err
