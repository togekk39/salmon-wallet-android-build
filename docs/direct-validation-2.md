# Salmon Wallet Android 直接連線版第二輪驗收

此分支尚未通過全部驗收。手機簽署工具會比對公開版本歷史、手機上已簽署的最高版號和目前安裝版本。測試分支不更新版本歷史，也不使用日常簽署金鑰。**請勿把這份來源封包當作手機簽署 ZIP。**

| 範圍 | 可核對的輸入 |
|---|---|
| 建置專案 | [togekk39/salmon-wallet-android-build](https://github.com/togekk39/salmon-wallet-android-build/tree/codex/direct-rpc)，本輪從 `47c7bf2` 起算 |
| 應用程式 | [Salmon-HQ/salmon-wallet-frontend](https://github.com/Salmon-HQ/salmon-wallet-frontend/tree/22c5a0b9311d31cc8f2f57f6ccd553f5d03f87a1) 固定提交 `22c5a0b9311d31cc8f2f57f6ccd553f5d03f87a1`，版本名稱 1.5.0 |
| Android 識別 | `io.github.togekk39.salmonwallet.mwatest`。僅適用於相同套件及簽署身分 |
| 程式與依賴 | [修改檔案](direct-files-2.md) · [後端稽核](backend-dependency-audit.md) · [原始索引](backend-source-index.md) · [改造後索引](direct-source-index.md) · [架構](direct-rpc.md) |
| 本輪修補 | `patches/mwa/07-direct-recovery.patch` 接續既有程式及凍結依賴差異檔。保留 [LICENSE](../LICENSE) 和 [NOTICE](../NOTICE) |

## 連線與資產

- 不再從 Salmon 取得最低版本、遠端網路清單、餘額、歷史、交易組裝、價格、官方頭像或遙測設定。舊 REST 和靜態 API 拒絕絕對網址。Android 建置不注入原先正式、靜態及分析服務的公開參數。歷史原始碼內仍有名稱，外部連結仍可由使用者手動開啟。
- 內建 Solana 主網、Devnet、Testnet 公開 JSON-RPC 與 WSS。Bitcoin 主網、測試網使用 Blockstream 或 mempool.space 的 Esplora。使用者可改為自己的節點。指定清單為空時停止連線。選用服務包括 CoinGecko、Jupiter、Orca Whirlpool、經使用者同意的商家及外部圖像。使用者手動開啟的瀏覽器不在 App 的 UID 防火牆範圍內。
- [公開服務驗證](direct-evidence/current-providers.txt)包含三條 Solana 鏈及四個 Bitcoin 端點的創世識別。CoinGecko 的完整授權、標示及定價頁回傳 403。免金鑰能讀取行情，無法由此判定商業散布權。價格及圖像功能預設關閉。
- 只在隔離的 Solana Agave、Bitcoin Core regtest 與 Esplora 測試帳本移動測試資產。主網只讀取公開鏈資料及未簽署報價。未使用個人錢包、私鑰、助記詞或正式簽署金鑰。不可把測試帳本的發行配置解讀為持有主網資產。

## 測試記錄

### 共享層與相容性

[本輪共享層、實際帳本與行動端回歸](direct-evidence/rc7-chains.txt) · [USDC 及股票代幣](direct-evidence/fork.txt) · [SKR 程式與 IDL 核對](direct-evidence/skr-idl.txt) · [建置工具](direct-evidence/rc7-recipe.txt)

- 本輪指定的共享層測試 980 項通過，7 項跳過。指定行動端測試 151 項通過。跳過項不計入通過。上游原本的單元測試含隔離測試替身，僅供回歸，實際帳本和 Android 測試另列。72 項建置工具測試通過。
- 在獨立 Agave 驗證器測試 429、500、DNS 失敗、逾時、無效回應、錯網、重新訂閱、過期 blockhash 和遺失廣播回應。核對原簽章、餘額與收款，避免再次產生付款。驗證一般 SPL、Token-2022、轉帳費、縮放金額、分散於不同帳戶的來源、已關閉帳戶、獨立 wrapped SOL、ATA 租金和只出現在代幣帳戶的歷史。公開節點若裁剪歷史，仍無法保證完整重建。
- 使用公開 USDC 和 AAPLx mint 原始位元組在本機創世帳本配置測試餘額，實測 1.002003 USDC 與縮放後 0.125 AAPLx。核對原始單位、扣款、收款及實際終局性。暫停、非轉讓或有作用中轉帳鉤子的資產在簽署前拒絕。這不構成對所有證券型代幣的支援承諾。
- Bitcoin Core 與獨立 Esplora 實測 UTXO、父交易識別、PSBT、446 sat 測試手續費、廣播、找零和挖礦確認。保留上游原有的簡化費率。支援替換 Esplora 端點，未把 Electrum 或 Bitcoin Core 管理 API 當成 Esplora。
- 使用真實帳本驗證 Memo 文字及僅收取網路費，並核對原生質押、SKR 和 Token-2022 藏品讀取。只顯示可驗證部位，無法由現有帳本取得完整歷史回報率。Swap 僅接受經嚴格檢查的 SOL／USDC 單一 Whirlpool 路由。曾有報價遭拒，亦有報價通過並在裝置端程式組裝為未簽署交易。沒有向主網提交交換。
- 快照測試實際執行刪除、重設及競爭寫入。圖像測試用 TLS 伺服器確認重新導向的目的地未被連線，且拒收過大、格式不合或權限已撤銷的請求。測試邊界不含所有原生快取與系統服務。

[Bitcoin 追加驗收](direct-evidence/rc7-sendbitcoin.txt)在已確認兩個真實輸入、收款、手續費和找零後，再用 `sendBitcoin` 完成三次付款。唯一允許的節點在授權後移除時，回傳失敗及正確的本機 txid，HTTP POST 次數沒有增加，記憶池為空。另向同一地址送出 200,000 和 300,000 sat，再合併兩個輸入付款 450,000 sat 至 Bech32，找零 49,264 sat，手續費 736 sat，核對兩個原始交易 ID 和最終確認。

### 補充測試與修正

- [NFT 複測](direct-evidence/rc5-collections.txt)先比對已確定的 Metaplex Token Metadata 程式和 SHA-256，將相同 BPF 程式載入隔離驗證器。實際建立傳統 SPL NFT、轉給另一個帳戶，確認原持有人不能再銷毀。接收人簽署銷毀後，供應量為 0，版本帳戶和 ATA 已關閉。[初測](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50858578646)原先誤以為 metadata 帳戶也會消失。這個版本保留 1 位元組未初始化資料及 10,000,000 lamports 費用。複測核對了帳戶所有者、資料、金額、不可執行屬性和另外兩個已關閉帳戶。
- [源碼及依賴](direct-evidence/rc7-app-review.txt)採用套用全部應用程式修補後的實際鎖定檔，再做凍結安裝。共享層、Android TypeScript 都通過。pnpm 完整及正式依賴稽核均無已知警示。Gitleaks 對應用原始碼提出 10 筆 generic-api-key 警示。逐檔與固定上游提交比對，全部為未被更改的測試檔，命中 token account、mint 等測試欄位。沒有將原始命中值公開。套件資料庫及字串掃描無法證明所有相依套件、原生碼、建置工具和未經測試的路徑都沒有漏洞或惡意程式。
- [原先本機測試](direct-evidence/local-coverage.txt)在解壓的工作目錄中執行。後續核對 SHA-256 發現該目錄沒有套用依賴修補，故只保留為原版對照，不用來認定候選版通過。遠端原先 4 組 Jest 螢幕測試載入失敗，[單獨重現](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50860511824)後定位到 react-native-svg 所載入的 ESM 版 css-what。保留升級的 8.1.0，僅將此套件加入 Jest 的轉譯清單。沒有調低門檻或刪除案例。[四組 87 項重跑](direct-evidence/svg-screens.txt)均通過。
- [公用 Devnet](direct-evidence/devnet-failure.txt)測試水龍頭未能提供測試資產。實際轉帳使用 Agave 和 Regtest，另保留公用網路唯讀查驗。測試在一次性的 AOSP 33 映像安裝限回環地址的測試憑證，測試環境銷毀後不保留。沒有更改 Release 的 Android 信任設定、停用 TLS 驗證或要求使用者安裝憑證。
- [指紋設定](direct-evidence/bio-enrollment.txt)和[錢包解鎖](direct-evidence/bio-device.txt)在 AOSP 模擬器使用虛擬指紋，與實體感測器和 Solana Mobile Seed Vault 為不同測試範圍。MWA 授權亦不等於已驗證任意 dApp 的簽署請求。

### 測試範圍與判讀

- [比對來源及本機測試](direct-evidence/rc7-preservation.txt)使用 `scripts/verify-direct-preservation.py`。從匯出檔取出 43 個安全儲存、加密、Seed Vault、MWA、QR 與收付款相關程式，另比對 LICENSE 及 NOTICE。這些檔案與基準相同，呼叫端及執行環境仍會影響行為。共享層 17 組 289 項回歸通過，與前述測試有重疊。
- 上一次裝置驗收發現兩項傳送問題。關閉報價時，部分餘額介面缺少原幣顯示。Bitcoin 在本機完成地址驗證後，使用者有時仍不能繼續。修正原幣顯示後，改用當前地址對應的判斷結果控制按鈕。另測試快速更換地址時，不沿用舊地址的結果。
- [手機完整回歸](direct-evidence/rc7-mobile.txt)套用程式修補後，上游原有測試曾有 48 項不符合新行為。直連測試在 `tests/mobile` 調整舊有服務、可見金額、地址、遙測與設定等判斷，保留原始版獨立檢查。隔離執行 140 組 1,057 項均通過，四項覆蓋率 81.33%、71.03%、73.50%、82.86%。另在本機重跑同樣 1,057 項。結果不能相加。
- [共享層首次完整重跑](direct-evidence/rc7-legacy-shared.txt)在直連應用上保留舊 API 及遙測等原測試預期，21 個檔案共 191 項失敗、3,793 項通過、14 項跳過。`tests/shared/direct-contracts.patch` 針對 21 個測試檔重寫已變動的契約，包括停用舊服務、鎖定可用網路、行情歸屬、隱私、以本機交易取得簽章及離線拒絕付款。先前會驗證舊遠端服務輸出、模擬 HTTP 或要求發送遙測的案例，已替換為直連條件，測試集合和分母有變。原始上游套件由 `scripts/check-upstream.sh` 在套用程式修補前另跑。測試輔助程式採用暫存檔並禁止非預期 HTTP 請求，不提供虛構鏈上回應。真實節點與帳本驗證另列。
- 原始碼封包包含 `tests/direct/upstream-unit.patch` 的初始測試調整。其他測試差異及測試工具在建置專案的 `tests/mobile`、`tests/shared` 和 `tests/chain`，不會被打包成 Android 執行碼。所有測試摘錄僅保留摘要，排除原始日誌、畫面、實際測試錢包資料及私密欄位。

#### 共享層覆蓋率與獨立驗收

- [純單元測試](direct-evidence/rc7-shared-unit.txt)雖有 4,066 項通過，覆蓋率仍低於原有四項下限 86%、79%、85%、87%，該輪失敗。[首次納入實際帳本](direct-evidence/rc7-shared-first-ledger.txt)又發現隱私測試使用了錯誤的 PNG 相對路徑。修正後[重跑帳本](direct-evidence/rc7-shared-ledger.txt)通過 4,073 項，再補上 27 項節點資料和權限檢查，[重跑結果](direct-evidence/rc7-shared-final.txt)為 4,100 通過、11 跳過。沒有調降門檻，沒有將上述各次結果相加。
- 上述 11 項包括原有 7 個只有註解的 Bitcoin 跳過案例及 4 個需要另行開啟的 Solana v1 案例。Bitcoin 使用 `tests/shared/bitcoin-live.patch` 透過實際交易及上鏈後讀回的結果補齊。公開 Testnet 僅讀取過去的區塊與交易，廣播失敗、找零、合併輸入和 Bech32 收款使用 regtest。[首次合併執行](direct-evidence/rc7-shared-bitcoin-attempt.txt)的 Bitcoin 測試組初始化失敗，後續採用可直接解析的 TypeScript 匯入並從帳本程式產生輸出型別。[獨立 Bitcoin 及 Solana 測試](direct-evidence/rc7-sendbitcoin-final.txt)也保留原有跳過數字。
- [最後一次完整量測](direct-evidence/rc7-shared-bitcoin.txt)有 271 個測試檔、4,107 項通過，另 3 個檔案、4 項 v1 測試在此工作跳過，另行執行。陳述式、分支、函式、行覆蓋率分別為 89.47%、83.23%、89.50%、91.12%。前幾次 Vitest 4.1.12 與報告套件 4.1.11 混用會產生警告。本次僅在一次性測試工作核對官方套件的 SHA-256、檔案清單及逐位元組差異，使用一致的 4.1.12 版本。應用程式、建置依賴鎖檔和覆蓋率門檻沒有變動。日誌的 `Observed NetworkError` 是全文關鍵字命中，測試名稱本身包含 `isNetworkError()`，沒有失敗的測試或未處理的測試錯誤。
- [另行執行的四項 Solana v1](direct-evidence/rc7-v1.txt)完整執行上游的三個測試檔，4 項全數通過。使用只監聽本機的 Agave 4.5.0 獨立創世帳本，涵蓋兩種未簽署預覽、v1 付款與大於 1,232 位元組的 v1 dApp 核准。獨立查帳確認兩筆各 1,000,000 lamports 的交易，金額不含手續費。並未使用公開 Devnet 的資產。

### Android 建置與檔案核對

[建置工作](direct-evidence/rc7-build.txt) · [本機 APK 核對](direct-evidence/rc7-apk.txt) · [排程共用的品質檢查](direct-evidence/rc7-quality.txt)

本輪 APK 使用 [87e04d2](https://github.com/togekk39/salmon-wallet-android-build/commit/87e04d2f521dd5310f2939a14783d3df11a7a5a7) 建置。c7 是測試用版本碼，和第一輪 c7 的位元組不同。不能以檔名或相同版本碼判定為同一份檔案。分支的額外測試調整不改變下列 APK。

| 測試建置產物 | 位元組 | SHA-256 |
|---|---:|---|
| c7 Release，未簽署 | 141,061,455 | `d32b4ce08da858b87eb5c99fcb77d1dade45cf04834ef95606414bd3b32724f6` |
| c7 Debug，開發用憑證 | 179,500,003 | `320c63fdbf1499472887f024a2cad4ea4fdea7f276d32b7ec707491e53699c5c` |
| [c8 Release，未簽署](direct-evidence/rc7-c8-compile.txt) | 141,061,451 | `a1f137d3f88f29747a6f7e167cc05ab77fdd389aed848faa97976a73c74acc7b` |

- 重新下載 14 份分段，逐一檢查 GitHub 公開產物 SHA-256、大小、內容路徑、組合後 APK 的 ZIP CRC 和建置紀錄摘要。Release 含 arm64-v8a、armeabi-v7a、x86、x86_64。Debug 含 arm64-v8a 及 x86_64，由 apksigner 驗證 v2 測試簽章。
- Release 清單的最低 API 為 24，目標 36。已核對原套件名稱、MWA 入口、備份關閉、未提供自訂網路安全設定、無明文允許或偵錯旗標。對 Hermes、DEX、其他封裝內容檢查 7 個停用服務標記，沒有命中。仍有 debug、localhost、Devnet、Testnet 字串警示，不能僅靠字串斷定實際流量。另有實際裝置 UID 範圍測試。
- [自動建置輸入的上游品質檢查](direct-evidence/rc7-quality.txt)包含依賴覆蓋後、套用應用程式修補前的安全、型別、lint、覆蓋率及檔案變更核對，並單獨套用 12／24 詞差異做回歸。139 組 1,053 項手機測試通過，陳述式、分支、函式、行覆蓋率分別為 82.00%、71.76%、74.07%、83.44%。不是對完成改造後所有功能的端到端覆蓋率。套用應用程式修補後的數據另列於共享層和 Android 實測。

### 實際 Release 流量與離線帳戶

- [Android 36 網路與斷網複測](direct-evidence/rc7-network.txt)先確認連續五次無預設網路，首次安裝、重啟、新建錢包及收款 QR 都正常。只允許獨立代理和回環介面，開放 RPC 後顯示新餘額。觀察到 2 條 Solana 主網 TLS 連線有回應，Salmon、其他未獲允許的連線與 IPv4／IPv6 額外外連攔截數均為 0。再斷網重啟和解鎖，快照時間、地址、QR、匯入及設定入口可用。
- [離線多帳戶](direct-evidence/rc7-accounts.txt)測試新增一個公開唯讀地址、切換、重新命名、強制停止、解鎖、核對仍為同一帳戶，再切回原錢包、刪除唯讀測試帳戶及重新解鎖。[生物辨識](direct-evidence/rc7-biometric.txt)驗證 Android Keystore 與註冊的虛擬指紋能在離線冷啟動解鎖，未輸入密碼。兩項均無觀察到外連。
- [節點管理](direct-evidence/rc7-settings.txt)新增與保存 HTTPS/WSS、停用自動切換、空清單拒絕預設節點、測試延遲與健康、編輯主要節點、拒絕錯網、加入備援並設為主要節點。這個案例刻意讓 Mainnet 和 Devnet 都能回應，以測試 genesis 不符時的拒絕行為。
- UID 觀察涵蓋測試時段中的直接連線與測試 App 的保留日誌標記，並未解密公網 TLS，不能辨別所有 DNS、系統服務代理、外部瀏覽器、日誌輪替或未執行的分支。未觀察到隱藏後端並不保證沒有惡意程式。

### 裝置端實際付款、遷移與 MWA

[同一份 c7 的八項 Android 工作](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50876802553)全部成功。包括上述網路、帳戶、生物辨識、設定和以下四組。測試在隔離模擬器上暫時簽署 Release 副本。安裝的測試副本與待簽署的原檔有不同雜湊。

| 項目 | 觀察到的結果 |
|---|---|
| [SOL 付款](direct-evidence/rc7-payment.txt) | 僅放行裝置回環介面。匯入公開測試向量，顯示 0.01 SOL 及 1.234567 SPL。核對審閱畫面金額、地址、網路及手續費。確認後在本機 Agave 上僅收到一筆 0.001 SOL，費用為 5,006 lamports。觀察到 8 條 RPC、1 條訂閱連線。斷網再解鎖仍能看到快取時間。 |
| [Bitcoin 付款](direct-evidence/rc7-bitcoin.txt) | 原路徑的測試帳戶有一個已成熟的 50 regtest BTC 輸出。只透過指定的 Esplora，審閱 0.001 BTC，實收 100,000 sat、付費 446 sat。比對付款人、找零及唯一的已挖礦交易。觀察到 5 條本機 HTTPS 連線。 |
| [舊 Bitcoin 帳戶](direct-evidence/rc7-migration.txt) | 歷史 c6 準備階段需放行舊網路目錄。拒絕分析，匯入公開測試向量後關閉目錄。保留 UID 升級至 c7，原密碼可解鎖且仍能讀取相同測試地址的 50 regtest BTC。再次完成上述交易與斷網驗證。每次使用獨立帳本。 |
| [MWA 覆蓋更新](direct-evidence/rc7-upgrade.txt) | 獨立 Android 用戶端探索及連線，查詢能力與 Devnet 授權。從舊版更新後保留 UID、原密碼、鎖定狀態和同一帳戶，重新取得授權。另核對全新錢包預設 24 詞、可選 12／24 詞。 |

[另一次 c6 到 c7](direct-evidence/rc7-mwa.txt)和 [c7 到 c8](direct-evidence/rc7-c8-upgrade.txt)均完成相同的原帳戶與授權檢查。c8 建置為 [1635094](https://github.com/togekk39/salmon-wallet-android-build/commit/1635094e791fd18348fdab265b1bf455fad7f26c)，已比對兩版 Android 程式、鎖檔修補及建置流程一致。前一次建置下載 Foojay 解析器失敗，未修改來源鎖定值，後續工作成功。每對相鄰版本均以相同的一次性測試憑證驗證。沒有以使用者的金鑰進行簽署，沒有把兩次升級視為同一台實體手機連續升級的證據。Android MWA 測試不會向 dApp 簽出交易或訊息。

### 上游相容性

[修補重放](direct-evidence/rc7-upstream.txt)以 Git 物件及獨立索引核對兩個完整檔案樹。`scripts/preflight-direct.py` 在執行任何依賴安裝或上游程式前檢查來源類型、套件管理設定、鎖檔的完整差異，再逐一核對 Android 建置輸入。僅做事前檢查，不會改寫工作目錄或版本歷史。

- `22c5a0b9311d31cc8f2f57f6ccd553f5d03f87a1` 的 c7 和 c8 修補都能重放。與 c6 同一基準。
- 檢查時上游 [staging](https://github.com/Salmon-HQ/salmon-wallet-frontend/compare/22c5a0b9311d31cc8f2f57f6ccd553f5d03f87a1...d8ca47db6d9e4d16091184f1c94b98623c515765) 已到 `d8ca47db6d9e4d16091184f1c94b98623c515765`，同樣顯示 1.5.0。GitHub 比較清單到達 300 筆上限。完整樹從 2,798 到 2,885 個路徑，1,047 個路徑有差異，其中新增 293、刪除 206。舊鎖檔修補可以套入部分相同內容，但產生的完整差異已變動，校驗拒絕。助記詞建立畫面與直連程式亦無法套用，包含已移動的 Solana 帳戶模組、餘額及發送流程。後續依賴這批修補的檢查無法進行。沒有對此新上游執行套件安裝，也沒有把舊提交的 APK 標示為新上游版本。
- 既有主分支 [追蹤工作](https://github.com/togekk39/salmon-wallet-android-build/actions/workflows/track-upstream.yml)為啟用中，UTC 每六小時的第 17 分鐘排程，實際啟動時間由 GitHub 決定。主分支尚未切換到直連版。即使正式排程偵測到這次上游異動，也須重新核對相容性，不能略過檔案差異或使用舊版號假冒新版。建置失敗時不登記版號。

### 版本與手機簽署

[手機簽署工具原始驗證器](direct-evidence/phone-checks.txt)實際讀取 c6 官方工作產物及獨立歷史摘要，驗證 ZIP、APK、清單及 18 組計數器比較。沒有匯入金鑰。手機驗證器要求 `previousCode + 1 == versionCode`，候選版號也必須大於本機簽署紀錄和現有安裝兩者的最大值。

| 既有最高版號 | 可接受的下一份正式包 |
|---|---|
| c6 或之前 | 正式 c7，在 c6 上實測覆蓋後才能登記 |
| c7 | 正式 c8。必須先有正式 c7 的驗收及記錄 |
| c8 以上 | 必須有更高的正式版號，並且原簽署憑證一致 |

排程程式已在分支加入連續版號遷移。即使上游提交不變，從正式 c6 也會先規劃 c7。成功記錄後下次才規劃 c8。若驗證失敗，歷史維持在前次成功版號。達到 c8 後回到原有的上游變更或手動重建條件。新上游若不能套用差異或未通過品質檢查，必須停止發行。不能改寫手機紀錄、解除安裝錢包、跳號或以臨時憑證取代原來的簽署金鑰。

[獨立下載檢查](direct-evidence/rc7-phone-inputs.txt)讀回 GitHub 原始產物、產物摘要、工具資訊及 APK。再使用 [候選檔驗證器](../tests/phone/candidate.py)核對兩個工作記錄、提交、測試完成狀態與 Android 升級實際使用的雜湊。執行[原手機工具的本機讀回](direct-evidence/rc7-phone.txt)時，`BundleCheck.read`、`ApkPolicy.check` 和 `Records.newer` 接受 c6 到 c7、c7 到 c8 的格式和計數器。只使用含 `isolatedFormatTest` 標記的臨時格式測試檔，完成即刪除。

此測試沒有替 c7、c8 建立正式歷史，亦未通過這兩版的正式來源驗證、使用者原金鑰簽署或個人手機的安裝檢查。手機必須能從獨立可信來源核對正式工作和實際 ZIP 雜湊。不要把本機封裝、測試分支產物或程式碼 ZIP 當作 `MWA-verified-…` 使用。原金鑰仍由使用者離線保管。

## A 至 E 驗收

範圍為上述固定提交及 c7 Release。A、B、D、E 在 Android 模擬器觀察，C 將相同共享程式連到隔離帳本注入網路故障。沒有用代理伺服器偽造交易、餘額或簽章。斷線、錯誤碼和無效回應屬故障注入。

| 驗收 | 狀態 | 實測範圍 |
|---|---|---|
| A 封鎖 Salmon | PASS | [離線啟動及建立、匯入、收款](direct-evidence/rc7-network.txt)和[真實 SOL 及 SPL 餘額、審閱、簽署、唯一入帳](direct-evidence/rc7-payment.txt)。舊 c6 的準備流量不列入。 |
| B 僅允許指定節點 | PASS | [主網唯讀](direct-evidence/rc7-network.txt)、[指定 Solana](direct-evidence/rc7-payment.txt)、[指定 Esplora](direct-evidence/rc7-bitcoin.txt)各用獨立測試環境。無報價仍顯示原幣。[額外故障驗證](direct-evidence/rc7-chains.txt)確認價格故障及撤銷權限不影響核心餘額。 |
| C 節點故障 | PASS | [實鏈故障注入](direct-evidence/rc7-chains.txt)與[錯網設定](direct-evidence/rc7-settings.txt)涵蓋列出的八種失敗。付款回覆遺失時檢查鏈上唯一性。沒有逐項在實體手機注入。 |
| D 離線 | PASS | [快取時間及 QR](direct-evidence/rc7-network.txt)、[增刪及切換帳戶](direct-evidence/rc7-accounts.txt)、[生物辨識](direct-evidence/rc7-biometric.txt)和付款後斷網重開。 |
| E Release 流量 | PASS | [實際 UID 防火牆](direct-evidence/rc7-network.txt)和兩條鏈付款觀測內，沒有 Salmon、未允許連線或額外的直接封包。僅涵蓋已執行場景和保留的日誌。 |

## 各階段結論

PASS 僅指固定版本和列出的實測範圍。已知不相容列 FAIL。缺乏必要設備或外部證據列 BLOCKED。完整發行條件尚未達成。

| 階段 | 狀態 | 範圍及尚缺項目 |
|---|---|---|
| 1 依賴稽核 | PASS | 建置端、共享套件、Android 與外部服務對照，包含舊路徑及保留的手動外連。 |
| 2 直接連線 | PASS | 既有帳戶介面注入鏈別供應者。舊 client 禁止傳輸。核心服務無須自建伺服器或 API Key。 |
| 3 Solana | PASS | SOL、SPL、所列 Token-2022、USDC、AAPLx、本機驗證器及公開節點核對。裁剪歷史、未知擴充和所有發行人日後變動超出覆蓋範圍。 |
| 4 節點管理 | PASS | Android 設定、排序、編修、刪除、健康與錯網，實際傳輸的限流、切換、節點限制、重試和訂閱測試。 |
| 5 本機交易 | PASS | 裝置端軟體錢包經審閱、本機簽署與確認。Seed Vault 的實體驗收另列第 9 階段。 |
| 6 Bitcoin | PASS | Esplora、Core regtest、舊路徑還原、覆蓋更新及隔離帳本實際付款。費率為原有估算，沒有新增 Electrum 協定。 |
| 7 報價與 Swap | BLOCKED | 選用報價、失效降級、拒絕未知路由及單一 Whirlpool 組裝有證據。僅測未簽主網交易，CoinGecko 授權與標示條款仍未核實。 |
| 8 隱私 | PASS | 限於設定、預設關閉服務、撤銷權限、TLS 圖像與快照、已執行的 Release 流量和保留日誌。不涵蓋 OS 全部快取及未執行路徑。 |
| 9 既有功能 | FAIL | 保留建立、匯入、多帳戶、生物辨識、QR、MWA 連線及所列 Solana Pay 回歸。舊索引支援的藏品、收益歷史和交換路由仍不完全等價。實體 Seed Vault 另為 BLOCKED。未找到上游獨立 NFC 模組，未宣稱已驗收 NFC 或任意 dApp。 |
| 10 強制驗收 | PASS | 上表 A 至 E 的實測和兩種 APK 建置均通過。此結論不取代第 7、9 階段或正式更新來源驗證。 |

### 舊版資料和功能的已知差距

- 原始 [nft-transfer.ts](https://github.com/Salmon-HQ/salmon-wallet-frontend/blob/22c5a0b9311d31cc8f2f57f6ccd553f5d03f87a1/packages/shared/src/api/services/nft-transfer.ts)由伺服器依藏品類型提供交易。直接版實測的傳統 SPL NFT 可以轉移和銷毀。可編程藏品需解析使用權規則、核對 token record 與額外帳戶。壓縮藏品另需可驗證的葉節點及 Merkle 證明，僅查普通 Token Account 無法重建完整持倉。缺資料時不簽署，原有地址不變。不要從藏品清單缺項推論資產已不存在。
- 原始 [skrView.ts](https://github.com/Salmon-HQ/salmon-wallet-frontend/blob/22c5a0b9311d31cc8f2f57f6ccd553f5d03f87a1/packages/shared/src/powerups/skr/skrView.ts)在有伺服器提供的年化收益率時換算單日估值。單次 RPC 部位無法證明完整歷史收益率，直接版僅列出可核對的部位。Swap 只接受已列出的兩個 mint 及指定程式，不會為追求路由涵蓋率而信任第三方序列化指令。

## 發行判定

- [正式分支及上游狀態](direct-evidence/rc7-state.txt)記錄查驗時間、原排程是否啟用以及最後一份已登記的正式產物，為 [c6 工作 50799928419](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50799928419) 的產物 17439033660。新上游修補重放為 **FAIL**。自動建置整合、下一份正式驗證 ZIP 與個人手機原金鑰覆蓋安裝為 **BLOCKED**。本分支沒有改寫正式版本歷史或啟用另一個排程。
- 實體 Seed Vault 裝置與 CoinGecko 完整條款尚未提供，兩項保留未驗收。模擬器指紋、靜態來源比對和 HTTP 可用性不能替代這兩項驗收。未使用個人金鑰。安全掃描及測試無法保證不存在後門、木馬或未知漏洞。
- 若原排程日後成功產生其他版本，必須重讀當時的已登記版本、手機簽署記錄和安裝版號，重新驗證相鄰升級。這份結果不適用於不同 APK 雜湊。

## 本機重放與公開證據

在建置專案目錄使用 Git、Python 3.11 以上版本和專案建置工具。`work/upstream` 應為完整指定提交的 Git 檢出。下面的來源重放使用獨立工作目錄，匯出路徑必須尚未存在。兩次 Git 封裝若時間不同，ZIP 的雜湊可能不同，另比對 Git 樹及各檔內容。來源樹為 `dda8e6c5375b2dc56ac2340f4e48158be46b0b4b`，共 2,810 個檔案。

```bash
pin=22c5a0b9311d31cc8f2f57f6ccd553f5d03f87a1
python3 -I scripts/preflight-direct.py work/upstream "$pin" --code 7
python3 -I scripts/preflight-direct.py work/upstream "$pin" --code 8
python3 scripts/check-direct-tree.py --source-zip /tmp/salmon-direct-review.zip
python3 -I scripts/verify-direct-preservation.py /tmp/salmon-direct-review.zip
python3 -m unittest discover tests -p 'test_*.py'
```

[證據與工作對照](direct-evidence/rc7-jobs.txt)含 26 個實際工作連結的核對結果。完整 Git 檢出可用 `python3 -I scripts/verify-direct-jobs.py` 配合 GitHub CLI 唯讀查核。檢查工作所屬倉庫、分支、事件、提交祖先、已選定的 Android 輸入與 GitHub 回報的成功或失敗結論。保留三次失敗結果。此項檢查本身不驗證日誌每一句內容，也不授予更新資格。

建置工具、來源、帳本、Android 映像、執行步驟與工作權限見 [分支工作流程](../.github/workflows)。`direct-build.yml` 與 `direct-step.yml` 對應上述兩次建置。`direct-device.yml` 執行八種裝置情境。`direct-shared.yml`、`direct-mobile.yml` 及 `direct-v1.yml` 分別列出三種測試環境。各摘要第一行如有 GitHub 連結，可連回原執行工作。GitHub 產物和原始日誌有保存期限。測試原始錢包、輸入及敏感日誌不隨文件交付。
