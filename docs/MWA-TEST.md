# Android 跨 App 連線測試

此版本只供 Solana Mobile Wallet Adapter（MWA）整合測試。請使用隔離測試裝置與全新、沒有真實資產的測試錢包。**不要輸入現有助記詞或私鑰。** 這是開發來源的非官方版本，仍有端點警告，未通過正式版安全審查。它會使用上游服務，建立測試錢包需要網路。發行通道及正式金鑰保持隔離。

## 取得與驗證

1. 登入 GitHub，前往 [Installable MWA test (unofficial)](https://github.com/togekk39/salmon-wallet-android-build/actions/workflows/mwa-test.yml)，選擇指定 run。只下載 `salmon-wallet-unofficial-mwa-test-…apk` 和相同 run 的 `mwa-test-info-…`。前者直接提供 APK，後者包含憑證指紋、SHA-256、來源、工具版本、警告、LICENSE 和 NOTICE。保留 14 天。不要安裝 `unsigned-…`。
2. 在可信電腦上核對下列結果。APK SHA-256 與簽署憑證 SHA-256 是兩個不同值，分別對照此次已核對的提交與執行紀錄。確認簽署者只有一位、APK Signature Scheme v2 與 v3 都通過。
3. 只在測試機暫時允許下載用的瀏覽器或檔案管理員安裝 APK。確認顯示名稱 `Salmon Wallet (Unofficial MWA Test)`、包名 `io.github.togekk39.salmonwallet.mwatest`。安裝完成後關閉該項允許。

```bash
sha256sum salmon-wallet-unofficial-mwa-test-*.apk
apksigner verify --verbose --print-certs salmon-wallet-unofficial-mwa-test-*.apk
aapt dump badging salmon-wallet-unofficial-mwa-test-*.apk
```

## 連接 dApp

- 開啟測試版並使用空白測試錢包。在支援 Android MWA 的 dApp 中選擇 Connect Wallet，再選 Mobile Wallet Adapter 或系統錢包選擇器。若列出多個錢包，選擇有 Unofficial MWA Test 字樣的版本。
- 先確認發起方與請求內容，測試拒絕及返回。只使用測試網與測試資料。不要在測試版核准主網交易或不明簽名。若找不到這個 App，檢查對方是否只支援特定錢包、原廠包名或指定憑證。WalletConnect、瀏覽器擴充套件與專用連結的支援需另行核對。
- 此版本保留上游 `solana-wallet:` 入口與 `salmonwallet:` 等共用 scheme。包名隔離不能防止多個錢包競爭同一連結，建議使用沒有其他錢包的隔離測試裝置。不要刪除既有錢包來排除衝突。
- **每次建置均使用新測試憑證。** 測試私鑰在簽署後立即刪除，不支援日後用另一批測試版覆蓋更新。此 APK 無法覆蓋原廠版或社群正式版，也不應用來長期保存資料。若 dApp 採用指紋白名單，本次指紋只適用這個測試版本。

## 建置與驗收範圍

[獨立工作流程](../.github/workflows/mwa-test.yml) 只接受 [指定的完整 SHA](../config/mwa-test.json)。合併前在本倉庫的 `codex/android-community-release` 分支推送此設定檔的變更時，會產生應要求建置的測試版。合併後可在 main 上手動執行。一般 PR、staging 更新和每六小時排程均不觸發這個測試簽署。

在 Expo prebuild 前套用 [測試識別差異](../tests/mwa/identity.patch)，保留 release 編譯、上游 MWA 檢查及原本的交易安全機制。獨立的唯讀工作使用本次輸出的 Artifact ID，重新檢查包名、標籤、啟動 Activity、MWA 入口、權限、OTA、JS、正式端點、雜湊和簽章。測試版報告保留開發端點警告。正式簽署仍拒絕端點警告與測試版識別。

Android 36 AOSP 模擬器安裝同一份已簽署 APK，在飛航模式驗證首次啟動和重新啟動。另一個獨立簽署、沒有網路權限的 [Android App](../tests/mwa/Probe.java) 使用 PackageManager 查詢 `solana-wallet:` 處理程式，核對不同簽署身分，並要求 Android 開啟指定套件的 MwaActivity。測試沒有提供連線金鑰或連接埠，故不會建立完整 MWA 工作階段。結果僅涵蓋跨 App 探索及啟動。授權、地址回傳、交易簽署與特定 dApp 的相容性須另驗。
