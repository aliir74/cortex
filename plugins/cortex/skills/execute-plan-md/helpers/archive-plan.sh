#!/usr/bin/env bash
# archive-plan.sh <plan-path>
# Flips Status to `done` and moves the plan to <parent>/done/. Prints new absolute path.

set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ $# -ne 1 ]]; then
  echo "usage: $0 <plan-path>" >&2
  exit 2
fi

PLAN="$1"
if [[ ! -f "$PLAN" ]]; then
  echo "error: plan not found: $PLAN" >&2
  exit 2
fi

# Flip Status line
python3 "$HERE/set-status-done.py" "$PLAN"

PARENT="$(dirname "$PLAN")"
DONE_DIR="$PARENT/done"
mkdir -p "$DONE_DIR"

BASE="$(basename "$PLAN")"
DEST="$DONE_DIR/$BASE"
mv "$PLAN" "$DEST"

# absolute path
cd "$DONE_DIR"
echo "$(pwd)/$BASE"
