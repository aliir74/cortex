#!/usr/bin/env python3
"""Group a diarized Scribe reply (JSON on stdin) into timestamped speaker turns."""

from __future__ import annotations

import json
import sys
from typing import TypedDict


class Turn(TypedDict):
    """Consecutive words by one speaker."""

    spk: str | None
    start: float | None
    text: str


def fmt(s: float | None) -> str:
    return "??:??" if s is None else f"{int(s // 60):02d}:{int(s % 60):02d}"


def main() -> None:
    d = json.load(sys.stdin)
    words = d.get("words", [])
    if not words:
        print(d.get("text", ""))
        return
    turns: list[Turn] = []
    for w in words:
        text = w.get("text", "")
        if w.get("type") == "spacing":
            if turns:
                turns[-1]["text"] += text
            continue
        spk = w.get("speaker_id")
        if not turns or spk != turns[-1]["spk"]:
            turns.append({"spk": spk, "start": w.get("start"), "text": text})
        else:
            turns[-1]["text"] += text
    print(
        "\n\n".join(
            f"[{fmt(t['start'])}] {t['spk']}: {t['text'].strip()}" for t in turns
        )
    )


if __name__ == "__main__":
    main()
