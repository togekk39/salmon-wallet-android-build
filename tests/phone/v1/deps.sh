#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p build/lib
get() {
  if [[ ! -f build/lib/$1.jar ]]; then
    curl --proto '=https' --proto-redir '=https' -fLsS --retry 3 "$2" -o "build/lib/$1.jar"
  fi
  printf '%s  %s\n' "$3" "build/lib/$1.jar" | sha256sum -c -
}
get apksig 'https://dl.google.com/dl/android/maven2/com/android/tools/build/apksig/9.2.1/apksig-9.2.1.jar' 562cd0a88890960d2ece48e116c61f12872222f1dcc306890799382bc019b201
get bc 'https://repo.maven.apache.org/maven2/org/bouncycastle/bcprov-jdk15to18/1.87/bcprov-jdk15to18-1.87.jar' 0f1ae1e90adbdf1804f53c5bd3b5e43085ae367c0bd82f1035911a810d9e796d

get android-json 'https://repo.maven.apache.org/maven2/com/vaadin/external/google/android-json/0.0.20131108.vaadin1/android-json-0.0.20131108.vaadin1.jar' dfb7bae2f404cfe0b72b4d23944698cb716b7665171812a0a4d0f5926c0fac79
cp build/lib/android-json.jar build/android-json.jar
