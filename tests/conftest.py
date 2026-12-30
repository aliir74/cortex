"""Sandbox every test: throwaway HOME, clean environment, no network, no real CLIs."""

from __future__ import annotations

import os
import shutil
import socket
import sys
import tempfile
from pathlib import Path
from typing import NoReturn

import pytest

# Real programs the shell scripts may use. Anything else (curl, uv, claude, stripe...)
# is absent from PATH, so a test that reaches for a live service fails.
ALLOWED_TOOLS = [
    "awk",
    "basename",
    "bash",
    "cat",
    "date",
    "dirname",
    "env",
    "file",
    "git",
    "grep",
    "head",
    "jq",
    "mkdir",
    "mv",
    "rm",
    "sed",
    "sh",
    "sort",
    "tr",
    "wc",
]
KEPT_ENV = (
    "LANG",
    "LC_ALL",
    "COVERAGE_FILE",
    "PYTEST_CURRENT_TEST",
    "PYTHON39",
    "SHELL_TRACE_DIR",
)


@pytest.fixture(scope="session")
def tool_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Build a PATH directory that holds only the allowed programs."""
    directory = tmp_path_factory.mktemp("tools")
    for tool in ALLOWED_TOOLS:
        found = shutil.which(tool)
        assert found, f"{tool} is required to run the tests"
        (directory / tool).symlink_to(found)
    (directory / "python3").symlink_to(sys.executable)
    return directory


def refuse(*_args: object, **_kwargs: object) -> NoReturn:
    raise AssertionError("tests must not open network connections")


@pytest.fixture(autouse=True)
def home(tool_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Isolate the test and return its throwaway home directory."""
    for key in list(os.environ):
        if key not in KEPT_ENV:
            monkeypatch.delenv(key)
    directory = tmp_path / "home"
    for path in (directory, tmp_path / "work", tmp_path / "tmp", tmp_path / "bin"):
        path.mkdir()
    monkeypatch.setenv("HOME", str(directory))
    monkeypatch.setenv("TMPDIR", str(tmp_path / "tmp"))
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{tool_dir}")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    if "SHELL_TRACE_DIR" in os.environ:
        monkeypatch.setenv("BASH_ENV", str(Path(__file__).with_name("shell_trace.sh")))
    monkeypatch.setattr(tempfile, "tempdir", None)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    monkeypatch.chdir(tmp_path / "work")
    return directory


@pytest.fixture
def work(tmp_path: Path) -> Path:
    """Return the test's current directory."""
    return tmp_path / "work"


@pytest.fixture
def shim_dir(tmp_path: Path) -> Path:
    """Return the first PATH entry, where tests put fake programs."""
    return tmp_path / "bin"
