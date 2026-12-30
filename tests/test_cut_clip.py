"""cut-clip/cut_clip.py with fake media tools."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from support import FakeRun, Result, load, run_script

if TYPE_CHECKING:
    from collections.abc import Sequence

SCRIPT = "cut-clip/cut_clip.py"


def spoken(*texts: str, gap: float = 0.0) -> list[dict[str, object]]:
    """Give each word one second, with an optional pause after each."""
    return [
        {"text": t, "start": i * (1 + gap), "end": i * (1 + gap) + 1}
        for i, t in enumerate(texts)
    ]


class Tools:
    """Fake yt-dlp, ffmpeg, ffprobe and curl."""

    def __init__(self) -> None:
        self.words = spoken("Hello", "big", "world.", "then", "goodbye", "friends")
        self.reply: str | None = None
        self.verify_text = "Hello"
        self.downloads = True
        self.fail = ""
        self.fake = FakeRun(self.handle)

    def handle(self, cmd: Sequence[str]) -> tuple[int, str, str]:
        if cmd[0] == self.fail:
            return 3, "", "boom"
        if cmd[0] == "yt-dlp" and self.downloads:
            Path(cmd[3].replace("%(ext)s", "mp4")).write_text("video")
        if cmd[0] == "ffprobe":
            return 0, "6.0\n", ""
        if cmd[0] == "curl":
            if self.reply is not None:
                return 0, self.reply, ""
            return 0, json.dumps({"text": self.verify_text, "words": self.words}), ""
        return 0, "", ""

    def commands(self, name: str) -> list[list[str]]:
        return [c for c in self.fake.calls if c[0] == name]


@pytest.fixture
def tools(work: Path, monkeypatch: pytest.MonkeyPatch) -> Tools:
    (work / "in.mp4").write_text("video")
    fake = Tools()
    monkeypatch.setattr(subprocess, "run", fake.fake)
    monkeypatch.setattr(shutil, "which", lambda name: name)
    monkeypatch.setenv("ELEVENLABS_API_KEY", "key")
    return fake


def clip(start: str, end: str, *argv: str) -> Result:
    return run_script(SCRIPT, "in.mp4", "--from", start, "--to", end, *argv)


def test_cut_uses_word_times_and_verifies(tools: Tools, work: Path) -> None:
    result = clip("hello", "WORLD")
    assert result.code == 0
    assert "start  0:00.00  (Hello)" in result.out
    assert "end    0:03.10  (world.)" in result.out
    assert "verify Hello" in result.out
    cut = tools.commands("ffmpeg")[1]
    assert cut[2:6] == ["-ss", "0.000", "-to", "3.100"]
    assert "libx264" in cut
    assert Path(cut[-1]).name == "in-clip.mp4"
    assert (work / "in.mp4.stt.json").is_file()
    assert len(tools.commands("curl")) == 2
    again = clip("hello", "world", "--no-verify", "--copy", "--out", "o/x.mp4")
    assert "verify" not in again.out
    assert len(tools.commands("curl")) == 2
    assert tools.commands("ffmpeg")[-1][-5:-3] == ["-c", "copy"]
    assert (work / "o").is_dir()


def test_multi_word_phrases(tools: Tools) -> None:
    result = clip("big world", "then goodbye", "--no-verify")
    assert "start  0:00.85  (big world.)" in result.out
    assert "end    0:05.10  (then goodbye)" in result.out
    assert "fuzzy" not in result.out
    assert len(tools.commands("ffmpeg")) == 2


def test_trailing_marker_keeps_the_run_on(tools: Tools) -> None:
    assert "(then goodbye friends)" in clip("hello", "then...").out
    tools.verify_text = ""
    assert "verify <no speech>" in clip("hello", "then…").out


def test_trailing_marker_stops_at_a_pause() -> None:
    module = load(SCRIPT)
    words = spoken("a", "b", gap=0.5)
    assert module.extend_trailing(words, 1) == 1


def test_fuzzy_match_and_repeat_note(tools: Tools) -> None:
    tools.words = spoken("Helo", "world", "stop", "again", "stop")
    result = clip("hello world", "stop", "--language", "eng")
    assert "[fuzzy 0.95]" in result.out
    assert "--from matched" in result.out
    assert "language_code=eng" in tools.commands("curl")[0]
    fuzzy_end = clip("stop", "agian stop", "--no-verify")
    assert "(again stop)  [fuzzy" in fuzzy_end.out


def test_phrase_lookup_respects_word_boundaries() -> None:
    module = load(SCRIPT)
    words = [{"norm": n} for n in ("cart", "art", "art")]
    hit, _ = module.find_phrase(words, "art", 2)
    assert hit == (2, 3, 1.0, 2)
    with pytest.raises(SystemExit):
        module.find_phrase(words, "art", 3)
    with pytest.raises(SystemExit):
        module.find_phrase(words, "...")


@pytest.mark.usefixtures("tools")
def test_unmatched_phrases_show_candidates() -> None:
    start = clip("zzzz qqqq", "world")
    assert (start.code, "Could not locate --from" in start.err) == (1, True)
    assert "no match for --from" in start.err
    end = clip("big", "zzzz")
    assert (end.code, "Could not locate --to" in end.err) == (1, True)
    assert "0:03.00  then" in end.err


@pytest.mark.usefixtures("tools")
def test_empty_range_is_rejected() -> None:
    result = clip("world", "world", "--pad-end", "-5")
    assert "is not after start" in result.err


def test_list_prints_words_only(tools: Tools) -> None:
    tools.words = [
        {"type": "spacing", "text": " ", "start": 0},
        {"text": "[laughs]", "start": 0},
        {"text": "", "start": 0},
        {"text": "untimed"},
        {"text": "Hi", "start": 61},
    ]
    result = run_script(SCRIPT, "in.mp4", "--list", "--keep-temp")
    assert result.out == "   0  1:01.00  Hi\n"
    assert "1 words, media 6.00s" in result.err
    kept = Path(result.err.split("temp   ")[1].strip())
    assert kept.is_dir()


def test_url_source_is_downloaded_and_cached(tools: Tools, home: Path) -> None:
    url = "https://video.test/v"
    result = run_script(SCRIPT, url, "--list")
    assert result.code == 0
    assert tools.commands("yt-dlp")[0][-1] == url
    assert len(list((home / ".cache/cut-clip").glob("*.stt.json"))) == 1
    tools.downloads = False
    assert "yt-dlp produced no file" in run_script(SCRIPT, url, "--list").err


def test_key_file(tools: Tools, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ELEVENLABS_API_KEY")
    argv = (SCRIPT, "in.mp4", "--list")
    assert "ElevenLabs API key not found" in run_script(*argv).err
    path = home / ".config/elevenlabs/api_key"
    path.parent.mkdir(parents=True)
    path.write_text("from-file\n")
    assert run_script(*argv).code == 0
    assert "xi-api-key: from-file" in tools.commands("curl")[0]


def test_failures_are_reported(tools: Tools, monkeypatch: pytest.MonkeyPatch) -> None:
    argv = (SCRIPT, "in.mp4", "--list")
    assert run_script(SCRIPT, "in.mp4").code == 2
    assert "source not found" in run_script(SCRIPT, "gone.mp4", "--list").err
    for reply, message in (
        ("<html>", "transcription returned non-JSON"),
        ('{"detail": "no"}', "transcription failed"),
        ('{"words": []}', "transcript has no timed words"),
    ):
        tools.reply = reply
        assert message in run_script(*argv).err
    tools.fail = "ffmpeg"
    assert "ffmpeg failed (exit 3)\nboom" in run_script(*argv).err
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    assert "ffmpeg not found on PATH" in run_script(*argv).err


def test_normalize_folds_persian_and_arabic() -> None:
    normalize = load(SCRIPT).normalize
    assert normalize("كتابِ‌ي  ۱۲٣!") == "کتابی 123"
