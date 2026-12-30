#!/usr/bin/env bash
# next-task.sh <plan-path>
# Prints the next unchecked step with its enclosing task heading and Files block.
# Exit 0 if a step was printed, exit 1 if plan has no unchecked steps (complete).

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

python3 "$HERE/next-task.py" "$PLAN"
