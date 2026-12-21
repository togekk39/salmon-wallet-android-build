#!/usr/bin/env bash
# Local launcher. Do not store credentials here.
set +x
set -euo pipefail
umask 077
root=$(cd -- "$(dirname -- "$0")" && pwd -P)
cd "$root"
: "${ANDROID_HOME:?請先設定 ANDROID_HOME，請見 README.md}"
python3 -I -c 'import sys; sys.exit(0 if sys.version_info >= (3,11) else "需要 Python 3.11 以上")'
for file in "$ANDROID_HOME"/build-tools/37.0.0/{apksigner,aapt,zipalign} "$ANDROID_HOME/cmdline-tools/latest/bin/apkanalyzer"; do
  [[ -x $file ]] || { printf '缺少 Android 工具 %s\n' "$file" >&2; exit 1; }
done
command -v keytool >/dev/null || { echo '請安裝 JDK 21 並設定 PATH' >&2; exit 1; }
printf '%s\n' '請只使用 GitHub 成功記錄中的 MWA-verified ZIP。請填檔案的完整路徑，勿輸入密碼或助記詞。'
read -r -p '原始 ZIP 檔案路徑  ' archive
read -r -p '未簽署 APK SHA-256  ' apk_sha
read -r -p '原始 ZIP SHA-256  ' zip_sha
[[ $archive == /* && $archive == *.zip && $apk_sha =~ ^[a-f0-9]{64}$ && $zip_sha =~ ^[a-f0-9]{64}$ ]] || {
  echo '請核對 ZIP 絕對路徑和兩個小寫 SHA-256' >&2; exit 1;
}
target="${archive%.zip}-signed.apk"
[[ ! -e $target ]] || { echo '輸出檔案已存在，請先另存。' >&2; exit 1; }
key="${KEYSTORE:-}"
passwordfile="${PASSWORD_FILE:-}"
if [[ -z $key ]]; then read -r -p '原始 .p12 金鑰檔案路徑  ' key; fi
if [[ -z $passwordfile ]]; then read -r -p '密碼檔案路徑（只填路徑）  ' passwordfile; fi
[[ $key == /* && $passwordfile == /* ]] || { echo '請使用絕對路徑。' >&2; exit 1; }
python3 -I scripts/sign-mwa-update.py --bundle "$archive" --sha256 "$apk_sha" --bundle-sha256 "$zip_sha" \
  --keystore "$key" --password-file "$passwordfile" --output "$target"
printf '已簽署並驗證 %s\n請立即備份金鑰旁的 signed-versions.json。\n' "$target"
