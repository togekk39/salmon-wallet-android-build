#!/usr/bin/env bash
# Uses public files only. The code arguments are version counters, not credentials.
set -euo pipefail
umask 077
[[ $# == 5 && -d $1 && -f $2 && -f $3 ]] || { echo "Usage: $0 PhoneSigner-dir state.json archive.zip signedCode installedCode" >&2; exit 2; }
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
(
  cd "$1/build"
  sha256sum -c - <<'SUM'
dfb7bae2f404cfe0b72b4d23944698cb716b7665171812a0a4d0f5926c0fac79  android-json.jar
562cd0a88890960d2ece48e116c61f12872222f1dcc306890799382bc019b201  lib/apksig.jar
0f1ae1e90adbdf1804f53c5bd3b5e43085ae367c0bd82f1035911a810d9e796d  lib/bc.jar
SUM
)
cp="$1/build/android-json.jar:$1/build/lib/apksig.jar:$1/build/lib/bc.jar"
javac -proc:none -encoding UTF-8 -cp "$cp" -d "$tmp" "$1"/src/tw/local/salmon/{BundleCheck,Signer,ApkPolicy,Records}.java "$(dirname "$0")"/VerifyArchive.java
java -Xmx256m -cp "$cp:$tmp" tw.local.salmon.VerifyArchive "$2" "$3" "$tmp/input.apk" "$4" "$5"
