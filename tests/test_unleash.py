"""unleash-cli/unleash with canned HTTP replies."""

from __future__ import annotations

import email.message
import io
import json
import urllib.error
import urllib.request
from typing import TYPE_CHECKING

import pytest
from support import FakeResponse, Result, load, run_script

if TYPE_CHECKING:
    from pathlib import Path

SCRIPT = "unleash-cli/unleash"
BASE = "https://flags.test"
ENVS = [
    {"name": "dev", "enabled": True, "strategies": [{"name": "default"}, {}]},
    {"name": "prod", "enabled": False},
]
STRATEGIES = "/api/admin/projects/default/features/f/environments/dev/strategies"


class Api:
    """Queue replies and keep (method, path, body)."""

    def __init__(self) -> None:
        self.replies: list[object] = []
        self.calls: list[tuple[str, str, object]] = []

    def __call__(
        self, request: urllib.request.Request, timeout: int = 0
    ) -> FakeResponse:
        assert timeout == 30
        assert request.get_header("Authorization") == "pat"
        data = request.data
        body = json.loads(data) if isinstance(data, bytes) else None
        assert (request.get_header("Content-type") is None) == (body is None)
        path = request.full_url.removeprefix(BASE)
        self.calls.append((request.get_method(), path, body))
        reply = self.replies.pop(0)
        if isinstance(reply, BaseException):
            raise reply
        if isinstance(reply, bytes):
            return FakeResponse(reply)
        return FakeResponse(json.dumps(reply).encode())


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> Api:
    fake = Api()
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    monkeypatch.setenv("UNLEASH_URL", BASE + "/")
    monkeypatch.setenv("UNLEASH_PAT", "pat")
    return fake


def unleash(api: Api, reply: object, *argv: str) -> Result:
    api.replies = reply if isinstance(reply, list) else [reply]
    return run_script(SCRIPT, *argv)


def http_error(code: int, body: str) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        "u", code, "x", email.message.Message(), io.BytesIO(body.encode())
    )


def test_env_file_profiles(api: Api, home: Path) -> None:
    (home / ".unleash.env").write_text(
        "# note\n\nnot a pair\nUNLEASH_URL=https://ignored\n"
        f"UNLEASH_URL_MY_STAGE='{BASE}'\nUNLEASH_PAT_MY_STAGE=\"pat\"\n"
    )
    result = unleash(api, {"id": 1}, "--profile", "my-stage", "whoami")
    assert result.code == 0
    assert api.calls == [("GET", "/api/admin/user", None)]


def test_missing_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    assert (
        "no base URL for profile 'x'" in run_script(SCRIPT, "whoami", "--profile=x").err
    )
    monkeypatch.setenv("UNLEASH_URL", BASE)
    result = run_script(SCRIPT, "whoami")
    assert (result.code, "no token for profile 'default'" in result.err) == (1, True)


@pytest.mark.parametrize(
    ("reply", "row"),
    [
        (
            {"user": {"id": 7, "email": "e"}, "permissions": [{"permission": "ADMIN"}]},
            "7   e               ADMIN   1",
        ),
        ({"id": 7, "accountType": "Service"}, "7                   Service  0"),
        ({"id": 7, "username": "u"}, "7   u               user    0"),
    ],
)
def test_whoami_table(api: Api, reply: object, row: str) -> None:
    assert unleash(api, reply, "whoami").out.splitlines()[-1] == row


@pytest.mark.parametrize(
    ("argv", "key", "item", "cells"),
    [
        (["projects", "list"], "projects", {"id": "p", "name": "P"}, ["p", "P"]),
        (
            ["envs", "list"],
            "environments",
            {"name": "dev", "type": "t", "enabled": True, "sortOrder": 1},
            ["dev", "t", "yes", "1"],
        ),
        (
            ["strategies", "list"],
            "strategies",
            {"name": "s", "title": "S", "deprecated": False, "description": "d"},
            ["s", "S", "no", "d"],
        ),
    ],
)
def test_lists_accept_wrapped_and_bare_replies(
    api: Api, argv: list[str], key: str, item: dict[str, object], cells: list[str]
) -> None:
    for reply in ({key: [item]}, [[item]]):
        assert unleash(api, reply, *argv).out.splitlines()[-1].split() == cells
    assert json.loads(unleash(api, {key: [item]}, *argv, "--json").out) == {key: [item]}
    assert unleash(api, {key: []}, *argv).err == "(no results)\n"


def test_flags_list(api: Api) -> None:
    flag = {"name": "f", "project": "p", "type": "release", "environments": ENVS}
    result = unleash(
        *(api, {"features": [flag]}, "flags", "list", "-p", "p", "--type", "release")
    )
    assert "dev=on, prod=off" in result.out
    assert "project=IS%3Ap&type=IS%3Arelease&limit=50" in api.calls[0][1]
    assert "query" not in api.calls[0][1]
    assert unleash(api, [[flag]], "flags", "list").code == 0


def test_flag_get(api: Api) -> None:
    flag = {"name": "f", "environments": ENVS}
    result = unleash(api, flag, "flag", "get", "f/1", "-p", "a b")
    assert "name:        f" in result.out
    assert "dev          on     2           default," in result.out
    assert api.calls[0][1] == "/api/admin/projects/a%20b/features/f/1"
    assert json.loads(unleash(api, flag, "flag", "get", "f", "--json").out) == flag


