"""Shell helpers and the Python they call, with fake programs on PATH."""

from __future__ import annotations

import json
import re
import subprocess
from typing import TYPE_CHECKING

import pytest
from support import ROOT, SKILLS, run_script, run_shell

if TYPE_CHECKING:
    from pathlib import Path

PLAN_HELPERS = SKILLS / "execute-plan-md/helpers"
TRANSCRIBE = SKILLS / "elevenlabs-voice/transcribe.sh"
TTS = SKILLS / "elevenlabs-voice/tts.sh"
HELP_TREE = SKILLS / "update-cli/scripts/diff-help-tree.sh"
PLAN = """# Plan
**Status:** in_progress

### Task 1: First
**Files:**
- Create: `a.py`
- [x] done step
- [ ] Run `x` now

### Task 2: Second
**Files:** none
text
- [ ] Other step
"""


def shim(directory: Path, name: str, body: str) -> None:
    path = directory / name
    path.write_text(f"#!/usr/bin/env bash\n{body}\n")
    path.chmod(0o755)


# --- resolve-plan-dir ------------------------------------------------------


@pytest.fixture(params=["create-plan", "create-plan-md"])
def resolver(request: pytest.FixtureRequest) -> Path:
    return SKILLS / str(request.param) / "helpers/resolve-plan-dir.sh"


