#!/usr/bin/env bash
# The one local and CI entry point. See CHECKS.md.
set -euo pipefail
cd "$(dirname "$0")/.."
config=.github/pyproject.toml

uv sync --quiet --python 3.12 --locked --project .github
uv python find --quiet --no-project 3.9 > /dev/null || uv python install --quiet 3.9
PYTHON39="$(uv python find --no-project 3.9)"
export PYTHON39 PYTHONDONTWRITEBYTECODE=1
export PATH="$PWD/.github/.venv/bin:$PATH"

# Owned scripts, found by extension or shebang so that new ones cannot be missed.
python=() bare=() shell=()
while IFS= read -r file; do
  [[ -f "$file" ]] || continue
  first=""
  IFS= read -r first < "$file" || true
  case "$file" in
    *.md) ;;
    *.py) python+=("$file") ;;
    *.sh) shell+=("$file") ;;
    *) case "$first" in
         '#!'*python*) python+=("$file") bare+=("$file") ;;
         '#!'*sh) shell+=("$file") ;;
       esac ;;
  esac
done < <(git ls-files --cached --others --exclude-standard)
shipped=()
for file in "${shell[@]}"; do
  if [[ "$file" == plugins/* ]]; then shipped+=("$file"); fi
done
echo "checking ${#python[@]} Python and ${#shell[@]} shell scripts"

if grep -nE '#.*(noqa|(type|ty|pyright): *ignore|pragma: *no|shellcheck disable)' \
  "${python[@]}" "${shell[@]}" | grep -v '^\.github/check\.sh:'; then
  echo "suppression comments are not allowed" >&2
  exit 1
fi

ruff check --config "$config" --no-cache plugins tests "${bare[@]}"
ruff format --config "$config" --no-cache --check plugins tests "${bare[@]}"
shellcheck --shell=bash "${shell[@]}"
ty check --config-file .github/ty.toml --python .github/.venv --error-on-warning \
  --no-progress "${python[@]}"

scratch="$(mktemp -d)"
trap 'rm -rf "$scratch"' EXIT
export COVERAGE_FILE="$scratch/coverage" SHELL_TRACE_DIR="$scratch/trace"
mkdir "$SHELL_TRACE_DIR"
pytest -c "$config" --rootdir . -n 4 --cov --cov-config "$config" --cov-report term-missing
python tests/shell_coverage.py "$SHELL_TRACE_DIR" "${shipped[@]}"
