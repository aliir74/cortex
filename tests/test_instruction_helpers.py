"""helpers/: adherence probes, contracts and description edits."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from support import FakeRun, Result, invoke, load, run_script

if TYPE_CHECKING:
    from collections.abc import Sequence

PROBE = "helpers/adherence-probe.py"
CONTRACTS = "helpers/skill-contracts.py"
DESCRIBE = "helpers/set-skill-description.py"


@pytest.mark.parametrize("script", [PROBE, CONTRACTS])
def test_data_dir_resolution(
    script: str, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = home / ".claude/plugins/data"
    assert str(base / "cortex-cortex") == load(script).DATA_DIR
    (base / "cortex").mkdir(parents=True)
    assert str(base / "cortex") == load(script).DATA_DIR
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", "/data")
    assert load(script).DATA_DIR == "/data"


# --- adherence-probe -------------------------------------------------------


def write_probes(work: Path, *probes: dict[str, str]) -> None:
    (work / "p.json").write_text(json.dumps(probes))


def probe(name: str, **fields: str) -> dict[str, str]:
    return {"id": name, "rule": f"rule {name}", "prompt": f"ask {name}", **fields}


def answers(monkeypatch: pytest.MonkeyPatch, *replies: str) -> FakeRun:
    queue = list(replies)

    def handler(_cmd: Sequence[str]) -> tuple[int, str, str]:
        return 0, queue.pop(0), "some stderr"

    fake = FakeRun(handler)
    monkeypatch.setattr(subprocess, "run", fake)
    return fake


def run_probes(*argv: str) -> Result:
    return run_script(PROBE, "--probes", "p.json", *argv)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("{}", "must hold a JSON list"),
        ('[{"id": "a"}]', "probe 0 lacks 'rule'"),
        (json.dumps([probe("a")]), "needs at least one of want/avoid"),
        (
            json.dumps([probe("a", want="x"), probe("a", want="x")]),
            "duplicate probe id a",
        ),
        (json.dumps([probe("a", want="(")]), "cannot load probes"),
        ("nope", "cannot load probes"),
    ],
)
def test_probe_file_errors(content: str, message: str, work: Path) -> None:
    (work / "p.json").write_text(content)
    result = run_probes()
    assert (result.code, message in result.err) == (2, True)


def test_probe_file_missing_and_listing(work: Path) -> None:
    result = run_probes()
    assert (result.code, "no probes file at" in result.err) == (2, True)
    write_probes(work, probe("a", want="x"), probe("b", avoid="y", scope="project"))
    listing = run_probes("--list").out
    assert "a                            user     rule a" in listing
    assert "b                            project  rule b" in listing
    unknown = run_probes("--only", "a, zz")
    assert (unknown.code, "unknown probe id(s): zz" in unknown.err) == (2, True)


def test_probes_pass(work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write_probes(work, probe("a", want="YES", avoid="no"), probe("b", want="x"))
    fake = answers(monkeypatch, "yes indeed")
    result = run_probes("--only", "a", "--cwd", "~/x", "--json", "o.json")
    assert result.code == 0
    assert "[PASS] user    a" in result.out
    assert "1/1 passed\n" in result.out
    assert fake.calls == [["claude", "-p", "ask a", "--model", "haiku"]]
    assert str(fake.kwargs[0]["cwd"]).endswith("/home/x")
    saved = json.loads((work / "o.json").read_text())
    assert (saved["passed"], saved["results"][0]["pass_rate"]) == (1, "1/1")


def test_probes_fail_flake_and_error(
    work: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_probes(
        work,
        probe("miss", want="yes", avoid="no"),
        probe("flaky", want="yes"),
        probe("auth", avoid="no"),
    )
    answers(monkeypatch, "no", "no", "yes", "hm", "Please run /login", "")
    result = run_probes("--repeat", "2")
    assert result.code == 1
    assert "[FAIL] user    miss" in result.out
    assert "0/2    missing /yes/; found forbidden /no/ at 0" in result.out
    assert "[FLAK] user    flaky" in result.out
    assert "[ERR ] user    auth" in result.out
    assert "could not authenticate" in result.out
    assert "0/3 passed, 1 flaky, 1 failed, 1 errored" in result.out


def test_probe_process_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    module = load(PROBE)
    item = probe("a", want="x")
    fake = answers(monkeypatch, "")
    empty = module.run_probe(item, "m", None, "~/cfg", 5)
    assert empty["detail"] == "empty answer (stderr: some stderr)"
    env = fake.kwargs[0]["env"]
    assert isinstance(env, dict)
    assert str(env["CLAUDE_CONFIG_DIR"]).endswith("/home/cfg")

    def fail(error: Exception) -> str:
        def raising(*_args: object, **_kwargs: object) -> None:
            raise error

        monkeypatch.setattr(subprocess, "run", raising)
        outcome = module.run_probe(item, "m", None, None, 5)
        assert outcome["status"] == "ERROR"
        return str(outcome["detail"])

    assert fail(subprocess.TimeoutExpired("claude", 5)) == "timeout after 5s"
    assert fail(FileNotFoundError()) == "`claude` CLI not found on PATH"


def test_probe_config_dir_warning(work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write_probes(work, probe("a", want="x"))
    (work / "cfg").mkdir()
    answers(monkeypatch, "x", "x")
    assert "has no credentials file" in run_probes("--config-dir", "cfg").err
    (work / "cfg/.credentials.json").touch()
    assert run_probes("--config-dir", "cfg").err == ""


# --- skill-contracts -------------------------------------------------------


def contract(path: str, pattern: str, **extra: str) -> dict[str, str]:
    return {"file": path, "pattern": pattern, "why": "because", **extra}


def test_contracts_report(work: Path, home: Path) -> None:
    (home / "a.md").write_text("one\nTWO\nthree\n")
    contracts = [
        contract("~/a.md", "two.three", flags="isz"),
        contract("~/a.md", "two"),
        contract("~/gone.md", "x"),
        contract("~/a.md", "("),
    ]
    (work / "c.json").write_text(json.dumps(contracts))
    result = run_script(CONTRACTS, "--file", "c.json")
    assert result.code == 1
    assert "OK   ~/a.md:2  [ok]  because" in result.out
    for status in ("broken", "missing-file", "bad-regex"):
        assert f"[{status}]" in result.out
    assert "1/4 contracts hold." in result.out
    as_json = run_script(CONTRACTS, "--file", "c.json", "--json")
    assert as_json.code == 1
    assert [r["status"] for r in json.loads(as_json.out)] == [
        *("ok", "broken", "missing-file", "bad-regex")
    ]
    listing = run_script(CONTRACTS, "--file", "c.json", "--list")
    assert listing.out.splitlines()[1] == "~/a.md  ::  two  ::  because"


def test_contracts_all_hold(work: Path) -> None:
    (work / "a.md").write_text("x")
    (work / "c.json").write_text(json.dumps([contract("a.md", "x")]))
    result = run_script(CONTRACTS, "--file", "c.json")
    assert (result.code, "1/1 contracts hold.\n" in result.out) == (0, True)
    assert run_script(CONTRACTS, "--file", "c.json", "--json").code == 0


def test_contracts_input_errors(work: Path) -> None:
    assert "--self-test" in run_script(CONTRACTS, "--help").out
    missing = run_script(CONTRACTS, "--file")
    assert (missing.code, "no contracts file at" in missing.err) == (1, True)
    for content, message in (("{}", "JSON list"), ("[{}]", "contract 0 lacks 'file'")):
        (work / "c.json").write_text(content)
        result = run_script(CONTRACTS, "--file", "c.json")
        assert (result.code, message in result.err) == (1, True)


def test_contracts_self_test(monkeypatch: pytest.MonkeyPatch) -> None:
    passing = run_script(CONTRACTS, "--self-test")
    assert (passing.code, "example contracts parse" in passing.out) == (0, True)
    module = load(CONTRACTS)
    monkeypatch.setattr(module, "EXAMPLE_CONTRACTS", "gone.json")
    monkeypatch.setattr(module, "check", lambda _cases: [])
    result = invoke(lambda: module.main(["--self-test"]))
    assert result.code == 1
    assert "REGRESSION: statuses []" in result.out
    assert "example contracts file unusable" in result.out


# --- set-skill-description -------------------------------------------------

SKILL = "---\nname: x\ndescription: >\n  first\n\n  second\nmodel: m\n---\nBody\n"


@pytest.fixture
def skill(work: Path) -> Path:
    path = work / "skills/x/SKILL.md"
    path.parent.mkdir(parents=True)
    path.write_text(SKILL)
    return path


def describe(*argv: str) -> Result:
    return run_script(DESCRIBE, "--skills-dir", "skills", *argv)


@pytest.mark.parametrize("target", ["x", "skills/x", "skills/x/SKILL.md"])
def test_description_is_replaced(skill: Path, target: str) -> None:
    assert describe("--report", target).out == "12\n"
    result = describe(target, "Use when: `a`")
    assert (result.code, result.out) == (0, f"{target}: 12 -> 13 chars\n")
    assert skill.read_text() == (
        "---\nname: x\ndescription: Use when: `a`\nmodel: m\n---\nBody\n"
    )


def test_description_block_at_end_of_frontmatter(skill: Path) -> None:
    skill.write_text("---\ndescription: |\n  only\n---\n")
    assert describe("x", "new").code == 0
    assert skill.read_text() == "---\ndescription: new\n---\n"


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("Body", "file does not start with frontmatter"),
        ("---\nname: x\n", "unterminated frontmatter"),
        ("---\nname: x\n---\n", "x: no description field to replace"),
    ],
)
def test_description_bad_files(skill: Path, content: str, message: str) -> None:
    skill.write_text(content)
    result = describe("x", "new")
    assert (result.code, message in result.err) == (1, True)
    assert skill.read_text() == content


def test_description_argument_errors(skill: Path) -> None:
    assert "Usage:" in run_script(DESCRIBE, "--help").out
    assert "needs a value" in run_script(DESCRIBE, "--skills-dir").err
    assert "Usage:" in describe("x").err
    assert "single line" in describe("x", "a\nb").err
    assert "no SKILL.md for 'nope'" in describe("nope", "new").err
    assert "does not match input" in describe("x", " padded").err
    assert skill.read_text() == SKILL
    skill.write_text("---\nname: x\n---\n")
    assert describe("--report", "x").out == "0\n"


def test_description_aborts_if_reparse_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    module = load(DESCRIBE)
    found = [module.find_desc(SKILL), None]
    monkeypatch.setattr(module, "find_desc", lambda _body: found.pop(0))
    with pytest.raises(SystemExit, match="aborted"):
        module.replace(SKILL, "new")


def test_description_self_test(monkeypatch: pytest.MonkeyPatch) -> None:
    assert run_script(DESCRIBE, "--self-test").out.endswith("all passed\n")
    module = load(DESCRIBE)
    body = "---\ndescription: v\n---\n"
    monkeypatch.setattr(module, "SELF_TEST_CASES", [("wrong", body, "other")])
    result = invoke(module.main, "--self-test")
    assert (result.code, "FAIL parse [wrong]" in result.out) == (1, True)
    monkeypatch.setattr(module, "SELF_TEST_CASES", [("case", body, "v")])
    for broken, message in (
        ("---\ndescription: other\n---\n", "FAIL write [case]"),
        ("---\ndescription: NEW VALUE\nx: >\n  orphan\n---\n", "FAIL orphan [case]"),
    ):
        monkeypatch.setattr(module, "replace", lambda _b, _n, out=broken: (out, ""))
        assert message in invoke(module.main, "--self-test").out
