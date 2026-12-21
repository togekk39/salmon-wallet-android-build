#!/usr/bin/env bash
# Run on the unmodified, frozen workspace, before applying community patches.
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")/.." && pwd -P)
mkdir -p "$root/work"
logs=$(mktemp -d "$root/work/checks.XXXXXXXX")
cd "${1:?pass the unmodified upstream directory}"
if [[ -e apps/mobile/android || -e apps/mobile/ios || ! -d node_modules ]] ||
    ! git diff --quiet HEAD --; then
  echo "Expected an installed, clean upstream checkout before prebuild." >&2
  exit 1
fi
export CI=true NODE_USE_ENV_PROXY=1
unset BACKEND_INDEX
echo "Private check logs: $logs"
failed=0
check() {
  local name=$1 status=0
  shift
  echo "Checking $name"
  # Tests can print wallet fixtures on failure. Never echo their raw output or
  # attach it to build artifacts. Only emit fixed check names and exit codes.
  "$@" > "$logs/$name.log" 2>&1 || status=$?
  if (( status )); then
    echo "FAIL $name (exit $status)" >&2
    failed=1
  else
    echo "PASS $name"
  fi
}
check fingerprint pnpm check:fingerprint
check fixtures node --test --test-concurrency=2 scripts/check-{no-secrets,hidden-unicode,contracts,architecture,backend-routes,e2e-selectors}.test.mjs
for rule in no-secrets hidden-unicode single-kit contracts architecture backend-routes e2e-selectors audit; do
  check "$rule" pnpm "check:$rule"
done
check security pnpm test:security --maxWorkers=2
for pkg in mobile shared ui; do
  for task in typecheck lint; do
    check "$pkg-$task" pnpm --filter "@salmon/$pkg" --fail-if-no-match run "$task"
  done
  check "$pkg-coverage" pnpm --filter "@salmon/$pkg" --fail-if-no-match run test:coverage --maxWorkers=2
done
check tracked-files git diff --exit-code HEAD --
# Keep the original coverage gates on the clean pinned tree. Test the
# MWA-specific UI against that same revision in the isolated quality job.
if [[ $failed == 0 && (${CHANNEL:-} == mwa-test || ${CHANNEL:-} == pr) ]]; then
  check mwa-phrase-length "$root/scripts/check-seed-length.sh"
fi
exit "$failed"