def test_flag_create(api: Api) -> None:
    result = unleash(
        *(api, {"name": "f"}, "flag", "create", "f", "--description", "d"),
        "--impression-data",
    )
    assert "created flag 'f' in project 'default' (type: release)" in result.out
    assert api.calls[0][2] == {
        "name": "f",
        "type": "release",
        "description": "d",
        "impressionData": True,
    }
    assert unleash(api, {"n": 1}, "flag", "create", "f", "--json").out == (
        '{\n  "n": 1\n}\n'
    )
    assert api.calls[1][2] == {"name": "f", "type": "release"}


def test_flag_toggle_and_archive(api: Api) -> None:
    toggle = ("flag", "toggle", "f", "-e", "dev")
    assert "f is now on in 'dev'" in unleash(api, b" ", *toggle, "--on").out
    off = unleash(api, b" ", *toggle, "--off", "--json")
    assert json.loads(off.out) == {"status": 200}
    assert "archived 'f'" in unleash(api, b"", "flag", "archive", "f").out
    assert unleash(api, b"", "flag", "archive", "f", "--json").code == 0
    stem = "/api/admin/projects/default/features/f"
    assert [c[:2] for c in api.calls] == [
        ("POST", f"{stem}/environments/dev/on"),
        ("POST", f"{stem}/environments/dev/off"),
        ("DELETE", stem),
        ("DELETE", stem),
    ]


def test_rollout_adds_or_updates(api: Api) -> None:
    rollout = ("flag", "rollout", "f", "-e", "dev", "--percent", "25")
    added = unleash(api, [[], {}], *rollout)
    assert "added flexibleRollout on f in 'dev': 25% (stickiness: default)" in added.out
    params = {"rollout": "25", "stickiness": "default", "groupId": "f"}
    assert api.calls[-1] == (
        "POST",
        STRATEGIES,
        {"name": "flexibleRollout", "parameters": params},
    )
    existing = {"strategies": [{"name": "flexibleRollout", "id": 9, "segments": [1]}]}
    updated = unleash(api, [existing, {"ok": 1}], *rollout, "--json")
    assert json.loads(updated.out) == {"ok": 1}
    assert api.calls[-1] == (
        "PUT",
        f"{STRATEGIES}/9",
        {
            "name": "flexibleRollout",
            "parameters": params,
            "constraints": [],
            "segments": [1],
        },
    )


def test_rollout_refuses_to_guess(api: Api) -> None:
    flexible = {"name": "flexibleRollout"}
    argv = ("flag", "rollout", "f", "-e", "dev", "--percent")
    many = unleash(api, [[flexible, flexible]], *argv, "5")
    assert "has 2 flexibleRollout strategies" in many.err
    assert len(api.calls) == 1
    assert "between 0 and 100" in unleash(api, [], *argv, "101").err
    assert len(api.calls) == 1


def test_flag_strategies(api: Api) -> None:
    argv = ("flag", "strategies", "f", "-e", "dev")
    item = {"id": 1, "name": "n", "parameters": {"a": "b"}}
    assert '{"a": "b"}' in unleash(api, [[item]], *argv).out
    assert unleash(api, {"strategies": [item]}, *argv).code == 0


def test_events_limit_is_client_side(api: Api) -> None:
    events = [{"id": i, "createdAt": "2026-01-02T03:04:05.678Z"} for i in range(3)]
    result = unleash(api, {"events": events}, "events", "--limit", "2")
    assert "(showing 2 of 3 events; --limit 0 for all)" in result.err
    assert "2026-01-02T03:04:05\n" in result.out
    assert api.calls[0][1] == "/api/admin/events"
    everything = unleash(api, [events], "events", "--limit", "0")
    assert everything.err == ""
    assert "--limit must be an integer" in unleash(api, [[]], "events", "--limit=x").err


def test_raw_api(api: Api) -> None:
    result = unleash(api, b"plain", "api", "post", "x", "-d", '{"a": 1}')
    assert json.loads(result.out) == {"status": 200, "raw": "plain"}
    assert api.calls == [("POST", "/x", {"a": 1})]
    assert "not valid JSON" in unleash(api, [], "api", "GET", "/x", "-d", "{").err
    assert unleash(api, {}, "api", "GET", "/x").code == 0


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (http_error(401, '{"message": "no"}'), "HTTP 401 on GET /x\nno\nHint:"),
        (http_error(500, '{"details": "why"}'), "HTTP 500 on GET /x\nwhy\n"),
        (http_error(500, '{"a": 1}'), 'HTTP 500 on GET /x\n{"a": 1}\n'),
        (http_error(500, "<html>"), "HTTP 500 on GET /x\n<html>\n"),
        (http_error(500, "[1]"), "HTTP 500 on GET /x\n[1]\n"),
        (urllib.error.URLError("down"), f"cannot reach {BASE}: down"),
    ],
)
def test_request_errors(api: Api, error: Exception, message: str) -> None:
    result = unleash(api, error, "api", "GET", "/x")
    assert (result.code, message in result.err) == (1, True)


def test_interrupt_exits_130(api: Api) -> None:
    assert unleash(api, KeyboardInterrupt(), "whoami").code == 130


def test_import_does_not_run_main() -> None:
    assert load(SCRIPT).TIMEOUT == 30


def test_object_replies_are_required_where_fields_are_read(api: Api) -> None:
    result = unleash(api, [[1]], "whoami")
    assert (result.code, "expected a JSON object from GET" in result.err) == (1, True)
