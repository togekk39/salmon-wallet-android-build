#!/usr/bin/env bash
# Only the acceptance worktree receives test contracts. No APK is built here.
set -euo pipefail
cd work/upstream
python3 -I ../../scripts/direct_lock.py verify
apply_tests() {
  local file=$1
  git apply --numstat "$file" | awk -F '\t' '$3 !~ /\.test\.tsx?$/ {exit 1}'
  git apply --whitespace=error "$file"
}
apply_tests ../../tests/direct/upstream-unit.patch
case "$1" in
  mobile)
    for name in seed-length android-access return-grace; do
      apply_tests "../../tests/mwa/$name-tests.patch"
    done
    # The new 12/24-word suite already supplies the parameterized router.
    grep -Fq 'useLocalSearchParams: () => ({ wordCount: mockWordCount })' apps/mobile/__tests__/app/create-seed-copy.test.tsx
    git apply --whitespace=error --exclude='apps/mobile/__tests__/app/create-seed-copy.test.tsx' ../../tests/mobile/direct-contracts.patch
    apply_tests ../../tests/mobile/fork-lifecycle.patch
    test ! -e apps/mobile/src/settings/RpcSettings.test.tsx
    cp ../../tests/mobile/RpcSettings.test.tsx apps/mobile/src/settings/
    ;;
  shared)
    apply_tests ../../tests/shared/direct-contracts.patch
    apply_tests ../../tests/shared/bitcoin-live.patch
    git apply --include='packages/shared/*' --whitespace=error ../../tests/mwa/android-access-tests.patch
    test -s packages/shared/src/contexts/PhraseBackupContext.test.tsx
    for name in offline.test-utils.ts EndpointPolicy.test.ts; do
      test ! -e "packages/shared/src/direct/$name"
      cp "../../tests/shared/$name" packages/shared/src/direct/
    done
    test ! -e packages/shared/src/hooks/recipient.test.tsx
    cp ../../tests/chain/recipient.test.tsx packages/shared/src/hooks/
    ;;
  *) exit 2 ;;
esac
git diff --exit-code -- packages/shared/vitest.config.ts apps/mobile/jest.config.js
git diff --name-only | awk '!/\.test\.tsx?$/ {exit 1}'
