# Salmon Wallet 社群 Android 建置

## MWA 直接連線版

[c11 版本與驗收紀錄](docs/MWA-FORK.md#c11-驗收紀錄)已發布。[完整原始碼與合併流程](docs/MWA-FORK.md)沿用原建置排程。只有完成驗收並登記在 [mwa-history](https://github.com/togekk39/salmon-wallet-android-build/blob/mwa-history/state.json) 的版本才供[原手機工具簽署](docs/MWA-AUTO.md)。

[PR #4](https://github.com/togekk39/salmon-wallet-android-build/pull/4) 合併後，原排程已使用上游 `staging` 的 [7400656](https://github.com/Salmon-HQ/salmon-wallet-frontend/tree/7400656b72a9a9bd58364e3165eb5b5c24dd8bcb) 驗證並登記 [c7](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50927378722) 和 [c8](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50932119680)。錢包改用本機網路目錄、Solana JSON-RPC 和 Bitcoin Esplora。基本收付款不必部署伺服器或填入 API Key。開啟「Settings → Network & privacy → RPC Endpoints」管理節點。只用自有節點時，各條鏈要分別設定，未設定就無法連線。價格、第三方圖像和商家請求預設關閉。

[後端盤點](docs/backend-dependency-audit.md) · [連線與交易架構](docs/direct-rpc.md) · [第三輪驗收與限制](docs/direct-validation-3.md) · [本輪修改檔案](docs/direct-files-3.md) · [第二輪歷史結果](docs/direct-validation-2.md) · [第一輪結果](docs/direct-validation.md)

驗收分支的同版號候選檔與 `main` 登記的 ZIP 雜湊不同。更新時請核對下載來源及對應的版本紀錄。實體 Seed Vault 和 CoinGecko 授權保留未驗收。請勿將測試 APK 簽進日常錢包或存入真實資產。Debug 使用測試身分並需要開發工具。Release 保持未簽署。

## 既有社群版及歷史建置

**非官方、自行建置。** 此專案從 [Salmon Wallet V3](https://github.com/Salmon-HQ/salmon-wallet-frontend) 的完整 Git SHA 產生 Android release APK，由社群自行簽署。無法保證與 Play 版二進位相同。建置不需 EAS 雲端、Play 帳號或自架伺服器。舊通道與 c6 以前的錢包仍依賴上游 API、網路設定及最低版本服務。

**初始狀態**　只有開發通道。基準 `22c5a0b9311d31cc8f2f57f6ccd553f5d03f87a1` 的 mobile 1.5.0 仍未發行。尚無可靠的官方 Android 發行 SHA，故 `stable` 為 `null`。[查核證據](docs/UPSTREAM.md) · [實測紀錄](docs/VALIDATION.md)

## 取得與更新

**MWA 使用者**　[下載驗證 ZIP 與配對 JSON](https://github.com/togekk39/salmon-wallet-android-build/actions/workflows/track-upstream.yml) · [最新紀錄](https://github.com/togekk39/salmon-wallet-android-build/blob/mwa-history/state.json) · [手機簽署和覆蓋更新](docs/MWA-AUTO.md)

預設每 6 小時追蹤上游 `staging`。有新版時，從同一次成功建置的 **Artifacts** 下載 `MWA-state-c….json` 和 `MWA-verified-c….zip`。在手機簽署器先匯入 JSON，再選擇原始 ZIP，兩份都不需解壓。沒有新版時，摘要會連回原建置。

此通道採用獨立的 `io.github.togekk39.salmonwallet.mwatest` 包名、固定的更新憑證及遞增版號，僅供無資產測試。GitHub 用一次性金鑰驗證 MWA 和跨版升級，實際更新由你在本機簽署。[初始開發版驗收](docs/MWA-TEST.md)

### Android 解鎖與助記詞備份

從 MWA c10 起，已解鎖的錢包切到其他 App，**未滿 15 秒切回**就能繼續使用。滿 15 秒、手機熄屏、手動鎖定或程序重新啟動後，仍要驗證身分。新的 MWA 連線不繼承這段寬限，交易仍需本人確認。若要把手機交給別人，請先按 **Lock wallet now**。

從 MWA c9 起，先用錢包密碼解鎖，進入 **Settings → Security → Biometrics**，驗證密碼後依 Android 提示啟用。之後每次鎖定會自動呼叫一次系統驗證。取消、失敗或無法使用時仍可輸入錢包密碼。重新登錄生物特徵可能需要再次啟用。請保留錢包密碼。

Android Keystore 要求 Class 3（BIOMETRIC_STRONG）。只註冊相容臉部的手機不需指紋。多種感測器由 Android 選擇，應用程式無法強制指定臉部。只有一般螢幕解鎖能力的臉部辨識無法解開金鑰。不會使用相機自行辨識，也不把較弱的驗證結果當成金鑰授權。

建立時預設 24 詞，可切換為 12 詞。讀完風險提醒後，可按 **Show recovery phrase** 查看並抄錄，或按 **Back up later** 直接進入網路選擇。兩條路都會在裝置產生助記詞，仍須設定錢包密碼。若退回提醒頁重新開始，請以最後建立的錢包為準。**沒有助記詞就無法在手機遺失、重設或資料損毀後還原錢包。** 建議入金前先完成離線備份。

首頁提醒可按 **Back up later** 收起。稍後在 **Settings → Security → Recovery Phrase** 重新驗證身分後查看，也可自願完成答題。跳過不會標記成已備份。轉帳和 MWA 簽署不再強制答題，交易審閱、確認和簽署規則維持原樣。更新會沿用既有錢包與地址。還原舊錢包請按原詞數與順序輸入，勿自行補詞。

### 一般社群版與正式通道

| 目的 | 到哪裡找 | 使用限制 |
| --- | --- | --- |
| 安裝或更新 | [Releases](https://github.com/togekk39/salmon-wallet-android-build/releases) 頁標為 Latest 的正式版 | 沒有經核驗的發行版就不要安裝。只選 `salmon-wallet-community-android-<version>-<sha12>.apk` |
| 查驗候選檔 | [Actions](https://github.com/togekk39/salmon-wallet-android-build/actions) → 單次執行 → Artifacts → `unsigned-…` | 開發版可能不穩定，未簽署 APK 無法直接安裝。測試使用的一次性簽署副本不會上傳 |
| 審查更新 | 追蹤工作流程摘要與 `review-…` 附件 | 查看來源、完整 SHA、變動檔案、敏感變更及上游比較連結 |

安裝前，先確認已經離線備份可復原的錢包資料。下載正式版的全部附件到同一個空目錄，與獨立可信來源取得的社群憑證指紋核對。可在裝有 Android Build Tools 和 GitHub CLI 的電腦執行下列檢查。

```bash
sha256sum --check --strict SHA256SUMS.txt
apksigner verify --verbose --print-certs salmon-wallet-community-android-*.apk
aapt dump badging salmon-wallet-community-android-*.apk
gh attestation verify salmon-wallet-community-android-*.apk --repo togekk39/salmon-wallet-android-build
```

確認包名為 `io.github.togekk39.salmonwallet`、憑證指紋相同、版號符合 `build-info.json` 且比目前版本高。核對來源與建置紀錄後，從 Android 檔案管理員開啟 APK，按系統提示僅授權這次使用的來源，完成後關閉該授權。遇到簽章不符或降版警告就停止。**不要解除安裝既有錢包來繞過錯誤。** 原廠版 `io.salmonwallet.app` 與社群版資料各自獨立，無法互相覆蓋。

社群版已停用官方 Expo OTA。更新 JS 也要重新下載完整 APK。App 內若出現官方最低版本提示，內建 Play 連結指向原廠版，請手動回到本專案 Releases 核對更新。亦可用 Obtainium 加入本倉庫的 GitHub 網址，關閉預發行版與草稿，使用檔名篩選 `^salmon-wallet-community-android-[0-9]+\.[0-9]+\.[0-9]+-[0-9a-f]{12}\.apk$`，仍須核對簽章。未在錢包加入更新器。

## 啟用自動建置

1. 在 Settings → Actions → General 允許本專案使用 GitHub-hosted Linux runner 和已固定版本的 GitHub Actions。預設權杖可維持唯讀。設定主分支保護、必要審查、標籤保護和憑證管理，詳見 [SECURITY.md](SECURITY.md)。
2. 先審查 [差異檔](patches)、[公開參數](config/upstream.json) 及 [工具版本](config/toolchain.json)。PR 只建置指定基準，無法觸發正式簽署。合併工作流程到預設分支 `main` 後，從 Actions → Salmon MWA unsigned updates → Run workflow 選 `main` 和 `mwa` 立即檢查。預設每六小時於 UTC 第 17 分鐘檢查。手動勾選 `rebuild` 將重建並在通過後遞增版號。選 `community` 可另外檢查一般候選與正式通道。
3. 一般社群版追蹤器只認官方倉庫與已知分支，持續觀察 `mobile/v*` 標籤。開發版只產生測試附件。新增已核准的正式版須用 PR 提交發行證據與 SHA，詳見 [通道與去重](docs/TRACKING.md)。公開倉庫若連續 60 天無活動，GitHub 可能停用排程，可在流程頁按 Enable workflow 重新開啟。
4. 以下只適用於獨立的正式發布通道，勿將 MWA 私鑰上傳 GitHub。依 [簽署手冊](docs/SIGNING.md) 在本機產生、離線備份固定金鑰，只將四個簽署 Secrets 放進受保護的 `android-signing` Environment。核准正式來源、相容性和金鑰後才啟用 `COMMUNITY_SIGNING_ENABLED`。每次簽署仍需人工審核。未啟用時只有 unsigned 測試附件。建置、驗證、簽署或發布失敗，先看失敗 job 和 [復原方式](docs/PUBLISH.md)，不要手動公開草稿。

## 維護手冊

[本機重建與 A55 檢查表](docs/BUILD.md) · [上游測試](docs/CHECKS.md) · [APK 驗證](docs/APK.md) · [模擬器測試](docs/SMOKE.md) · [簽署](docs/SIGNING.md) · [發行與復原](docs/PUBLISH.md)

保留上游 [Apache 2.0 LICENSE](LICENSE) 及 [NOTICE](NOTICE)，Copyright 2022-2026 Salmon。一般社群版調整識別、版本、建置和 OTA 隔離。MWA 版另有[建立錢包的詞數選項](patches/mwa/04-seed-length.patch)，沿用上游的 BIP39 產生器、儲存和簽署流程。
