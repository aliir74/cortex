#!/usr/bin/env python3
"""mark-done.py <plan-path> <unique-substring>: tick the one matching step."""

import pathlib
import re
import sys


def main() -> None:
    plan_path = pathlib.Path(sys.argv[1])
    needle = sys.argv[2]
    lines = plan_path.read_text().split("\n")

    needle_norm = needle.replace("`", "")
    matches = [
        i
        for i, line in enumerate(lines)
        if re.match(r"^\s*-\s\[\s\]", line) and needle_norm in line.replace("`", "")
    ]

    if not matches:
        print(f"error: no unchecked step matches {needle!r}", file=sys.stderr)
        sys.exit(1)
    if len(matches) > 1:
        print(
            f"error: {len(matches)} unchecked steps match {needle!r}; be more specific",
            file=sys.stderr,
        )
        for i in matches:
            print(f"  line {i + 1}: {lines[i]}", file=sys.stderr)
        sys.exit(1)

    i = matches[0]
    lines[i] = lines[i].replace("- [ ]", "- [x]", 1)
    plan_path.write_text("\n".join(lines))
    print(f"marked: {lines[i].strip()}")


if __name__ == "__main__":
    main()
