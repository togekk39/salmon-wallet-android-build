# Salmon Wallet V3 上游查核

2026-12-20 UTC 查核結果。**尚無足以對應官方 Android 發行檔的 commit，穩定通道應維持關閉。** 本頁記錄當時的公開資料。每次核准仍需重新查核，尤其是可變動的分支、標籤和服務設定。

## 哪個版本可以追蹤

| 證據 | 結果 |
| --- | --- |
| [GitHub 倉庫](https://api.github.com/repos/Salmon-HQ/salmon-wallet-frontend) 與 [分支](https://api.github.com/repos/Salmon-HQ/salmon-wallet-frontend/branches?per_page=100) | 公開倉庫 ID `1236067958`。Git 的 HEAD 和 API 的預設分支均為 `staging`，當時指向 [22c5a0b9311d31cc8f2f57f6ccd553f5d03f87a1][snapshot]。僅作開發候選。 |
| [標籤](https://api.github.com/repos/Salmon-HQ/salmon-wallet-frontend/tags?per_page=100) 與 [Releases](https://api.github.com/repos/Salmon-HQ/salmon-wallet-frontend/releases?per_page=100) | 12 個 `extension/`、3 個 `archive/` 標籤，7 筆公開 Release 全屬瀏覽器擴充套件。沒有 `mobile/v*`。 |
| [上游分支慣例](https://github.com/Salmon-HQ/salmon-wallet-frontend/blob/22c5a0b9311d31cc8f2f57f6ccd553f5d03f87a1/AGENTS.md#branches-and-pull-requests) | 上游將 `main` 用於商店發布，但當時的 [main](https://github.com/Salmon-HQ/salmon-wallet-frontend/blob/ca20c770ad607952ed895b8aad3565bd4d1f635c/apps/mobile/app.json) 對應 `extension/v0.18.0`，mobile 版號為尚未發布的 1.4.0。 |
| [安裝文件](https://docs.salmonwallet.io/getting-started/installation) 與 [官方版本記錄](https://docs.salmonwallet.io/getting-started/release-notes) | Play 版標為 Beta，Play 和 Seeker 的官方 ID 都是 `io.salmonwallet.app`。12 月 14 日版文件列出 mobile 1.2.0 於 9 月 28 日發行，1.4.0 和 1.5.0 待發行。 |
| [CHANGELOG](https://github.com/Salmon-HQ/salmon-wallet-frontend/blob/22c5a0b9311d31cc8f2f57f6ccd553f5d03f87a1/CHANGELOG.md) | mobile 記錄與上述文件一致。此快照的 `apps/mobile/app.json` 與 `native-fingerprint.json` 都寫 1.5.0，仍列為 unreleased。 |

同版號有多次改動。9 月 28 日的 [1.2.0 發行準備](https://github.com/Salmon-HQ/salmon-wallet-frontend/commit/2473f91272e16080a374e3bbfbaaf271a7895f03) 之後，當天又修正了 [Android Gradle 設定](https://github.com/Salmon-HQ/salmon-wallet-frontend/commit/dd2f82a8010f20a3d105410343cc0491ddb55770)，並[重寫同版原生指紋](https://github.com/Salmon-HQ/salmon-wallet-frontend/commit/6d230dca22325bea155d7d832f54cd35b006d49e)。日期、版本號或擴充套件標籤無法證明商店收到哪個 commit。

[上游 mobile 說明][mobile] 規定商店接受後才標記 `mobile/vX.Y.Z`。[標籤工作流程][tag] 只比對標籤、Expo 版號和原生指紋檔的版號，查核時[公開執行紀錄](https://api.github.com/repos/Salmon-HQ/salmon-wallet-frontend/actions/workflows/mobile-tag.yml/runs?per_page=100) 為零。若日後出現標籤，需核對解參照後的完整 commit、該 SHA 的檔案、工作流程結果與官方 mobile 發行證據，再審查變更。原生指紋的 hash 與 APK 簽章憑證指紋用途不同。

可用以下唯讀命令重查。若結果超過一頁，需循 API 的 `Link` 逐頁核對。

```sh
repo=Salmon-HQ/salmon-wallet-frontend
git ls-remote --symref "https://github.com/$repo.git" HEAD 'refs/heads/*' 'refs/tags/*'
curl -fsS "https://api.github.com/repos/$repo" | jq '{id,full_name,default_branch}'
curl -fsS "https://api.github.com/repos/$repo/tags?per_page=100" | jq '.[] | [.name,.commit.sha]'
curl -fsS "https://api.github.com/repos/$repo/releases?per_page=100" | jq '.[] | [.tag_name,.prerelease,.published_at]'
```

## 建置依據

以下路徑均相對於 [22c5a0b9311d][snapshot]。本節描述原始設定，實際執行結果另見建置紀錄。

- `.nvmrc`、`package.json`、`apps/mobile/eas.json` 指向 Node 24.21.0（允許範圍 `^24.15.0`）及 pnpm 10.34.5。`pnpm-lock.yaml` 鎖定 Expo 58.0.23、React Native 0.88.1、React 19.3.0。README 的 SDK 55 和 RN 0.83 已過時。
- `.npmrc` 採 hoisted，`pnpm-workspace.yaml` 包含 `apps/*` 與 `packages/*`。從根目錄執行 frozen install，保留上游對套件來源、發行時間與安裝腳本的限制。`.github/workflows/ci.yml` 有秘密、隱藏字元、合約、原生指紋、lint、測試與依賴檢查。原生指紋須在套用社群差異與產生原生目錄之前核對，勿為了通過檢查更新基準。
- `git ls-files apps/mobile/android/` 無結果。Gradle wrapper 和 APK 任務須在 Expo CNG 產生專案後核實。`apps/mobile/eas.json` 的 `production-apk` 繼承 `production`，啟用 Powerups 並指定 APK。原廠 EAS 的遠端版號和金鑰不適用於社群版。不可從 `local` 或 `staging` 設定推導正式環境。
- 已安裝的 `expo/template.tgz` 內含 `expo-template-bare-minimum@58.0.32` 和 Gradle 9.4.1 wrapper 設定。`react-native/gradle/libs.versions.toml` 指定 minSdk 24、targetSdk 36、compileSdk 37、Build Tools 37.0.0、NDK 27.1.12297006、AGP 9.2.1。`expo-modules-autolinking` 的 `ExpoRootProjectPlugin.kt` 會從版本目錄讀取 SDK 選項。這些設定本身不能證明編譯成功。
- 上游 [LICENSE](https://github.com/Salmon-HQ/salmon-wallet-frontend/blob/22c5a0b9311d31cc8f2f57f6ccd553f5d03f87a1/LICENSE) 為 Apache 2.0，[NOTICE](https://github.com/Salmon-HQ/salmon-wallet-frontend/blob/22c5a0b9311d31cc8f2f57f6ccd553f5d03f87a1/NOTICE) 記載「Copyright 2022-2026 Salmon」。散布時保留兩份原文、著作權和修改說明。開源授權不代表原廠背書。

## 生產端點與更新風險

1. **API 與 RPC**　Git 僅追蹤 `apps/mobile/.env.example`、`.env.local.example`，兩者都預設 local。`packages/shared/src/api/config.ts` 的 production API 為 `https://te4x28v8e0.execute-api.us-east-1.amazonaws.com/prod`，靜態站為 `https://d1fh2pwo7kzely.cloudfront.net`。應明確指定 `EXPO_PUBLIC_SALMON_ENV=production` 與 `EXPO_PUBLIC_POWERUPS=on`，隔離本機 dotenv。Solana 主網備援為 `https://api.mainnet-beta.solana.com`。`packages/shared/src/hooks/useAvailableNetworks.ts` 會依上游規則驗證並合併 `/v1/networks` 的 RPC 設定。保留此驗證，不臆填 RPC 金鑰。測試網可由使用者選用，開發網路偏好預設關閉。原始碼含多環境字串，必須另驗證打包後的有效設定與實際流量。
2. **匿名使用統計**　`apps/mobile/src/analytics/appAnalytics.ts` 依 `Updates.channel` 識別商店版。停用 OTA 後，若未明設 `EXPO_PUBLIC_ANALYTICS_URL`，`getAnalyticsUrl(false)` 會把已同意使用統計的事件送至 staging，即使主 API 已是 production。[社群設定](../config/upstream.json) 將統計基底明確設為同一個 production API。發布前須審查是否允許社群版使用正式統計服務，核對 `/v1/events` 去向，保留使用者同意機制。若無法確認，停止發布。
3. **JS 更新**　原廠 `app.json` 指向 `u.expo.dev`，採 `appVersion`，`src/updates/useMandatoryUpdate.ts` 會在啟動時抓取及載入相符 JS。社群版須停用 Expo Updates、隔離原廠專案，並從最終 Manifest 確認。之後的 JS 修正也需要更新整個 APK。
4. **最低版本**　`apps/mobile/src/updates/useStoreUpdateGate.ts` 另讀取[官方最低版本](https://www.salmonwallet.io/app/mobile-release.json)，當時 Android 為 1.2.0。若原廠調高門檻，舊版可能只能看見更新畫面。該按鈕連到官方 Play 套件，不能覆蓋社群版。保留檢查及純數字點分的 `expo.version`，因為 `packages/shared/src/utils/storeRelease.ts` 拒絕帶後綴的版本字串。社群使用者須另從本專案取得通過驗證的新版。

## 發布前須實測並審閱的相容性

| 項目 | 已知限制和驗證方式 |
| --- | --- |
| 包名與 provider | 上游快照內未找到 `io.github.togekk39.salmonwallet`。此獨立 ID 會建立新資料區，無法讀取官方版金鑰或覆蓋更新官方版。`expo-clipboard@58.0.4` 和 `expo-file-system@58.0.13` 的 provider 都以 `${applicationId}` 為前綴。逐一核對最終合併 Manifest 的 authorities、匯出元件及權限，並在空白測試機驗證並存。原始碼檢查無法保證所有裝置的名稱都無衝突。 |
| App Links 與 deep link | 上游 app config 未宣告已驗證的 HTTPS App Links，`www.salmonwallet.io/.well-known/assetlinks.json` 查核時回傳 404。這只涵蓋該主機。`apps/mobile/src/mwa/MwaRoot.tsx` 無錢包時開啟 `salmonwallet://`，共用 scheme 可能出現選擇器或叫到另一個 App。須核對返回路徑和社群身分，不能借用官方網域驗證。 |
| MWA | `plugins/withMobileWalletAdapter.js` 以 Android 套件名產生 `.MwaActivity` 接收 `solana-wallet:`。`useMwaSession.ts` 使用 `Salmon` 名稱，`MwaRequest.tsx` 另驗證呼叫端。須驗證 dApp 能區分社群版、拒絕與返回、鎖定、測試網確認，以及指定官方包名的 dApp 行為。 |
| Seed Vault | `plugins/withSeedVault.js` 要求一般 `ACCESS_SEED_VAULT` 並移除特權版本。`src/seed-vault/bridge.ts` 僅在開發模式接受模擬器。需另用有安全硬體的 Seeker 和測試資料驗證授權與撤銷。A55 無法代驗。 |
| Firebase、推播與 Powerups | 此版 mobile 設定未見 Google Services 檔案、Firebase 或 Expo Notifications 的直接需求。仍須以原生合併結果及執行時驗證為準。`metro.config.js` 會在旗標關閉時排除 Powerups，故須維持開啟。依[功能合約](https://github.com/Salmon-HQ/salmon-wallet-frontend/tree/22c5a0b9311d31cc8f2f57f6ccd553f5d03f87a1/docs/features) 核對後端相容性，不使用真實資產。 |
| Maestro | 上游 `apps/mobile/.maestro` 針對開發客戶端，多個流程寫死官方 ID，部分會清除資料。只在隔離的空白測試裝置依該目錄說明與 `run.sh` 執行。社群 release APK 需要另外驗證啟動、離線、持久化與同簽章更新。 |

[snapshot]: https://github.com/Salmon-HQ/salmon-wallet-frontend/tree/22c5a0b9311d31cc8f2f57f6ccd553f5d03f87a1
[mobile]: https://github.com/Salmon-HQ/salmon-wallet-frontend/blob/22c5a0b9311d31cc8f2f57f6ccd553f5d03f87a1/apps/mobile/AGENTS.md
[tag]: https://github.com/Salmon-HQ/salmon-wallet-frontend/blob/22c5a0b9311d31cc8f2f57f6ccd553f5d03f87a1/.github/workflows/mobile-tag.yml
