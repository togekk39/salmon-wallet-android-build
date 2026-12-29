#!/usr/bin/env bash
# Only the acceptance worktree receives test contracts. No APK is built here.
set -euo pipefail
cd work/upstream
python3 -I ../../scripts/direct_lock.py verify
apply_tests() {
  local file=$1
  git apply --numstat "$file" | awk -F '\t' '$3 !~ /\.test\.tsx?$/ {exit 1}'
  if [[ $file == ../../tests/direct/upstream-unit.patch && -f packages/shared/src/core/mwa-sign.test.ts ]]; then
    # Upstream moved the signing suite from utils to core. Require the same assertions on both layouts.
    sed 's|packages/shared/src/utils/mwa-sign\.test\.ts|packages/shared/src/core/mwa-sign.test.ts|g' "$file" |
      git apply --whitespace=error -
  else
    git apply --whitespace=error "$file"
  fi
}
apply_tests ../../tests/direct/upstream-unit.patch
if [[ $1 == mobile || $1 == providers ]]; then
  for name in seed-length android-access return-grace; do
    apply_tests "../../tests/mwa/$name-tests.patch"
  done
fi
case "$1" in
  providers)
    git apply --whitespace=error --include='apps/mobile/__tests__/app/onboarding-grid.test.ts' ../../tests/mobile/direct-contracts.patch
    ;;
  mobile)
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
