#!/usr/bin/env bash
# Linux x86_64. Digests from each pinned GitHub release's assets[].digest.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
mkdir -p work/tools
scratch=$(mktemp -d "$PWD/work/tools/checks.XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT

fetch_binary() {
  local name=$1 asset=$2 digest=$3 member=$4 archive="$scratch/$1.tar.gz"
  curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
    --retry 3 --connect-timeout 15 --max-time 120 "https://github.com/$asset" -o "$archive"
  printf '%s  %s\n' "$digest" "$archive" | sha256sum --check
  tar -xOzf "$archive" "$member" > "$scratch/$name"
  chmod 700 "$scratch/$name"
}

fetch_binary actionlint rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_linux_amd64.tar.gz \
  8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8 actionlint
fetch_binary shellcheck koalaman/shellcheck/releases/download/v0.12.0/shellcheck-v0.12.0.linux.x86_64.tar.gz \
  11b3672390576d2dc9d7172d52d51a90f917100b07e0f840a1a96bcc6bc9294e shellcheck-v0.12.0/shellcheck
fetch_binary gitleaks gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_linux_x64.tar.gz \
  551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb gitleaks

# Scan the current recipe tree including new files. Leave out ignored local
# credentials, SDKs, build products and the separate upstream checkout.
mkdir "$scratch/recipe"
git ls-files -z --cached --others --exclude-standard |
  tar --create --no-recursion --null --files-from=- |
  tar --extract --directory "$scratch/recipe"
"$scratch/gitleaks" dir --no-banner --redact=100 --ignore-gitleaks-allow "$scratch/recipe"
"$scratch/actionlint" -shellcheck "$scratch/shellcheck"
find "$scratch/recipe" -type f -name '*.sh' -exec "$scratch/shellcheck" -- {} +
