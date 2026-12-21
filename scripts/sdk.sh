#!/usr/bin/env bash
set -euo pipefail
# On hosted runners Android SDK licences have been accepted by the image provider.
: "${ANDROID_HOME:?Set ANDROID_HOME}"
packages=("platforms;android-37.0" "build-tools;37.0.0")
if [[ ${1:-} == build ]]; then
  packages+=("ndk;27.1.12297006" "cmake;3.22.1" "cmake;3.30.5")
fi
missing=()
for part in "${packages[@]}"; do
  if [[ ! -s $ANDROID_HOME/${part/;/\/}/source.properties ]]; then missing+=("$part"); fi
done
if (( ${#missing[@]} )); then
  "$ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager" "${missing[@]}"
fi
test -x "$ANDROID_HOME/build-tools/37.0.0/apksigner"
