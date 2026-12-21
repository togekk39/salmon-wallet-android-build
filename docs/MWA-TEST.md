# 初始 MWA 版號 3、4 的 Android 實測

**日常更新請依[自動建置和本機簽署手冊](MWA-AUTO.md)。** 下方記錄最初交付的兩個版本及重現驗收方式。手動固定的開發測試輸出不適合日常簽署。

這是獨立的非官方測試版，僅供 Solana Mobile Wallet Adapter（MWA）整合測試。請用全新、沒有資產的測試錢包。**不要匯入現有助記詞或私鑰。** 來源是開發候選，仍有端點警告。建立或在重新啟動後解鎖錢包需要上游網路目錄。正式版簽署與發布維持關閉。

## 安裝與更新

**版號 1、2 已停用。** 在 [Android 36 測試](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50738391832/job/156567726282) 中，版號 1 能離線啟動、連網建立錢包並回到離線首頁，開啟 MWA 時發生 Java VerifyError，未再測第二版。新版從同一上游 SHA 重建，使用[測試通道的 R8 規則](../patches/mwa/03-r8.patch)保留 MWA 類別並停用最佳化重寫。保留 release 編譯、縮減和其餘類別混淆。沒有修改錢包邏輯、密碼學、網路安全或交易確認。

- 向維護者取得已簽署的 `Salmon-MWA-1.5.0-c4.apk` 及核對資料。c4 表示 versionCode 4。新安裝直接用最高版號。c3 僅供從空白裝置驗證 c3 → c4。不要把舊版蓋回新版，也不要安裝 Actions 的未簽署輸入或一次性測試副本。
- 核對[本次紀錄](../tests/mwa-proof/inputs.json)的 `signed` 欄及[固定憑證](../config/mwa-signer.json)。檢查 v2、v3 均通過，只有一位簽署者，包名 `io.github.togekk39.salmonwallet.mwatest`，名稱 `Salmon Wallet (Unofficial MWA Test)`。
- 公開憑證 SHA-256 為 `72f93ce5b571730973014563db7023a821dd42132066a6d5a5e66788b97f7ddb`。APK 檔案的 SHA-256 每版會變。
- 只在測試裝置暫時允許下載用的瀏覽器或檔案管理員安裝 APK，完成後關閉該項允許。已有這個測試通道時，確認畫面是「更新」，保留本機資料。若顯示簽章衝突或要求移除舊版，請停止並核對包名、來源及憑證。**不要先解除安裝或清除資料。** 原廠、Play 與社群正式版的安裝身分各自獨立。

```bash
sha256sum Salmon-MWA-1.5.0-c4.apk
apksigner verify --verbose --print-certs Salmon-MWA-1.5.0-c4.apk
aapt dump badging Salmon-MWA-1.5.0-c4.apk
```

## Samsung A55 與目標 App 手測

1. 在隔離的 Android 測試裝置開啟錢包，建立空白測試帳戶。請依錢包提示自行離線備份。只用 Devnet，不要在測試版存入真實資產。
2. 從支援 MWA 的 Android dApp 選 Connect Wallet，再選 Mobile Wallet Adapter 或系統錢包清單。選取 Unofficial MWA Test。先測拒絕能否返回，再重試。確認發起來源、Devnet 和「僅連線」請求。若有訊息或交易簽署要求則取消。
3. 比對錢包和 dApp 顯示的完整公開地址。鎖定錢包，關閉 App。覆蓋安裝同通道的較高版號，確認鎖定畫面仍在、原密碼可解鎖，回到 dApp 再連線時地址一致。請勿提供助記詞、密碼、授權 token 或畫面截圖。
4. 若找不到錢包，檢查對方是否支援 Android MWA 的 `solana-wallet:`、是否只認原廠包名或憑證。多錢包可能競爭同一連結，另有 `salmonwallet:` 等共用 scheme。WalletConnect、瀏覽器擴充套件與專用錢包連結須另外驗證。

## 更新金鑰與版號

憑證有效至 2059-10-29，alias 固定為 `mwatest`。版號 4 是離線簽署紀錄的起點。後續版號由 `mwa-history` 分支管理。不用編輯 `config/mwa-test.json`、`config/mwa-signer.json` 或覆寫 `tests/mwa-proof`。這幾個檔案保留最初證據與信任起點。備份和簽署方式見[操作手冊](MWA-AUTO.md)。

## 驗收與重現

- 建置工作使用一次性金鑰測試未簽署輸入，兩個暫存副本均不提供下載。
- [交付檔複驗](../.github/workflows/mwa-recheck.yml) 只使用原建置的兩個未簽署 APK、公開 v2/v3 簽章區塊及已核對的雜湊。逐一驗證完整檔案 SHA-256 和 Android 簽章，成功才使用這兩個檔案。此步驟不接觸簽署私鑰。原始輸入過期後，需使用自存輸入及相同配方在本機重現，或重新審核下一組候選。
- 在乾淨 Android 36 AOSP 模擬器驗證離線啟動、冷啟動、[獨立 App 查詢與開啟 MwaActivity](../tests/mwa/Probe.java)。[第二個 Android dApp](../tests/mwa-client/) 使用 Solana Mobile Android clientlib 2.2.1 進行真實 MWA 本機連線、getCapabilities 與 Devnet authorize。只接受預設的測試來源 `https://mwa-test.invalid` 且需顯示未驗證警告。測試拒絕簽署任何交易或訊息。
- [測試流程](../tests/mwa-session.py) 只在建立空白錢包與升級後解鎖時短暫開網，為 Android 設定限上游目錄主機的 HTTPS CONNECT 代理。代理不解密 TLS，也不保證攔截繞過系統代理的所有流量。MWA 連線及授權在飛航模式完成。以 `adb install -r` 升級後比對 UID、鎖定狀態、原密碼解鎖及新授權回傳的公開金鑰。帳戶摘要只保留在一次性模擬器。檢查結果以各次工作紀錄為準，無法推論每一款第三方 dApp 與未來版本的行為。
