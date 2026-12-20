#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd -P)
tools="$root/config/toolchain.json"
out="$root/work/output"
pkg=$(jq -r .applicationId "$root/config/upstream.json")
cd apps/mobile/android
wrapper=gradle/wrapper
printf '%s  %s\n' "$(jq -r .wrapperSha256 "$tools")" "$wrapper/gradle-wrapper.jar" | sha256sum -c -
grep -Fxq "distributionUrl=https\\://services.gradle.org/distributions/gradle-$(jq -r .gradle "$tools")-bin.zip" "$wrapper/gradle-wrapper.properties"
grep -Fq "applicationId '$pkg'" app/build.gradle
grep -Fq 'signingConfig null' app/build.gradle
grep -Fq 'android:name="expo.modules.updates.ENABLED" android:value="false"' app/src/main/AndroidManifest.xml
java_version=$(javac -version | awk '{print $2}')
[[ $java_version == "$(jq -r .java "$tools")".* ]]
# Same heap as the upstream Android post-install hook. Keep all four template ABIs.
gradle=(./gradlew --no-daemon --max-workers=2 '-Dorg.gradle.jvmargs=-Xmx4g -XX:MaxMetaspaceSize=1g')
"${gradle[@]}" :app:assembleRelease --dry-run
"${gradle[@]}" :app:assembleRelease
mapfile -t apks < <(find app/build/outputs/apk -type f -name '*-release-unsigned.apk')
[[ ${#apks[@]} == 1 ]]
mkdir -p "$out"
"$ANDROID_HOME/build-tools/$(jq -r .buildTools "$tools")/zipalign" -P 16 -f 4 "${apks[0]}" "$out/unsigned.apk"
python3 "$root/scripts/verify-apk.py" candidate "$out/unsigned.apk" "$pkg" "$1" "$2"
jq --arg javac "$java_version" '. + {javac:$javac} | del(.pnpmSha512)' "$tools" > "$out/tools.json"
(cd "$out" && sha256sum unsigned.apk tools.json > SHA256SUMS.txt)
