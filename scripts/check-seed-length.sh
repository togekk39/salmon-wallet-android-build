#!/usr/bin/env bash
# Run in the installed upstream checkout. The caller keeps output in its private test logs.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd -P)
git diff --quiet HEAD --
patches=("$root/patches/mwa/04-seed-length.patch" "$root/tests/mwa/seed-length-tests.patch")
git apply --whitespace=error "${patches[@]}"
restore_patches() { git apply --reverse "${patches[@]}"; }
trap restore_patches EXIT
(
  cd apps/mobile
  pnpm run typecheck
  pnpm exec eslint --max-warnings 0 'app/(auth)/seed-warning.tsx' 'app/(auth)/create.tsx' \
    __tests__/app/create-seed-copy.test.tsx
  pnpm run test --runInBand --runTestsByPath \
    __tests__/app/create-seed-copy.test.tsx __tests__/app/onboarding-grid.test.ts \
    src/components/SeedPhrase/SeedWordGrid.test.tsx src/components/SeedPhrase/SeedPhraseEntry.test.tsx
)
restore_patches
trap - EXIT
git diff --quiet HEAD --
