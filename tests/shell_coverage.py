"""Fail unless the tests ran every command in every shipped shell script.

usage: shell_coverage.py <trace-dir> <script>...

shell_trace.sh logs each command with its file and line. This parses the scripts,
lists every command, and reports the ones no test reached. It measures commands,
not branches: a test that only ever takes one side of an `if` without an `else`
still counts as covered.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

import tree_sitter_bash
from tree_sitter import Language, Parser

if TYPE_CHECKING:
    from collections.abc import Iterator

    from tree_sitter import Node

TRACE = re.compile(r"^\++\|([^|]+)\|(\d+)\|(\S*)")
COMMANDS = {"command", "test_command", "variable_assignment"}


class Command(NamedTuple):
    """A command, the lines of the statement around it, and how a trace shows it."""

    line: int
    first: int
    last: int
    word: str  # empty when the name is only known at run time


def first_word(node: Node) -> str:
    """Return the literal start of a traced command, or an empty string."""
    text = (node.text or b"").decode()
    if node.type == "test_command":
        return "[[" if text.startswith("[[") else "'['"  # as xtrace quotes it
    if node.type == "variable_assignment":
        return text.split("=", 1)[0] + "="
    name = node.child_by_field_name("name")
    word = (name.text or b"").decode() if name else ""
    return word if re.fullmatch(r"[\w./-]+", word) else ""


def commands(node: Node, outer: Node | None = None) -> Iterator[Command]:
    """List every command.

    Bash reports a nested command on its statement's lines, or past the end of them:
    it can count a multi-line string inside `$(...)` twice.
    """
    if node.type in COMMANDS:
        nested, outer = outer is not None, outer or node
        first, last = outer.start_point.row + 1, outer.end_point.row + 1
        drift = last - first if nested else 0
        yield Command(node.start_point.row + 1, first, last + drift, first_word(node))
    # `VAR=x cmd` is one command, so do not count its assignments again.
    prefix = node.type == "command"
    for child in node.children:
        if not (prefix and child.type == "variable_assignment"):
            yield from commands(child, outer)


def main(trace_dir: str, scripts: list[str]) -> int:
    ran: dict[Path, set[tuple[int, str]]] = {}
    for trace in Path(trace_dir).glob("*.trace"):
        for line in trace.read_text(errors="replace").splitlines():
            if m := TRACE.match(line):
                ran.setdefault(Path(m[1]).resolve(), set()).add((int(m[2]), m[3]))

    parser = Parser(Language(tree_sitter_bash.language()))
    total = missed = 0
    for script in scripts:
        path = Path(script)
        tree = parser.parse(path.read_bytes())
        if tree.root_node.has_error:
            print(f"{script}: cannot be parsed")
            return 1
        seen = ran.get(path.resolve(), set())
        found = list(commands(tree.root_node))
        gaps = [
            c.line
            for c in found
            if not any(
                c.first <= line <= c.last and word.startswith(c.word)
                for line, word in seen
            )
        ]
        total += len(found)
        missed += len(gaps)
        print(f"{script}: {len(found) - len(gaps)}/{len(found)} commands", *gaps)
    print(f"TOTAL {total - missed}/{total} shell commands ran")
    return 1 if missed or not total else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2:]))
