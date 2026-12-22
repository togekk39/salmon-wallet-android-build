#!/usr/bin/env bash
# Run from a fresh recipe checkout. Never accept a repository or floating ref.
set -euo pipefail
sha=${1:?expected a full upstream SHA}
[[ $sha =~ ^[0-9a-f]{40}$ && ! -e work/upstream ]]
mkdir -p work/upstream work/pnpm
git init -q work/upstream
if [[ -n ${FORK_SOURCE:-} ]]; then
  [[ $sha == "$PIN" ]]
  python3 -I scripts/fork_input.py
else
git -C work/upstream fetch --no-tags --depth=1 https://github.com/Salmon-HQ/salmon-wallet-frontend.git "$sha"
git -C work/upstream checkout --detach FETCH_HEAD
[[ $(git -C work/upstream rev-parse HEAD) == "$sha" ]]
fi
cmp LICENSE work/upstream/LICENSE
cmp NOTICE work/upstream/NOTICE
if [[ -e work/upstream/apps/mobile/android || -e work/upstream/apps/mobile/app.config.js ||
      -e work/upstream/apps/mobile/app.config.ts ]]; then
  echo "Native project or Expo config changed. Review build method first." >&2
  exit 1
fi
node_version=$(cat work/upstream/.nvmrc)
pnpm=$(jq -er .build.base.pnpm work/upstream/apps/mobile/eas.json)
[[ "$node_version" == "$(jq -er .node config/toolchain.json)" &&
   "$node_version" == "$(jq -er .build.base.node work/upstream/apps/mobile/eas.json)" &&
   "$pnpm" == "$(jq -er .pnpm config/toolchain.json)" &&
   "pnpm@$pnpm" == "$(jq -er .packageManager work/upstream/package.json)" ]] || {
  echo "Node or pnpm changed. Review and refresh config/toolchain.json." >&2; exit 1;
}
curl --proto '=https' -fsS --retry 3 --max-time 120 \
  "https://registry.npmjs.org/pnpm/-/pnpm-$pnpm.tgz" -o work/pnpm.tgz
[[ $(openssl dgst -sha512 -binary work/pnpm.tgz | openssl base64 -A) == "$(jq -er .pnpmSha512 config/toolchain.json)" ]]
tar -xzf work/pnpm.tgz -C work/pnpm --strip-components=1
ln -s pnpm.cjs work/pnpm/bin/pnpm
if [[ -n ${GITHUB_PATH:-} ]]; then echo "$PWD/work/pnpm/bin" >> "$GITHUB_PATH"; fi
