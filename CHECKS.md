# Repository checks

Run `bash .github/check.sh` from anywhere in the repository. CI runs the same command on pull requests and on pushes to main.

You need `uv`, `git`, `jq`, `file` and bash 4.1 or newer (macOS ships 3.2; use Homebrew's). Everything else is locked in `.github/uv.lock`. The checks run on Python 3.12. uv installs Python 3.9 if it is missing.

## What must pass

| Check | Scope | Rule |
| --- | --- | --- |
| Suppressions | All scripts | No `noqa`, `type: ignore`, `pragma: no cover` or `shellcheck disable` |
| Ruff lint and format | All Python, with or without `.py`, and Python blocks in the plugin's markdown | Annotations required on every function, `Any` not allowed as a parameter or return type |
| ty | All Python | Warnings fail; generics need type arguments |
| ShellCheck | All shell scripts | No findings |
| Python coverage | Every Python script in `plugins/` | 100% lines and branches, no excluded lines |
| Shell coverage | Every shell script in `plugins/` | Tests run 100% of commands |
| Package | The files git ships, archived and unpacked elsewhere | Versions agree, hook and script references resolve, skill frontmatter is valid YAML, scripts are executable, every Python script loads on Python 3.9 |

The checks find scripts by extension or shebang, including interpreters with arguments. The gate compares the shipped Python inventory with coverage data and fails if a file is absent.

Lint and types target Python 3.9 because the plugin runs on the user's own `python3`, and the README documents 3.9 as the floor.

## Tests

Tests are offline. Each one gets an empty home directory, a clean environment, blocked sockets, and a `PATH` with only basic tools. Put a fake program in `shim_dir` when a script needs `curl`, `uv` or another CLI.

## Limits

- The hook tests check individual decisions. They do not establish that a compound command is safe.

- Shell coverage counts commands, not branches. No tool here measures shell branches.
- A shell command counts as run when its name was logged within its statement's lines. Two uses of one command in a statement, or a name held in a variable, can hide a gap.
- Tests run the scripts on Python 3.12. On 3.9 they are type checked and loaded, not tested.
- ty has no type coverage metric. JSON from APIs is typed `dict[str, Any]`, so its values are unchecked.
- `strip-heredocs.awk` and the JavaScript inside HTML templates are not linted or measured. The hook tests exercise the awk filter. Only the installers' text edits are tested for the templates.
- API replies are canned, so a change in a live service will not fail these checks.
