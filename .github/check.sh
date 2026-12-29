#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
uv sync --python 3.12 --locked --project .github
export UV_PROJECT="$PWD/.github"
uv run --no-sync ruff check plugins
uv run --no-sync ruff format --check plugins
uv run --no-sync ruff check --select ANN plugins
uv run --no-sync ty check plugins
uv run --no-sync coverage run --branch --source=plugins plugins/cortex/skills/helpers/set-skill-description.py --self-test
uv run --no-sync coverage report --fail-under=100
uv run --no-sync python -m compileall -q plugins
