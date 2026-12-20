# 從乾淨環境重建 Android 候選版

## 開始前

使用全新 Ubuntu 24.04 x86_64 runner。不要在持有簽署金鑰、GitHub 寫入權杖或真實錢包資料的電腦執行上游程式。需要 Git、curl、tar、jq、OpenSSL、Python 3.11 以上、Node 24.21.0、JDK 21 與 17、Android command-line tools、平台工具，設定 `JAVA_HOME`、`ANDROID_HOME` 及 PATH。Android SDK 授權由環境管理人員事先確認。本專案不會替你接受授權。請預留足夠磁碟給 SDK、依賴和 C++ 編譯。

檢查 [工具設定](../config/toolchain.json)。此基準使用 Expo 58.0.23 所帶的 bare minimum 58.0.32、React Native 0.88.1、AGP 9.2.1、Gradle 9.4.1、compile SDK 37、target 36、min 24、Build Tools 37.0.0、NDK 27.1.12297006。安裝 Android Gradle Plugin 預設 CMake 3.22.1 和 ReactAndroid 指定的 3.30.5。各模組實際使用的版本由其 Gradle 設定決定。

Gradle 和 Android 工具使用 JDK 21，React Native 的 `settings-plugin`、`shared` 與 `react-native-gradle-plugin` 的 Kotlin 建置另指定 `jvmToolchain(17)`。GitHub runner 以 Temurin 設置兩個 JDK。本機先將 `JAVA_HOME_17_X64` 指向 JDK 17 根目錄，將 `JAVA_HOME` 與 PATH 指向 JDK 21。首次本機驗證曾因只有 21 而觸發 Foojay 自動下載，代理回應 403。改用 [Temurin 17.0.21.1+2](https://github.com/adoptium/temurin17-binaries/releases/tag/jdk-17.0.21.1%2B2) Linux x64 發行檔，核對 GitHub 發行資產 SHA-256 `0b0ac5eab6db6abaec68c9913bcddb31321e5da411c45073d520d9c125e6f7b4` 後，已能在本機編譯這些外掛的設定模組。建置不需要向 Foojay 另行開放網路。

## 重建

以下從新的本專案 checkout 根目錄執行。每次建置均使用新的工作目錄，避免上次產物或變動留在原生專案。`bootstrap.sh` 會拒絕重用既有 `work/upstream`。Node 與 JDK 請先自行切換至上述版本。

```bash
set -euo pipefail
export GITHUB_REPOSITORY=togekk39/salmon-wallet-android-build
export GITHUB_SHA="$(git rev-parse HEAD)"
python3 scripts/resolve-upstream.py --channel development --rebuild --output work/dev.json
sha=$(jq -er .sha work/dev.json)
version=$(jq -er .version work/dev.json)
code=$(jq -er .version_code work/dev.json)
unset GH_TOKEN GITHUB_TOKEN
scripts/sdk.sh build
scripts/bootstrap.sh "$sha"
export PATH="$PWD/work/pnpm/bin:$PATH"
scripts/install.sh
scripts/check-upstream.sh work/upstream
scripts/build-android.sh "$sha" "$version" "$code"
(cd work/output && sha256sum --check --strict SHA256SUMS.txt)
python3 scripts/verify-apk.py candidate work/output/unsigned.apk io.github.togekk39.salmonwallet "$version" "$code"
```

精確重現初次 PR 時，將上面查詢及三個變數指派改為 `sha=22c5a0b9311d31cc8f2f57f6ccd553f5d03f87a1`、`version=1.5.0`、`code=1`。GitHub 將原始碼測試和編譯放在兩台獨立的唯讀 runner，兩邊都重新做 frozen install。PR 不簽署正式版本。排程中只有全部必要工作都成功後，才記錄成功的候選或允許簽署。

## 腳本實際做的事

- 從官方 Git 遠端只取一次指定 SHA 並以 detached HEAD 檢出。比對 LICENSE 及 NOTICE。校對 `.nvmrc`、`packageManager`、EAS base 與已審查工具，下載並比對 pnpm 發行檔 SHA-512。根目錄執行 `pnpm install --frozen-lockfile`，不共用跨工作快取。依 [上游測試清單](CHECKS.md) 執行檢查。
- 讀取實際安裝的 Expo、RN、版本目錄、production-apk 和 production 設定。選擇 production API、靜態服務、統計服務及 Powerups，禁用 dotenv 覆寫。未複製 EAS 身分、EAS 版號系統或跳過檢查的旗標。新設定或依賴不符預期時需審查與更新配方。
- [第一份 patch](../patches/01-community.patch) 只處理 Android 識別、名稱、版本與 Expo Updates。套用前將版本上下文換為已驗證的上游版本，將版號換為該通道的候選值。保留上游的指紋和版本檢查。執行 `pnpm exec expo prebuild --platform android --no-install --template ../../node_modules/expo/template.tgz`。
- [第二份 patch](../patches/02-unsigned.patch) 移除 release 預設的 debug 簽署並加入官方 Gradle 發行檔校驗碼。先驗證 wrapper JAR 對應已鎖定的 Expo 範本與 URL。`scripts/assemble.sh` 用 `./gradlew :app:assembleRelease --dry-run` 確認任務，再執行同一任務。保留上游四個 ABI 設定，只接受唯一的 unsigned release 輸出，再用 zipalign 對齊。未簽署的候選目標為 `work/output/unsigned.apk`，只供查驗，不能直接安裝。
- 保存候選檔後，套用[升級測試專用差異](../tests/upgrade.patch)，只將生成專案的 versionCode 加一，重跑 Gradle 並另存為 `work/upgrade/upgrade.apk`。重新核對先前候選的校驗碼。第二份未簽署檔只供隔離測試，獨立上傳並保留一天，不列入正式簽署來源。
- 使用 [APK 檢查](APK.md) 及獨立的[模擬器測試](SMOKE.md)。正式簽署前直接核對 SHA 並重做嚴格檢查。另從同一 SHA 的鎖檔產生 CycloneDX 1.5 套件清單，涵蓋整個 monorepo 的 npm 套件和開發依賴，不涵蓋 Maven、系統庫或最終 APK 可達性。GitHub attestation 佐證建置來源，不保證安全。

## Samsung A55 手測清單

只使用沒有真實錢包的隔離測試機與新建、無實際資產的測試資料。先核對簽章、包名、Android 版本、arm64 與 APK 雜湊。不使用正式資產、不上傳種子、密碼、畫面或裝置日誌。

- [ ] 檢查首次安裝、離線歡迎頁、相機及生物辨識權限、鎖定、返回、背景保護與冷啟動。
- [ ] 在測試機內建立測試錢包，確認公開地址與公開資料讀取。關閉網路後驗證錯誤處理，再連線確認復原。只在已確認的測試網驗證拒絕、交易內容與簽署，不送出主網交易。
- [ ] 以同一測試包名、相同測試憑證和更大的 versionCode 產生第二版。在沒有真實資料的測試機執行 `adb install -r second.apk`。禁止降級、清除資料或解除安裝。核對公開地址、鎖定、設定及備份還原。這項測試不能用兩次不同的一次性金鑰代替。
- [ ] 核對社群版及原廠版並存下的 URI 選擇器、MWA dApp 請求與拒絕、Powerups、統計同意、最低版要求和實際連線目標。Seeker 的 Seed Vault 須在相應硬體另驗。