def test_plan_dir_priority(
    resolver: Path, work: Path, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    work = work.resolve()
    assert run_shell(resolver).out == f"{work}/plans\n"
    (work / "docs/plans").mkdir(parents=True)
    assert run_shell(resolver).out == f"{work}/docs/plans\n"
    prefs = work / "prefs"
    prefs.write_text("other: x\nplans_dir:  rel/dir  \n")
    assert run_shell(resolver, str(prefs)).out == f"{work}/rel/dir\n"
    prefs.write_text("plans_dir: ~/mine\n")
    assert run_shell(resolver, str(prefs)).out == f"{home}/mine\n"
    prefs.write_text("other: x\n")
    assert run_shell(resolver, str(prefs)).out == f"{work}/docs/plans\n"
    monkeypatch.setenv("PLAN_DIR", str(work / "env"))
    assert run_shell(resolver, str(prefs)).out == f"{work}/env\n"


def test_plan_dir_uses_the_repository_root(resolver: Path, work: Path) -> None:
    subprocess.run(["git", "init", "-q", str(work)], check=True)
    (work / "sub").mkdir()
    out = run_shell(resolver, cwd=work / "sub").out
    assert out == f"{work.resolve()}/plans\n"


# --- execute-plan-md -------------------------------------------------------


def test_plan_helpers_reject_bad_input() -> None:
    for name in ("archive-plan.sh", "mark-done.sh", "next-task.sh"):
        usage = run_shell(PLAN_HELPERS / name)
        assert (usage.code, "usage:" in usage.err) == (2, True)
    for name in ("archive-plan.sh", "next-task.sh"):
        missing = run_shell(PLAN_HELPERS / name, "gone.md")
        assert (missing.code, "plan not found" in missing.err) == (2, True)


def test_plan_lifecycle(work: Path) -> None:
    plan = work / "p.md"
    plan.write_text(PLAN)
    following = run_shell(PLAN_HELPERS / "next-task.sh", "p.md")
    assert following.out == (
        "TASK: ### Task 1: First\nFILES:\n  **Files:**\n  - Create: `a.py`\n"
        "STEP: - [ ] Run `x` now\n"
    )
    marked = run_shell(PLAN_HELPERS / "mark-done.sh", "p.md", "Run x")
    assert (marked.code, marked.out) == (0, "marked: - [x] Run `x` now\n")
    assert plan.read_text() == PLAN.replace("- [ ] Run", "- [x] Run")
    assert "TASK: ### Task 2" in run_shell(PLAN_HELPERS / "next-task.sh", "p.md").out
    run_shell(PLAN_HELPERS / "mark-done.sh", "p.md", "Other")
    assert run_shell(PLAN_HELPERS / "next-task.sh", "p.md").code == 1
    archived = run_shell(PLAN_HELPERS / "archive-plan.sh", "p.md")
    assert archived.out.endswith("/work/done/p.md\n")
    assert "**Status:** done" in (work / "done/p.md").read_text()
    assert not plan.exists()


def test_plan_python_helpers(work: Path) -> None:
    helpers = "execute-plan-md/helpers/"
    plan = work / "p.md"
    plan.write_text(PLAN)
    assert "Task 1" in run_script(helpers + "next-task.py", "p.md").out
    many = run_script(helpers + "mark-done.py", "p.md", "")
    assert (many.code, "2 unchecked steps match" in many.err) == (1, True)
    assert "  line 8: - [ ] Run `x` now" in many.err
    none = run_script(helpers + "mark-done.py", "p.md", "zzz")
    assert (none.code, "no unchecked step" in none.err) == (1, True)
    assert run_script(helpers + "mark-done.py", "p.md", "Run").code == 0
    assert run_script(helpers + "set-status-done.py", "p.md").code == 0
    assert "**Status:** done\n" in plan.read_text()
    plan.write_text("- [ ] loose")
    assert run_script(helpers + "next-task.py", "p.md").out == (
        "TASK: (unknown)\nFILES:\nSTEP: - [ ] loose\n"
    )
    plan.write_text("nothing")
    assert run_script(helpers + "next-task.py", "p.md").code == 1


# --- elevenlabs-voice ------------------------------------------------------

WORDS = [
    {"type": "spacing", "text": " "},
    {"text": "Hi", "speaker_id": "s0", "start": 61.5},
    {"type": "spacing", "text": " "},
    {"text": "there", "speaker_id": "s0"},
    {"text": "Yo", "speaker_id": "s1"},
]


def test_format_turns() -> None:
    script = "elevenlabs-voice/format-turns.py"
    turns = run_script(script, stdin=json.dumps({"words": WORDS}))
    assert turns.out == "[01:01] s0: Hi there\n\n[??:??] s1: Yo\n"
    assert run_script(script, stdin='{"text": "plain"}').out == "plain\n"


@pytest.fixture
def curl(shim_dir: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Fake curl: log arguments, write $REPLY to stdout or to the -o file."""
    shim(
        shim_dir,
        "curl",
        'printf "%s\\n" "$@" > "$HOME/curl.log"\n'
        'while [ $# -gt 0 ]; do [ "$1" = -o ] && OUT="$2"; shift; done\n'
        'if [ -n "${OUT:-}" ]; then printf "$REPLY" > "$OUT"\n'
        'else printf "%s" "$REPLY"; fi\n'
        'exit "${CURL_EXIT:-0}"',
    )
    monkeypatch.setenv("ELEVENLABS_API_KEY", "key")
    return shim_dir


def test_transcribe(
    curl: Path, work: Path, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert curl.is_dir()
    (work / "a.mp3").write_bytes(b"x")
    monkeypatch.setenv("REPLY", json.dumps({"text": "Hello", "words": WORDS}))
    assert run_shell(TRANSCRIBE, "a.mp3").out == "Hello\n"
    log = (home / "curl.log").read_text()
    assert "xi-api-key: key\n" in log
    assert "--max-time\n120\n" in log
    assert "diarize" not in log
    assert run_shell(TRANSCRIBE, "--diarize", "a.mp3").out.startswith("[01:01] s0")
    assert "diarize=true" in (home / "curl.log").read_text()
    monkeypatch.setenv("REPLY", '{"detail": "bad"}')
    failed = run_shell(TRANSCRIBE, "a.mp3")
    assert (failed.code, '{"detail": "bad"}' in failed.err) == (2, True)
    assert run_shell(TRANSCRIBE).code == 1


@pytest.mark.parametrize("script", [TRANSCRIBE, TTS])
def test_voice_key_file(
    script: Path, curl: Path, home: Path, work: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert curl.is_dir()
    (work / "a.mp3").touch()
    monkeypatch.delenv("ELEVENLABS_API_KEY")
    result = run_shell(script, "a.mp3", "o.ogg")
    assert (result.code, "API key not found" in result.err) == (1, True)
    path = home / ".config/elevenlabs/api_key"
    path.parent.mkdir(parents=True)
    path.write_text(" from-file\n")
    monkeypatch.setenv("REPLY", '{"text": "Hello"}')
    run_shell(script, "a.mp3", "o.ogg")
    assert "xi-api-key: from-file\n" in (home / "curl.log").read_text()


def test_tts(
    curl: Path, work: Path, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert curl.is_dir()
    monkeypatch.setenv("REPLY", r"OggS\000\002\000\000")
    assert run_shell(TTS, 'say "hi"', "out/v.ogg").out == "out/v.ogg\n"
    assert (work / "out/v.ogg").read_bytes().startswith(b"OggS")
    assert '"text": "say \\"hi\\""' in (home / "curl.log").read_text()
    assert run_shell(TTS, "-", "p.ogg", stdin="piped").code == 0
    assert '"text": "piped"' in (home / "curl.log").read_text()
    assert run_shell(TTS).code == 1
    monkeypatch.setenv("REPLY", '{"detail": "quota"}')
    odd = run_shell(TTS, "x", "e.ogg")
    assert (odd.code, "non-audio response" in odd.err) == (2, True)
    monkeypatch.setenv("CURL_EXIT", "22")
    failed = run_shell(TTS, "x", "e.ogg")
    assert (failed.code, "TTS request failed" in failed.err) == (2, True)
    assert "quota" in failed.err
    assert not (work / "e.ogg").exists()


def test_tts_default_output_path(
    curl: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # The default is in /tmp. A failed request leaves nothing there.
    shim(curl, "date", f'printf "%s" "{tmp_path.name}-$$"')
    monkeypatch.setenv("REPLY", "no")
    monkeypatch.setenv("CURL_EXIT", "22")
    shim(curl, "mkdir", 'echo "dir $*" >&2')
    for args, stdin in ((["-"], "piped"), (["text"], "")):
        result = run_shell(TTS, *args, stdin=stdin)
        assert (result.code, "dir -p /tmp\n" in result.err) == (2, True)
        assert "TTS request failed\nno" in result.err


# --- update-cli and exa ----------------------------------------------------


def test_help_tree(shim_dir: Path, work: Path) -> None:
    shim(
        shim_dir,
        "toy",
        'case "$*" in\n'
        '--version) echo "Update available: 1 -> 2"; echo "toy 1";;\n'
        '--help) printf "Commands:\\n  run  R\\n  bad  B\\n  help  H\\nFlags:\\n";;\n'
        '"run --help") echo "run help";;\n'
        "*) exit 3;;\nesac",
    )
    result = run_shell(HELP_TREE, "toy", "tree.txt")
    assert (result.code, result.err) == (0, "wrote tree.txt\n")
    text = (work / "tree.txt").read_text()
    assert "=== toy --version ===\ntoy 1\n" in text
    assert "=== toy run --help ===\nrun help\n" in text
    assert "(failed to fetch help for bad)" in text
    assert "toy help --help" not in text
    shim(
        shim_dir, "quiet", 'case "$*" in --help) echo hi;; *) echo "npm notice";; esac'
    )
    assert run_shell(HELP_TREE, "quiet", "quiet.txt").code == 0
    assert (work / "quiet.txt").read_text() == (
        "=== quiet --version ===\n\n=== quiet --help ===\nhi\n"
    )
    missing = run_shell(HELP_TREE, "nope", "tree.txt")
    assert (missing.code, "nope not on PATH" in missing.err) == (1, True)


def test_exa_wrapper(
    shim_dir: Path, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shim(shim_dir, "uv", 'echo "$EXA_API_KEY|$*"')
    (home / ".exa.env").write_text("export EXA_API_KEY=from-file\n")
    wrapper = SKILLS / "exa-cli/exa"
    out = run_shell(wrapper, "search", "q").out
    assert out.startswith("from-file|run --quiet --with exa-py==")
    assert out.endswith("/exa-cli/cli.py search q\n")
    monkeypatch.setenv("EXA_API_KEY", "from-env")
    assert run_shell(wrapper, "x").out.startswith("from-env|")


def test_exa_is_checked_against_the_version_it_ships_with() -> None:
    pin = re.search(r"exa-py==[\d.]+", (SKILLS / "exa-cli/exa").read_text())
    project = (ROOT / ".github/pyproject.toml").read_text()
    assert pin
    assert f'"{pin[0]}"' in project
