#!/usr/bin/env python3
"""next-task.py <plan-path>: print the next unchecked step with its task and files."""

from __future__ import annotations

import pathlib
import re
import sys


def main() -> None:
    lines = pathlib.Path(sys.argv[1]).read_text().split("\n")

    task_heading = None
    files_block: list[str] = []
    in_files = False

    for line in lines:
        if re.match(r"^###\s+Task\s+", line):
            task_heading = line.strip()
            files_block = []
            in_files = False
            continue
        if line.strip().startswith("**Files:**"):
            in_files = True
            files_block = [line.rstrip()]
            continue
        if in_files:
            if line.startswith("- ") and not re.match(r"^\s*-\s\[", line):
                files_block.append(line.rstrip())
            else:
                in_files = False
        if re.match(r"^\s*-\s\[\s\]", line):
            print("TASK:", task_heading or "(unknown)")
            print("FILES:")
            for f in files_block:
                print(" ", f)
            print("STEP:", line.strip())
            return

    # no unchecked
    sys.exit(1)


if __name__ == "__main__":
    main()
