# MWA 原始碼與自動更新

## 版本從哪裡來

建置庫保留原有 Actions、下載助手信任的儲存庫名稱與 `mwa-history/state.json`。錢包完整原始碼使用獨立的 Git 歷史，託管在同一個專案的 [mwa-source](https://github.com/togekk39/salmon-wallet-android-build/tree/mwa-source)。GitHub 不會把這個分支標成平台 Fork。可以單獨複製原始碼，指令如下。

```sh
git clone --single-branch --branch mwa-source https://github.com/togekk39/salmon-wallet-android-build.git salmon-wallet-mwa
```

| 位置 | 用途 |
| --- | --- |
| `main` | 自動化、驗收、工具鏈、憑證指紋與審查過的相依檔雜湊 |
| `upstream-staging` | 已採用的上游完整檔案快照。將原有 `.github/workflows/` 移到 `.github/upstream-workflows/`，保留內容並防止啟動原廠 Actions |
| `mwa-source` | 已發布的錢包原始碼。包含本機 RPC、12／24 詞、備份選項、強生物辨識和 15 秒返回規則 |
| `mwa-history` | 手機下載助手讀取的成功版號、固定套件與憑證指紋、Actions 編號、ZIP 和 APK 雜湊 |
| `mwa-source-cN`、`mwa-snapshot-cN` | 從 c11 起，每次成功發布時寫入的一對 Git 標籤。c10 的起點另固定於 [mwa-fork.json](../config/mwa-fork.json) |

c10 原始碼 `4d92fc326fea294d7c6c57cb5c3cb9874be4bde4` 來自 [c10 建置](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/51039517930) 的上游 `7400656` 和配方 `a2dcf3d`。建置時才產生的 Android 目錄、相依套件和私密資料不進原始碼。首次整合固定使用 [354610f](https://github.com/Salmon-HQ/salmon-wallet-frontend/tree/354610f20ba586876a7b3fe0932eb612f00203e8)，不在驗收中途更換上游。[c11 原始碼差異](https://github.com/togekk39/salmon-wallet-android-build/compare/4d92fc326fea294d7c6c57cb5c3cb9874be4bde4...d440e48fcc6264e16543f07dd1bb76d0088320db)包含共用套件匯入調整、直連網路與本機轉帳的合併，以及 Axios 和 domutils 更新。原生未簽署與 R8 規則仍套用到 Expo 新產生的 Android 專案。歷史版的應用程式補丁只供重建與比對。

## c11 驗收紀錄

[建置 51194952561](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/51194952561) 的版本為 1.5.0（11），配方為 `b8b86a1f18f75c0f349f99e450f801bf7c2f4fcc`。同一次工作的 [JSON](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/51194952561/artifacts/17607944977) 與 [ZIP](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/51194952561/artifacts/17610300144) 都以 `c11-354610f20ba5-2` 結尾。過期後以[當時的版本紀錄](https://github.com/togekk39/salmon-wallet-android-build/blob/dea010abfcb15f5d81b019ecd94de99718b07da9/state.json)為準。

| 實際檢查 | 結果 |
| --- | --- |
| 編譯與來源 | Debug 與 Release 成功。84 項配方測試、整合版 1,134 項手機測試、上游對照 1,103 項手機測試通過。共用套件通過 4,220 項，預設跳過 4 項連線案例。獨立 Agave 工作啟用這些案例，5 項通過 |
| [Android 36 實際覆蓋安裝](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/51194952561/job/158142802996) | c10 和 c11 以同一把一次性憑證簽署。UID、原密碼、Devnet MWA 帳戶保留。短暫返回、超時、熄屏、12／24 詞與稍後備份均通過 |
| 七組裝置測試 | RPC 隔離、設定、帳戶、Keystore、Solana 付款、Bitcoin 付款及升級移轉通過。第一次移轉在安裝前遇到 ADB 斷線，第二次沿用相同 APK [完整通過](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/51194952561/job/158153798374)。後續配方會先等待舊連線中斷，再判定新系統啟動完成 |
| [手機檔案驗證](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/51194952561/job/158159675353) | 以原驗證程式重讀實際 ZIP 和 JSON，驗證 APK 結構與 MWA 宣告、雜湊及版號。重複簽署和降版測試均拒絕 |

ZIP SHA-256 為 `94e7c3506771d16cfec0bd1de50d72a7c52698fdca47ccde2e383ff5dba3178c`。未簽署 APK SHA-256 為 `77a8494965a6e136e5a9e27a864b005940f1d428f3eef307a81ffe0d76becfaf`。靜態掃描保留 c10 原有的七項 debug、localhost、Devnet 和 Testnet 字串提示。流量測試只涵蓋實際執行的操作。

## 每次排程如何處理衝突

1. [追蹤工作](../.github/workflows/track-upstream.yml)沿用每六小時一次的排程。先核對來源、上游快照及版號紀錄。以已發布的版本為共同起點，將上游增量三方合併到錢包原始碼。沒有更新就跳過建置，手動重建例外。
2. [整合程式](../scripts/fork_sync.py)只操作 Git 物件。發生衝突或安裝政策等受保護檔案改變時，保留 `mwa-integration/…` 分支並嘗試開 Draft PR。排程會在 `integrate` 顯示警告和比較連結，並略過 `mwa` 建置。**排程成功只代表檢查完成，待審查期間沒有新版可下載。** 再次遇到同一提案會核對快照內容、父提交及標題，不重開 PR。手動選 `mwa` 仍會回報待審查錯誤。快照遭更動、來源含啟用中的 Actions 或符號連結、Git 操作失敗時，排程與手動執行都會失敗。
3. 人工處理時，從已發布的 `mwa-source` 切出解決分支，合併提案快照，檢查衝突、敏感程式及鎖定檔。將分支推上同庫，審查後在 `main` 的 `config/mwa-fork.json` 設定 `resolution`。其中 `previous` 是已發布來源、`snapshot` 是提案快照、`source` 是解決後的提交、`pin` 是原上游提交。必要時同步審查相依套件的雜湊。**不要直接合併到已發布分支或手改版號**。重新執行 `mwa`，驗收通過後再關閉提案。
4. [驗收工作](../.github/workflows/mwa-auto.yml)分別檢驗上游快照及整合來源。上游回歸測試使用已核准的工作區套件清單與鎖定檔。整合來源的測試只在獨立目錄調整測試案例。APK 使用乾淨來源。編譯與測試工作不持有可寫入儲存庫的權杖。
5. 每次檢查 Debug 和未簽署 Release、共用套件與手機測試、私有測試鏈、網路隔離、帳戶、設定、付款、Bitcoin 移轉和生物辨識。以臨時憑證在模擬器覆蓋前一版，核對 UID、解鎖及 MWA 帳戶。讀回實際 ZIP，用原手機簽署器的驗證程式核對 ZIP 和紀錄。完整步驟見 [來源測試](../.github/workflows/fork-tests.yml)和[裝置測試](../.github/workflows/fork-devices.yml)。
6. 最後重新核對 Artifacts 和舊紀錄。使用 Git 原子推送一次更新兩個來源分支、兩個標籤及 `mwa-history`。遇到版號衝突或分支變動就停止。失敗工作即使已上傳檔案也不可安裝。請以成功的工作和已登記的紀錄為準。

## 手機覆蓋更新

依[原簽署說明](MWA-AUTO.md)選取同一次成功工作的 JSON 和原始 ZIP。ZIP 中的 `review.json` 另附 `forkCompareUrl` 和來源識別碼，請在簽署前審查。使用原簽署金鑰，保留原 App 與資料。Android 會比對 `io.github.togekk39.salmonwallet.mwatest`、安裝憑證及版本。金鑰、密碼與個人簽署紀錄都不應上傳到 GitHub。

模擬器覆蓋測試使用同一把臨時金鑰。真機原金鑰簽署、特定臉部感測器、實體 Seed Vault 及 CoinGecko 授權需另外確認。請使用無資產的測試錢包。自動測試無法排除所有惡意更改或漏洞。
