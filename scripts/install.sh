#!/usr/bin/env bash
set -euo pipefail
export PATH="$PWD/work/pnpm/bin:$PATH" CI=true
[[ $(node --version) == "v$(cat work/upstream/.nvmrc)" && $(pnpm --version) == "$(jq -r .pnpm config/toolchain.json)" ]]
cd work/upstream
pnpm install --frozen-lockfile
git diff --exit-code HEAD -- pnpm-lock.yaml pnpm-workspace.yaml
