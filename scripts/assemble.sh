#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd -P)
tools="$root/config/toolchain.json"
out="$root/work/output"
pkg=$(jq -r .applicationId "$root/config/upstream.json")
mode=candidate
if [[ ${CHANNEL:-} == mwa-test ]]; then
  pkg=$(jq -er .applicationId "$root/config/mwa-test.json")
  mode=mwa-unsigned
fi
cd apps/mobile/android
wrapper=gradle/wrapper
printf '%s  %s\n' "$(jq -r .wrapperSha256 "$tools")" "$wrapper/gradle-wrapper.jar" | sha256sum -c -
grep -Fxq "distributionUrl=https\\://services.gradle.org/distributions/gradle-$(jq -r .gradle "$tools")-bin.zip" "$wrapper/gradle-wrapper.properties"
grep -Fq "applicationId '$pkg'" app/build.gradle
grep -Fq "namespace '$pkg'" app/build.gradle
grep -Fq 'signingConfig null' app/build.gradle
grep -Fq 'android:name="expo.modules.updates.ENABLED" android:value="false"' app/src/main/AndroidManifest.xml
rn_java=$("${JAVA_HOME_17_X64:?Install JDK 17 for React Native}/bin/javac" -version | awk '{print $2}')
[[ $rn_java == "$(jq -r .reactNativeJava "$tools")".* ]]
java_version=$(javac -version | awk '{print $2}')
[[ $java_version == "$(jq -r .java "$tools")".* ]]
# Same heap as the upstream Android post-install hook. Keep all four template ABIs.
gradle=(./gradlew --no-daemon --max-workers=2
  -Porg.gradle.java.installations.fromEnv=JAVA_HOME_17_X64
  -Porg.gradle.java.installations.auto-download=false
  '-Dorg.gradle.jvmargs=-Xmx4g -XX:MaxMetaspaceSize=1g')
bash "$root/scripts/retry-gradle.sh" "${gradle[@]}" :app:assembleRelease --dry-run
bash "$root/scripts/retry-gradle.sh" "${gradle[@]}" :app:assembleRelease
mapfile -t apks < <(find app/build/outputs/apk -type f -name '*-release-unsigned.apk')
[[ ${#apks[@]} == 1 ]]
mkdir -p "$out"
align="$ANDROID_HOME/build-tools/$(jq -r .buildTools "$tools")/zipalign"
"$align" -P 16 -f 4 "${apks[0]}" "$out/unsigned.apk"
python3 "$root/scripts/verify-apk.py" "$mode" "$out/unsigned.apk" "$pkg" "$1" "$2"
jq --arg javac "$java_version" --arg rnJavac "$rn_java" '. + {javac:$javac,rnJavac:$rnJavac} | del(.pnpmSha512)' "$tools" > "$out/tools.json"
(cd "$out" && sha256sum unsigned.apk tools.json > SHA256SUMS.txt)

if [[ ${DIRECT_DEBUG:-} == true ]]; then
  df -h .
  bash "$root/scripts/retry-gradle.sh" "${gradle[@]}" :app:assembleDebug -PreactNativeArchitectures=arm64-v8a,x86_64
  mkdir -p "$root/work/debug"
  cp app/build/outputs/apk/debug/app-debug.apk "$root/work/debug/debug.apk"
  "$ANDROID_HOME/build-tools/$(jq -r .buildTools "$tools")/apksigner" verify "$root/work/debug/debug.apk"
  sha256sum "$root/work/debug/debug.apk" "$out/unsigned.apk"
fi

# Scheduled MWA uses the previously verified APK as the upgrade source.
if [[ ${CHANNEL:-} == mwa-test && ${MWA_AUTOMATIC:-} == true ]]; then exit 0; fi

# The second version is built for an isolated adb install -r test. It never
# enters the production signing workflow. The independent MWA test channel
# can retain both versions for owner-controlled signing and a repeatable update test.
next=$(($2 + 1))
cd ../../..
sed -e "s/@CODE@/$2/" -e "s/@NEXT@/$next/" -e "s/@VERSION@/$1/" "$root/tests/upgrade.patch" |
  git apply --directory=apps/mobile/android --whitespace=error -
cd apps/mobile/android
bash "$root/scripts/retry-gradle.sh" "${gradle[@]}" :app:assembleRelease
mkdir -p "$root/work/upgrade"
"$align" -P 16 -f 4 "${apks[0]}" "$root/work/upgrade/upgrade.apk"
python3 "$root/scripts/verify-apk.py" "$mode" "$root/work/upgrade/upgrade.apk" "$pkg" "$1" "$next"
(cd "$out" && sha256sum --check --strict SHA256SUMS.txt)
