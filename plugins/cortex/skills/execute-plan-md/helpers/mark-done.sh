#!/usr/bin/env bash
# mark-done.sh <plan-path> "<unique-substring>"
# Flips the matching `- [ ]` line to `- [x]`. Errors on 0 or multiple matches.

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ $# -ne 2 ]]; then
  echo "usage: $0 <plan-path> <unique-substring>" >&2
  exit 2
fi

PLAN="$1"
NEEDLE="$2"

python3 "$HERE/mark-done.py" "$PLAN" "$NEEDLE"
