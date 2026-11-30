#!/usr/bin/env bash
# Run a noisy command in one of the machine's heavy-job slots, keeping its output out of context.
#
# Usage: run-quiet.sh [--slots <n>] <label> <command> [args...]
#
# The command runs through slot.py next to this script, with --slots slots (default 1; 0 runs it
# without a slot, for a command that is noisy but light). Its output goes to a log file. A pass
# prints one PASS line; a failure prints the log's path and its last lines. Either way, any `slot:`
# line follows: how long the command waited for its slots, or that it grew past them.

set -u

slots=1
if [ "${1:-}" = "--slots" ]; then
  slots=${2:-}
  case "$slots" in ''|*[!0-9]*) printf 'run-quiet.sh: --slots takes a whole number\n' >&2; exit 64;; esac
  shift 2
fi

if [ "$#" -lt 2 ]; then
  printf 'Usage: %s [--slots <n>] <label> <command> [args...]\n' "$0" >&2
  exit 64
fi

label=$1
shift

script_dir=$(cd "$(dirname "$0")" && pwd)
log_file=$(mktemp "${TMPDIR:-/tmp}/claude-quiet.XXXXXX") || exit 1

if [ "$slots" -eq 0 ]; then
  "$@" >"$log_file" 2>&1
else
  python3 "$script_dir/slot.py" --slots "$slots" --label "$label" -- "$@" >"$log_file" 2>&1
fi
status=$?

line_count=$(wc -l <"$log_file" | tr -d ' ')
byte_count=$(wc -c <"$log_file" | tr -d ' ')

if [ "$status" -eq 0 ]; then
  printf 'PASS %s (%s lines, %s bytes captured)\n' "$label" "$line_count" "$byte_count"
  grep '^slot: ' "$log_file"
  rm -f "$log_file"
  exit 0
fi

tail_lines=${CLAUDE_QUIET_TAIL_LINES:-80}
line_chars=${CLAUDE_QUIET_LINE_CHARS:-1000}

printf 'FAIL %s (exit %s; %s lines, %s bytes). Full log: %s\n' \
  "$label" "$status" "$line_count" "$byte_count" "$log_file" >&2
printf 'Last %s lines, capped at %s characters each:\n' "$tail_lines" "$line_chars" >&2
tail -n "$tail_lines" "$log_file" | awk -v max="$line_chars" '{ print substr($0, 1, max) }' >&2
if ! tail -n "$tail_lines" "$log_file" | grep -q '^slot: '; then
  grep '^slot: ' "$log_file" >&2
fi

exit "$status"
