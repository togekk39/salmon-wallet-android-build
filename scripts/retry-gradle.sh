#!/usr/bin/env bash
# Repeat the same pinned Gradle task on transient Maven errors only.
# Never skip a task, accept a different artifact or change the repository list.
set -euo pipefail
umask 077
log=$(mktemp "${RUNNER_TEMP:-/tmp}/salmon-gradle.XXXXXXXX")
trap 'rm -f -- "$log"' EXIT
for delay in 0 45 120 240; do
  if (( delay )); then
    printf 'Gradle repository unavailable. Waiting %s seconds before retry.\n' "$delay" >&2
    sleep "$delay"
  fi
  if "$@" 2>&1 | tee "$log"; then
    exit 0
  fi
  if ! grep -Eq 'Received status code (429|502|503|504)( |$)|could not resolve plugin artifact .org\.gradle\.toolchains\.foojay-resolver-convention:|Could not (GET|HEAD) .* (Read timed out|Connection reset)' "$log"; then
    exit 1
  fi
done
echo 'Gradle repository retry limit reached' >&2
exit 1
