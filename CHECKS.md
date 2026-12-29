# Repository checks

Use uv and Python 3.12. Run `bash .github/check.sh` from the repository root. The same command runs on pull requests and pushes to main.

Lint, format, verify Python annotations and static types, test with a 100% line and branch floor, then compile the Python helpers. The checks environment lives in .github.
