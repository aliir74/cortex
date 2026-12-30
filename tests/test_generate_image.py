"""generate-image/generate.py with canned HTTP replies."""

from __future__ import annotations

import base64
import email.message
import io
import json
import urllib.error
import urllib.request
from typing import TYPE_CHECKING

import pytest
from support import FakeResponse, Result, run_script

if TYPE_CHECKING:
    from pathlib import Path

SCRIPT = "generate-image/generate.py"
PIXELS = b"\x89PNG data"
B64 = base64.b64encode(PIXELS).decode()


class Api:
    """Serve one reply and keep the requests."""

    def __init__(self) -> None:
        self.reply: object = {"data": [{"b64_json": B64}], "usage": {"total": 1}}
        self.error: Exception | None = None
        self.requests: list[urllib.request.Request] = []

    def __call__(
        self, request: urllib.request.Request, timeout: int = 0
    ) -> FakeResponse:
        assert timeout == 180
        self.requests.append(request)
        if self.error:
            raise self.error
        return FakeResponse(json.dumps(self.reply).encode())

    def body(self) -> bytes:
        data = self.requests[-1].data
        assert isinstance(data, bytes)
        return data


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> Api:
    fake = Api()
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    monkeypatch.setenv("OPENAI_API_KEY", "o-key")
    monkeypatch.setenv("GEMINI_API_KEY", "g-key")
    return fake


def generate(*argv: str) -> Result:
    return run_script(SCRIPT, "--prompt", "a cat", "--output", "out/c.png", *argv)


def test_openai_generate(api: Api, work: Path) -> None:
    result = generate("--size", "1x1")
    assert result.code == 0
    assert (work / "out/c.png").read_bytes() == PIXELS
    assert "MODEL: gpt-image-1.5\nMODE: generate\nUSAGE:" in result.out
    assert json.loads(api.body()) == {
        "model": "gpt-image-1.5",
        "prompt": "a cat",
        "size": "1x1",
        "quality": "medium",
        "n": 1,
    }
    assert api.requests[0].get_header("Authorization") == "Bearer o-key"


def test_openai_edit_multipart(api: Api, work: Path) -> None:
    for name in ("a.jpg", "b.unknownext", "m.png"):
        (work / name).write_bytes(name.encode())
    api.reply = {"data": [{"b64_json": B64}]}
    result = generate(
        *("--input-image", "a.jpg", "--input-image", "b.unknownext"),
        *("--mask", "m.png"),
    )
    assert "MODE: edit" in result.out
    assert "USAGE" not in result.out
    body = api.body()
    assert body.count(b'name="image[]"') == 2
    assert b'name="mask"; filename="m.png"' in body
    assert b"Content-Type: image/jpeg\r\n\r\na.jpg\r\n" in body
    assert b"Content-Type: image/png\r\n\r\nb.unknownext\r\n" in body
    assert generate("--input-image", "a.jpg").code == 0
    assert b'name="image"; filename="a.jpg"' in api.body()
    assert b"mask" not in api.body()


def test_gemini(api: Api, work: Path) -> None:
    (work / "a.png").write_bytes(b"in")
    part = {"inlineData": {"data": B64, "mimeType": "image/webp"}}
    api.reply = {"candidates": [{"content": {"parts": [{"text": "hi"}, part]}}]}
    result = generate(
        *("--provider", "gemini", "--aspect-ratio", "4:3", "--input-image", "a.png")
    )
    assert "MIME: image/webp" in result.out
    parts = json.loads(api.body())["contents"][0]["parts"]
    assert parts[0]["text"] == "a cat\n\nAspect ratio: 4:3."
    assert parts[1]["inline_data"]["mime_type"] == "image/png"
    assert generate("--provider", "gemini").code == 0


@pytest.mark.parametrize(
    ("reply", "message"),
    [
        ({}, "No candidates"),
        (
            {"candidates": [{"content": {"parts": [{"text": "sorry"}, {}]}}]},
            "No image in response. Model text: sorry",
        ),
        ([], "'list' object has no attribute 'get'"),
    ],
)
def test_gemini_bad_replies(api: Api, reply: object, message: str) -> None:
    api.reply = reply
    result = generate("--provider", "gemini")
    assert result.code == 1
    assert "STATUS: error" in result.out
    assert message in result.out


@pytest.mark.parametrize("extra", [[], ["--input-image", "a.png"]])
def test_openai_reply_without_image(api: Api, extra: list[str], work: Path) -> None:
    (work / "a.png").touch()
    api.reply = {"data": [{}]}
    assert "ERROR: No b64_json in response" in generate(*extra).out


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        ([], "OPENAI_API_KEY not set"),
        (["--input-image", "a.png"], "OPENAI_API_KEY not set"),
        (["--provider", "gemini"], "GEMINI_API_KEY not set"),
    ],
)
def test_missing_keys(argv: list[str], message: str) -> None:
    result = generate(*argv)
    assert (result.code, message in result.out) == (1, True)


@pytest.mark.usefixtures("api")
def test_argument_errors() -> None:
    assert "--mask requires --input-image" in generate("--mask", "m.png").out
    missing = generate("--input-image", "gone.png")
    assert "Input image not found" in missing.out
    mask = generate(*("--provider", "gemini", "--input-image", "a", "--mask", "m"))
    assert "--mask is OpenAI-only" in mask.out


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ('{"error": {"message": "quota"}}', "HTTP 429: quota"),
        ('{"other": 1}', 'HTTP 429: {"other": 1}'),
        ("<html>", "HTTP 429: <html>"),
        ('["x"]', 'HTTP 429: ["x"]'),
    ],
)
def test_http_errors(api: Api, body: str, message: str) -> None:
    api.error = urllib.error.HTTPError(
        "u", 429, "slow", email.message.Message(), io.BytesIO(body.encode())
    )
    assert f"ERROR: {message}\n" in generate().out


def test_network_error(api: Api) -> None:
    api.error = urllib.error.URLError("down")
    result = generate()
    assert (result.code, "down" in result.out) == (1, True)
