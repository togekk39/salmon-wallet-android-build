#!/usr/bin/env bash
# Run before app patches. For Direct builds the only allowed source delta is the exact reviewed lock overlay.
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")/.." && pwd -P)
mkdir -p "$root/work"
logs=$(mktemp -d "$root/work/checks.XXXXXXXX")
cd "${1:?pass the unmodified upstream directory}"
if [[ -e apps/mobile/android || -e apps/mobile/ios || ! -d node_modules ||
      $PWD != "$root/work/upstream" ]] || ! python3 -I "$root/scripts/direct_lock.py" verify; then
  echo "Expected the exact audited dependency input before prebuild." >&2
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
  if [[ $name == mobile-coverage ]]; then
    python3 -I "$root/scripts/coverage-summary.py" "$logs/$name.log"
  fi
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
  extra=()
  if [[ $pkg == mobile && (${CHANNEL:-} == pr || (${CHANNEL:-} == mwa-test && ${MWA_AUTOMATIC:-} == true && ${CODE:-0} -ge 7)) ]]; then
    pattern=$(node "$root/scripts/direct-jest.cjs")
    extra=("--transformIgnorePatterns=$pattern")
  fi
  check "$pkg-coverage" pnpm --filter "@salmon/$pkg" --fail-if-no-match run test:coverage --maxWorkers=2 "${extra[@]}"
done
check tracked-files python3 -I "$root/scripts/direct_lock.py" verify
# In fork mode the complete modified mobile and shared suites run separately.
if [[ ${FORK_ORIGINAL:-} == true && -n ${FORK_SOURCE:-} ]]; then exit "$failed"; fi
# Keep the original coverage gates on the pinned installation input. Test the
# MWA-specific UI against that same revision in the isolated quality job.
if [[ $failed == 0 && (${CHANNEL:-} == mwa-test || ${CHANNEL:-} == pr) ]]; then
  check mwa-phrase-length "$root/scripts/check-seed-length.sh"
fi
if [[ $failed == 0 && (${CHANNEL:-} == pr || (${CHANNEL:-} == mwa-test && ${MWA_AUTOMATIC:-} == true && ${CODE:-0} -ge 9)) ]]; then
  check android-access "$root/scripts/check-android-access.sh"
fi
exit "$failed"
