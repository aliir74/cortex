# Sourced through BASH_ENV: log every command that a tested script runs.
exec 9>>"$SHELL_TRACE_DIR/$$.trace"
BASH_XTRACEFD=9
PS4='+|${BASH_SOURCE}|${LINENO}|'
set -x
