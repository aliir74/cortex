#!/usr/bin/env python3
"""set-status-done.py <plan-path>: flip a markdown plan's Status line to done."""

import pathlib
import re
import sys


def main() -> None:
    p = pathlib.Path(sys.argv[1])
    text = p.read_text()
    new = re.sub(
        r"^\*\*Status:\*\*\s*(planning|in_progress)\b",
        "**Status:** done",
        text,
        count=1,
        flags=re.MULTILINE,
    )
    p.write_text(new)


if __name__ == "__main__":
    main()
