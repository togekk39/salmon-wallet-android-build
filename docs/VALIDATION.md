# 初次查核基準

上游 [22c5a0b9311d31cc8f2f57f6ccd553f5d03f87a1](https://github.com/Salmon-HQ/salmon-wallet-frontend/commit/22c5a0b9311d31cc8f2f57f6ccd553f5d03f87a1) 為 staging 開發候選，mobile 1.5.0。根目錄 package.json 的 0.9.1 不代表行動版。官方發行對應尚無法確認。詳見[上游查核](UPSTREAM.md)、[本次 PR 的最終結果與建置連結](https://github.com/togekk39/salmon-wallet-android-build/pull/1) 和 [Actions 原始紀錄](https://github.com/togekk39/salmon-wallet-android-build/actions/workflows/build-android.yml)。

| 狀態 | 實際證據 |
| --- | --- |
| 已通過 | Git refs 與公開 API 一致，初次追蹤輸出 development 候選、stable 關閉。API 回傳的 LICENSE、NOTICE 及 pnpm-lock.yaml 與 Git 檢出內容逐位元一致。鎖檔 SHA-256 為 `a61c6c2d27ce2adbb6a79ae9234e0ed21a817e8498dc7c3a1d46f69bcb532fea`，解析出 1,626 個 npm 套件版本。 |
| 已通過 | 空白 pnpm store 安裝 6 個 workspace。Node 24.21.0、pnpm 10.34.5。上游安裝顯示 `micro-key-producer` 的 `aesscr` bin 缺檔警告，依上游設定忽略 `@parcel/watcher` 的建置腳本。未改鎖檔或放寬安裝規則。 |
| 已通過 | [GitHub Linux runner 的完整上游檢查](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50692130604/job/156421590438) 通過 mobile、shared、ui 型別檢查、lint、測試與覆蓋率、安全、原生指紋、合約、路由、架構及秘密掃描。高危門檻通過，另有 [9 筆中度相依套件通報](CHECKS.md)。 |
| 已通過 | 實際執行 Expo prebuild。生成的 Gradle 設定包含獨立包名、versionName 1.5.0、測試用 versionCode 1。生成的來源 Manifest 已停用 OTA、保留 MWA 和一般 Seed Vault 權限。最終 APK 的獨立查驗見下方。 |
| 已通過 | actionlint 1.7.12、ShellCheck 0.12.0、Gitleaks 8.30.1。12 項上游追蹤測試、6 項發行模擬、5 項來源與權限測試。無更新、重試、重複發布、來源不符、草稿損壞與遺失回應均有測試。 |
| 曾未通過，已修正 | [初次 recipe job](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50692130604/job/156421590761) 因 Build Tools 37 的 `V3.0 Signer:` 標籤而未能解析測試憑證。修正後本機 SDK 37 的 5 項測試均成功。這些使用獨立產生的非錢包測試檔，沒有正式金鑰。 |
| 未驗證 | 正式簽署、正式版持續更新與資料保留、實際 Release、受保護審核與 main 上的排程。只有合併後才會啟用排程。Samsung A55、Seeker、真實服務與測試網行為仍須驗收。 |

每一次執行的 APK SHA-256、簽署與裝置結果以該次的 Actions 與發行附件為準。不得把 prebuild、擬真測試或產物檔名當作已安裝成功的依據。此基準未核准正式發布。

## 首次實際 APK

[首次完整建置](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50692130604/job/156421590651) 在全新 GitHub-hosted Ubuntu 24.04 runner 完成。該次配方測試另有一項失敗，已在 [fcda564 的 28 項測試](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50693198264/job/156424945069) 修正並通過。

- 實際使用 Node 24.21.0、pnpm 10.34.5、Temurin 21.0.13、Expo 58.0.23、RN 0.88.1、Gradle 9.4.1、AGP 9.2.1、Build Tools 37.0.0、compile SDK 37、target 36、min 24、NDK 27.1.12297006、Kotlin 2.2.10。後續配方也明確指定 RN 外掛需要的 JDK 17。
- 在 `work/upstream/apps/mobile/android` 用 `./gradlew --no-daemon --max-workers=2 '-Dorg.gradle.jvmargs=-Xmx4g -XX:MaxMetaspaceSize=1g' :app:assembleRelease`。先加上 `--dry-run` 驗證任務，用時 2 分 50 秒，完整建置用時 16 分 49 秒。從 `app/build/outputs/apk` 找到唯一的 `*-release-unsigned.apk`，對齊並保存至 `work/output/unsigned.apk`。
- [首次 unsigned 附件](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50692130604/artifacts/17393651099) 保留 14 天。解壓後 `unsigned.apk` SHA-256 為 `a1033ec5302770c109cfa980b3c5824134a219858a2e9b3335a676c2edd86a8a`。套件 `io.github.togekk39.salmonwallet`，1.5.0，versionCode 1。含 arm64-v8a、armeabi-v7a、x86、x86_64。憑證指紋為 null，不能直接安裝。
- [獨立檢查](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50692130604/job/156428392233) 已通過候選的 Manifest、上游與社群識別、ABI、JS、權限、OTA 隔離、未簽署及對齊檢查。一日拋棄式簽署副本在 Android 36 AOSP x86_64 飛航模式下成功安裝，歡迎頁出現建立與復原入口，強制停止後再次啟動成功。首次測試只到歡迎頁。後續升級結果須查閱個別執行的 inspect 紀錄。
- **未通過正式發布檢查**。JS bundle 含 localhost、staging、debug、devnet、testnet 標記，DEX 含 devnet、testnet，其他資源含 debug。見 [端點掃描](APK.md)。無法據此判斷實際流量。正式通道遇到這些警告時會中止。
