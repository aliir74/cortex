"""Permission gates: which commands are allowed, asked about, blocked or ignored."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from support import HOOKS, Result, run_shell

if TYPE_CHECKING:
    from pathlib import Path

ALLOW, ASK, SILENT, BLOCK = "allow", "ask", "silent", "block"
STRIPPED = ("gemini", "imsg", "ntn", "signal-cli", "stripe", "unleash")

CASES: dict[str, dict[str, list[str]]] = {
    "clickup": {
        SILENT: ["ls", "echo clickup", "clickup auth", "clickup version"],
        ALLOW: ["clickup task view 1", "clickup sprint current", "clickup inbox"],
        ASK: ["clickup task edit 1", "clickup comment add 1", "clickup status set x"],
    },
    "gemini": {
        SILENT: ["ls", "gemini --version", "gemini -l"],
        ALLOW: [
            "gemini mcp list",
            "gemini gemma status",
            "gemini -p 'hi'",
            "gemini --prompt=hi",
        ],
        ASK: [
            "gemini -p hi -y",
            "gemini --approval-mode yolo -p hi",
            "gemini --skip-trust -p hi",
            "gemini gemma setup",
            "gemini mcp add x",
        ],
    },
    "gws": {
        SILENT: ["ls", "echo gws gmail"],
        ALLOW: [
            "gws auth status",
            "gws gmail +send --help",
            "gws gmail +triage",
            "gws gmail users messages list",
            "GOOGLE_WORKSPACE_CLI_ACCOUNT=a gws gmail getProfile",
            "gws calendar +agenda",
            "gws calendar events list",
            "gws drive files get",
            'gws gmail users messages batchModify --json {"removeLabelIds":["INBOX"]}',
        ],
        ASK: [
            "gws gmail +send",
            "gws calendar events insert",
            "gws gmail users messages batchModify removeLabelIds addLabelIds",
            "gws gmail users messages batchModify --json {}",
        ],
    },
    "imsg": {
        SILENT: ["ls", "grep imsg-cli file"],
        ALLOW: ["imsg --help", "imsg status", "/opt/bin/imsg history 1"],
        ASK: ["imsg send hi", "cd x && imsg react 1"],
    },
    "ntn": {
        SILENT: ["ls", "echo ntnx"],
        ALLOW: [
            "ntn doctor",
            "ntn pages update --help",
            "ntn api ls",
            "ntn api v1/pages --docs",
            "ntn api v1/search -d {}",
            "ntn api v1/databases/abc/query -d {}",
            "ntn api v1/users page_size==5",
            "ntn datasources query x",
            "ntn pages get x",
            "ntn files list",
            "ntn workers list",
        ],
        ASK: [
            "ntn api v1/pages -d {}",
            "ntn api v1/pages/x -X PATCH",
            "ntn api v1/pages title=x",
            "ntn pages create",
            "ntn auth token",
        ],
    },
    "signal-cli": {
        SILENT: ["ls", "echo signal-cli is installed"],
        ALLOW: [
            "signal-cli --help",
            "signal-cli --version",
            "signal-cli -a +1 -o json listContacts",
        ],
        ASK: [
            "signal-cli -a +1 send -m hi +2",
            "signal-cli listContacts && signal-cli send -m hi +2",
            "signal-cli somethingNew",
        ],
    },
    "snow": {
        SILENT: ["ls", "snow connection list"],
        ALLOW: [
            "snow cortex complete hi",
            "snow object list table",
            "snow logs x",
            "snow app bundle",
        ],
        ASK: ["snow sql -q 'select 1'", "snow object drop table x"],
    },
    "stripe": {
        SILENT: ["ls", "echo 'about stripe things'"],
        ALLOW: [
            "stripe version",
            "stripe customers create --help",
            "stripe --map",
            "stripe login",
            "stripe config --list",
            "stripe get /v1/x",
            "stripe logs tail",
            "stripe listen",
            "stripe docs",
            "stripe customers list",
            "stripe v2 core events retrieve x",
        ],
        ASK: ["stripe customers create", "stripe trigger x", "stripe post /v1/x"],
        BLOCK: [
            "stripe customers list --live",
            "stripe get /v1/x --api-key=sk_live_",
            "STRIPE_API_KEY=rk_live_abc; stripe customers list",
        ],
    },
    "unleash": {
        SILENT: ["ls", "npm view unleash-client"],
        ALLOW: [
            "unleash --version",
            "unleash api GET /x",
            "unleash --profile staging api get /x",
            "unleash --json whoami",
            '"/p/unleash-cli/unleash" flags list',
            "unleash flag get x",
        ],
        ASK: ["unleash api POST /x", "unleash flag toggle x --on"],
    },
}


def gate(name: str, command: str, hooks: Path = HOOKS) -> Result:
    payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})
    return run_shell(hooks / f"{name}-permission-check.sh", stdin=payload)


def decision(result: Result) -> str:
    if result.code == 2:
        assert result.err.startswith("BLOCKED:")
        return BLOCK
    assert (result.code, result.err) == (0, "")
    if not result.out:
        return SILENT
    output = json.loads(result.out)["hookSpecificOutput"]
    assert output["hookEventName"] == "PreToolUse"
    assert output["permissionDecisionReason"]
    return str(output["permissionDecision"])


@pytest.mark.parametrize("name", CASES)
def test_decisions(name: str) -> None:
    got = {c: decision(gate(name, c)) for group in CASES[name].values() for c in group}
    want = {c: verdict for verdict, group in CASES[name].items() for c in group}
    assert got == want


def test_every_hook_is_covered_and_registered() -> None:
    names = {p.name.removesuffix("-permission-check.sh") for p in HOOKS.glob("*.sh")}
    assert names == set(CASES)
    registered = (HOOKS / "hooks.json").read_text()
    assert all(f"/hooks/{name}-permission-check.sh" in registered for name in names)


def test_live_stripe_key_in_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STRIPE_API_KEY", "sk_live_abc")
    assert decision(gate("stripe", "stripe customers list")) == BLOCK


@pytest.mark.parametrize("name", STRIPPED)
def test_heredoc_bodies_are_not_commands(name: str, tmp_path: Path) -> None:
    command = f"cat <<'EOF'\n{name} send\nEOF\n"
    assert decision(gate(name, command)) == SILENT
    after = f"cat <<-EOF\ntext\n\tEOF\n{name} doSomething"
    assert decision(gate(name, after)) == ASK
    # Without the shared filter the gate still works, and errs towards asking.
    copy = tmp_path / "hooks"
    copy.mkdir()
    script = HOOKS / f"{name}-permission-check.sh"
    (copy / script.name).symlink_to(script)
    assert decision(gate(name, command, copy)) == ASK


@pytest.mark.parametrize("name", CASES)
def test_payload_without_a_command(name: str) -> None:
    script = HOOKS / f"{name}-permission-check.sh"
    assert decision(run_shell(script, stdin="{}")) == SILENT
