#!/usr/bin/env bash
# Run in the installed upstream checkout. The caller keeps output in its private test logs.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd -P)
[[ $PWD == "$root/work/upstream" ]]
python3 -I "$root/scripts/direct_lock.py" verify
patches=("$root/patches/mwa/04-seed-length.patch" "$root/tests/mwa/seed-length-tests.patch")
git apply --whitespace=error "${patches[@]}"
restore_patches() {
  git apply --reverse "${patches[@]}"
  python3 -I "$root/scripts/direct_lock.py" verify
}
trap restore_patches EXIT
extra=()
if [[ (${CHANNEL:-} == pr || (${CHANNEL:-} == mwa-test && ${MWA_AUTOMATIC:-} == true && ${CODE:-0} -ge 7)) ]]; then
  pattern=$(node "$root/scripts/direct-jest.cjs")
  extra=("--transformIgnorePatterns=$pattern")
fi
(
  cd apps/mobile
  pnpm run typecheck
  pnpm exec eslint --max-warnings 0 'app/(auth)/seed-warning.tsx' 'app/(auth)/create.tsx' \
    __tests__/app/create-seed-copy.test.tsx
  suites=(__tests__/app/create-seed-copy.test.tsx __tests__/app/onboarding-grid.test.ts
          src/components/SeedWordGrid/SeedWordGrid.test.tsx src/components/SeedPhraseEntry/SeedPhraseEntry.test.tsx)
  for suite in "${suites[@]}"; do test -s "$suite"; done
  pnpm exec jest --runInBand "${extra[@]}" --runTestsByPath "${suites[@]}"
)
restore_patches
trap - EXIT
[[ $PWD == "$root/work/upstream" ]]
python3 -I "$root/scripts/direct_lock.py" verify
