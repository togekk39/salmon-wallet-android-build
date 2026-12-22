#!/usr/bin/env bash
# Run after the original upstream gates, before compilation, in the read-only quality job.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd -P)
[[ $PWD == "$root/work/upstream" ]]
python3 -I "$root/scripts/direct_lock.py" verify
patches=(
  "$root/patches/mwa/04-seed-length.patch"
  "$root/patches/mwa/05-direct-rpc.patch"
  "$root/patches/mwa/07-direct-recovery.patch"
  "$root/patches/mwa/08-android-access.patch"
  "$root/patches/mwa/09-return-grace.patch"
  "$root/tests/mwa/seed-length-tests.patch"
  "$root/tests/mwa/android-access-tests.patch"
  "$root/tests/mwa/return-grace-tests.patch"
)
# Apply independently so consecutive patches can touch the same files.
for patch in "${patches[@]}"; do git apply --whitespace=error "$patch"; done
grid=apps/mobile/__tests__/app/onboarding-grid.test.ts
git apply --whitespace=error --include="$grid" "$root/tests/mobile/direct-contracts.patch"
pattern=$(node "$root/scripts/direct-jest.cjs")
(
  cd apps/mobile
  pnpm run typecheck
  suites=(src/security/biometric-store.test.ts src/components/LockOverlay/LockContent.test.tsx
          src/security/useBackgroundLock.test.ts src/mwa/session-open.test.ts
          __tests__/app/create-seed-copy.test.tsx __tests__/components/security-panel-change-password.test.tsx
          src/components/BackupPanel/BackupPanel.test.tsx src/mwa/MwaRoot.test.tsx
          __tests__/app/onboarding-grid.test.ts __tests__/app/app-lock.test.tsx)
  for suite in "${suites[@]}"; do test -s "$suite"; done
  pnpm exec jest --runInBand "--transformIgnorePatterns=$pattern" --runTestsByPath "${suites[@]}"
)
(
  cd packages/shared
  pnpm run typecheck
  pnpm exec vitest run src/contexts/PhraseBackupContext.test.tsx src/hooks/usePhraseBackupSheet.test.tsx
)
git apply --reverse --include="$grid" "$root/tests/mobile/direct-contracts.patch"
for ((i=${#patches[@]}-1; i>=0; i--)); do git apply --reverse "${patches[i]}"; done
python3 -I "$root/scripts/direct_lock.py" verify
