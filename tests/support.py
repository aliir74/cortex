"""Shared helpers: load, run and fake the plugin's scripts without a network."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import runpy
import subprocess
import sys
from importlib.machinery import SourceFileLoader
from pathlib import Path
from typing import TYPE_CHECKING
from unittest import mock

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "cortex"
SKILLS = PLUGIN / "skills"
HOOKS = PLUGIN / "hooks"


class Result:
    """What a command line run produced."""

    def __init__(self, code: int, out: str, err: str) -> None:
        self.code = code
        self.out = out
        self.err = err


def load(relative: str) -> ModuleType:
    """Import a skill script in place, whatever its file name looks like."""
    path = SKILLS / relative
    name = "skill_" + "".join(c if c.isalnum() else "_" for c in relative)
    loader = SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    loader.exec_module(module)
    return module


def invoke(func: Callable[[], object], *argv: str, stdin: str = "") -> Result:
    """Call a main() with argv and stdin, turning SystemExit into an exit code."""
    out, err = io.StringIO(), io.StringIO()
    value: object = None
    with (
        mock.patch.object(sys, "argv", ["prog", *argv]),
        mock.patch.object(sys, "stdin", io.StringIO(stdin)),
        contextlib.redirect_stdout(out),
        contextlib.redirect_stderr(err),
    ):
        try:
            value = func()
        except SystemExit as exc:
            value = exc.code
            if isinstance(value, str):
                print(value, file=sys.stderr)
                value = 1
    code = value if isinstance(value, int) else 0
    return Result(code, out.getvalue(), err.getvalue())


def run_script(relative: str, *argv: str, stdin: str = "") -> Result:
    """Execute a script as __main__ in this process, so coverage sees it."""
    path = str(SKILLS / relative)
    return invoke(lambda: runpy.run_path(path, run_name="__main__"), *argv, stdin=stdin)


def run_shell(
    script: Path,
    *argv: str,
    stdin: str = "",
    env: dict[str, str] | None = None,
    cwd: Path | None = None,
) -> Result:
    """Run a shell script under the sandboxed environment."""
    done = subprocess.run(
        ["bash", str(script), *argv],
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
        env=env,
        cwd=cwd,
        timeout=30,
    )
    return Result(done.returncode, done.stdout, done.stderr)


class FakeResponse(io.BytesIO):
    """The part of an HTTP response the scripts use."""

    def __init__(self, body: bytes = b"", status: int = 200) -> None:
        super().__init__(body)
        self.status = status


class FakeRun:
    """Stand-in for subprocess.run that records commands and replays results."""

    def __init__(
        self, handler: Callable[[Sequence[str]], tuple[int, str, str]]
    ) -> None:
        self.handler = handler
        self.calls: list[list[str]] = []
        self.kwargs: list[dict[str, object]] = []

    def __call__(
        self, cmd: Sequence[str], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        self.calls.append(list(cmd))
        self.kwargs.append(kwargs)
        code, out, err = self.handler(cmd)
        if code and kwargs.get("check"):
            raise subprocess.CalledProcessError(code, list(cmd), out, err)
        return subprocess.CompletedProcess(list(cmd), code, out, err)
