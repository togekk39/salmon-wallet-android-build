# 第三輪 Android 直連版驗收

[Draft PR #4](https://github.com/togekk39/salmon-wallet-android-build/pull/4) · [檔案清單](direct-files-3.md) · [架構及服務限制](direct-rpc.md) · [依賴稽核](backend-dependency-audit.md) · [上輪紀錄](direct-validation-2.md)

## 本輪輸入

| 項目 | 可核對的值 |
|---|---|
| 應用程式 | [Salmon-HQ/salmon-wallet-frontend staging](https://github.com/Salmon-HQ/salmon-wallet-frontend/tree/7400656b72a9a9bd58364e3165eb5b5c24dd8bcb) · `7400656b72a9a9bd58364e3165eb5b5c24dd8bcb` |
| 升級起點 | 已登記 c6，來源 `22c5a0b`，工作 [50799928419](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50799928419)，產物 17439033660 |
| 候選 c7 | [建置 50906309194](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50906309194) · `93b786daa9f2f67d0ee7dc7adc6b6fdeea9bfc58` |
| 候選 c8 | [建置 50906357397](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50906357397) · `245e78f00e3e8f31ac9a398987c2d3a13074c282` |
| 套件 | `io.github.togekk39.salmonwallet.mwatest`，版本名稱 1.5.0，兩份候選分別使用 7 和 8 |
| 原始碼封裝 | [來源重放及檔案群組比對](direct-evidence/rc8-upstream.txt) · Git 樹 `d348d66b407e342cddad07e112ec9e61bddf8259` |

## 解決的相容性問題

- 上游由 2,798 個追蹤路徑變為 2,885 個。核對完整 Git 樹，找出 1,048 處異動，含 293 處新增及 206 處刪除。更新模組路徑、網路及簽署介面、助記詞暫存與 12／24 詞選擇。移動的畫面測試一律先確認檔案存在。c7、c8 的修補重放和依賴差異逐位元比對均通過。
- [第一次鎖檔掃描拒絕](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50895017248/job/157100690842)指出 [GHSA-rwwr-mcmf-whxp](https://github.com/advisories/GHSA-rwwr-mcmf-whxp)。本輪來自 [7400656 的上游更新](https://github.com/Salmon-HQ/salmon-wallet-frontend/compare/d8ca47d...7400656) 已包含 `plist 5.2.1` 和 `@xmldom/xmldom 0.9.12`。保留上游範圍並驗證 `simple-plist` XML 讀寫。針對 [PR 全依賴稽核](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50905008907/job/157134838234)攔下的 [GHSA-wp8c-jm64-5g84](https://github.com/advisories/GHSA-wp8c-jm64-5g84)，統一使用 `parse5 8.1.1`，並測試 HTML 字元實體讀寫。全依賴及正式依賴均要求零公告，保留原有阻擋條件。
- [先前的 APK 拒絕紀錄](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50893708903/job/157096198652)指出上游新增的商店最低版本查詢仍被共用入口匯出。將讀取程式移回未掛載的商店模組，建置前阻擋意外重新匯入。保留原商店測試與 APK 的停用端點檢查。當時的字串命中本身無法證明有實際連線。
- [c8 首次作業](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50898086926/job/157111202367)未能從 Gradle 外掛庫取得 Foojay。另有 [Maven 回傳 429](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50898037608/job/157134546266) 導致獨立 dApp 建置停止。補強 c7 來源和嘗試次數檢查，對明確的暫時性下載問題限次重試。所有重試仍使用原來的 Gradle、儲存庫及驗證條件。兩份候選共用 Android 程式、鎖檔和建置腳本。
- [原始碼檢查](direct-evidence/rc8-app-review.txt)比對匯出的 2,899 個檔案。Gitleaks 指出 10 筆疑似 API 金鑰，全部命中上游原有測試行，包含兩個因其他理由改過的測試檔。沒有輸出命中內容。建置專案另以 Gitleaks 掃描，沒有命中。Actionlint 和 ShellCheck 通過。掃描涵蓋已知規則及當時的公告，不能保證絕無後門或未知漏洞。

## 功能與證據

| 項目 | 觀察結果 |
|---|---|
| 依賴與上游 | [上游品質](direct-evidence/rc8-quality.txt) · [建置流程品質](direct-evidence/rc8-c8-quality.txt) · [建置測試](direct-evidence/rc8-recipe.txt) · [模組載入](direct-evidence/rc8-screens.txt)。上游 Android 147 組、1,103 項，獨立畫面 4 組、87 項，建置工具 72 項。各組有重複覆蓋，數量分列。 |
| 直連版 Android | [148 組、1,109 項](direct-evidence/rc8-mobile.txt)。語句、分支、函式、行覆蓋率分別為 81.89%、71.39%、73.78%、83.50%。 |
| 共享層 | [282 組、4,219 項通過](direct-evidence/rc8-shared.txt)。覆蓋率分別為 87.68%、81.86%、86.83%、89.40%。測試中的 NetworkError 字樣仍保留在摘要。一般執行另外跳過四個選用鏈上案例。 |
| 獨立交易驗證 | [Agave 4.5.0 實測](direct-evidence/rc8-v1.txt)執行上述四個案例和網路表隔離，共五個。獨立讀回兩筆 v1，扣除手續費各 1,000,000 lamports。 |
| 服務可用性 | [七個節點實際讀取](direct-evidence/rc8-public.txt)確認 Solana 主網、Devnet、Testnet 及兩家 Bitcoin Esplora 的主網與 Testnet 身分。公共節點的可用性會隨地區和流量變動。 |
| SOL、SPL 與 Bitcoin | [完整整合紀錄](direct-evidence/rc8-chains.txt)含帳戶還原、Esplora 與 Bitcoin Core regtest 實際入帳、ATA 及非 ATA 資產、Token-2022 手續費與限制、代幣歷史。將公開的 USDC、AAPLx mint 資料置入獨立驗證器，在本機模擬、簽署、廣播並確認。 |
| 藏品 | [實際鏈上程式測試](direct-evidence/rc8-chains.txt)用核對過雜湊的 Metaplex、Bubblegum 及 SPL 程式本機鑄造、轉移及銷毀傳統原版、無額外規則的可編程原版及壓縮 V1。確認錯誤葉節點、持有人和過期證明均被拒絕。證明來自實際測試樹，沒有將主網 DAS 供應商的索引完整性列為已驗收。 |
| SKR | 讀取兩次不同 slot 的真實公開部位，核對快照保存、刪除及過時寫入拒絕。股數變更、守護者失效及七日門檻另用算術單元測試覆蓋。本輪沒有經過七個自然日，也不回填使用者從未觀察過的舊服務明細。 |
| Swap | 八個即時請求中有六份單池提案通過獨立線上報價與交易解碼，涉及 SOL ↔ USDC、SOL → JUP、JUP ↔ USDC。另有兩份多段路由被拒絕。檢查未簽署欄位、付款人、程式、輸入、輸出、滑價和費用，未對主網簽署或送出。 |

以上所有實際資產移動僅使用隔離測試帳本。硬體橋接的檔案比對和回歸測試不能代表實機 Seed Vault。CoinGecko 回傳市場資料也無法證明有散布權。

## Android Release 驗收

[八個獨立裝置情境](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50915075999)使用 c7 同一份未簽署輸入。Android 測試各自使用臨時憑證。API 36 測公開節點、設定、帳戶、虛擬指紋和更新，API 33 用迴路 TLS 連到實際測試鏈。使用模擬器，不取用個人手機資料。

| 驗收 | 結果 | 實測 |
|---|---|---|
| A 封鎖 Salmon | PASS | [冷啟動、建立及匯入](direct-evidence/rc8-network.txt)、[SOL 和 SPL](direct-evidence/rc8-payment.txt)、收款 QR、確認畫面、密碼簽署和入帳。全部對外連線受限時仍能進入首頁。 |
| B 只允許指定 RPC | PASS | [自訂節點](direct-evidence/rc8-settings.txt)測增刪、編輯、主備、錯網和延遲。清空自訂清單後沒有連回公共節點。另測僅准許所選鏈，無報價仍可付款。 |
| C 故障處理 | PASS | [實際節點和網路故障測試](direct-evidence/rc8-chains.txt)涵蓋 429、500、逾時、DNS、WebSocket 斷線、無效回應、錯網及 blockhash 過期。遺失回應仍按原交易識別確認。故障注入在整合環境，錯網也在裝置測試。 |
| D 離線 | PASS | [管理帳戶](direct-evidence/rc8-accounts.txt)含新增唯讀地址、改名、切換及刪除。驗證 [Keystore 及虛擬指紋解鎖](direct-evidence/rc8-biometric.txt)、收款畫面、重啟後保留的餘額和更新時間。 |
| E 實際流量 | PASS | [主網唯讀](direct-evidence/rc8-network.txt)觀測到兩個主網 RPC TLS 連線。Salmon、未允許目的地、代理之外攔下的 IPv4 及 IPv6 封包均為 0。付款測試僅連到本機指定服務。檢查了保留的裝置日誌，結論限於觀察期間和情境。 |

[Solana](direct-evidence/rc8-payment.txt) 先以 0.01 SOL 和 1.234567 SPL 入帳，錢包只送出一次 0.001 SOL，手續費 5,006 lamports。[Bitcoin](direct-evidence/rc8-bitcoin.txt) 及 [舊版資料移轉](direct-evidence/rc8-migration.txt) 分別以新匯入、既有 c6 升級測試，原衍生路徑均讀得 50 regtest BTC。兩次各自的隔離帳本都確認收款 100,000 sat、手續費 446 sat、找零正確且只有一筆付款。

## 建置、MWA 及覆蓋更新

| 檔案 | 結果 | 位元組 | APK SHA-256 |
|---|---|---:|---|
| [Debug c7](direct-evidence/rc8-apk.txt) | PASS，測試憑證 v2 | 179500003 | `153f7b4f4a694eed5ab119f480a380333e4eeb8260bac429f94aea575d2b2c9b` |
| [Release c7](direct-evidence/rc8-build.txt) | PASS，未簽署 | 141092075 | `be543439c2e2ff6337b8d059add3b7c6e421e039b41abb81ecdaa40558fcdb48` |
| [Release c8](direct-evidence/rc8-c8-compile.txt) | PASS，未簽署 | 141092071 | `b8d367e1fe1d18c9118aeeaf54d427a0a2e753f04e2572f11296bc8b3d7b080a` |

- [c6 → c7](direct-evidence/rc8-mwa.txt)、[獨立覆測](direct-evidence/rc8-upgrade.txt)和 [c7 → c8](direct-evidence/rc8-c8-upgrade.txt) 均在各自的模擬器內使用同一張臨時憑證簽署更新前後的副本。每次升級保留 UID、原密碼鎖和帳戶。獨立測試 dApp 完成 Android 派送、MWA 本機連線、能力查詢、Devnet 授權，升級後授權相同帳戶。全新安裝驗證預設 24 詞及 12／24 詞切換。MWA 連線測試未要求簽署 dApp 訊息或交易。
- c8 [第一次驗收](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50906357397/job/157155945691)在獨立 dApp 下載 Maven 相依項時多次收到 HTTP 429。只[重跑驗收工作](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50906357397/job/157174588712)，保留第一次成功的[編譯工作](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50906357397/job/157139463543)及 APK。確認其工作編號、提交與原始產物一致，沒有替換為另一次建置。共用工作流程的 `inspect` 只用於其他通道，MWA 走專用 `verify` 工作。[同一提交的普通 PR 建置](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50906366963)也另行通過。
- [原始產物核對](direct-evidence/rc8-phone-inputs.txt)鎖定 c7 編號 17487043015、c8 編號 17485446378 及各自的 Actions SHA-256。[手機工具格式驗收](direct-evidence/rc8-phone.txt)下載實際檔案、核對 CRC 和升級測試的兩個 APK 雜湊，使用原手機工具的 `BundleCheck`、`ApkPolicy` 和 `Records.newer` 在 JVM 測試兩段版號與套件政策。第一次核對 1,048 處差異，包括 1,031 處需審查路徑。第二次來源相同。僅使用暫存 ZIP，完成後刪除，沒有模擬發行來源、匯入私鑰或寫入使用者簽署記錄。

## 版號及發行狀態

[正式狀態](direct-evidence/rc8-state.txt)仍為 c6，原排程啟用中。試算中的 `456e8f8` 是 `state.json` 檔案識別碼，`1a58ef0` 是版本紀錄分支的提交。[唯讀試算](direct-evidence/rc8-plan.txt)與上述 APK 的相鄰更新規則相符。分支使用既有排程的建置程式執行 c8，沒有合併、推送到 `main` 或 `mwa-history`，也未新增排程。

正式發行按要求暫停。已裝 c7 的手機不能用同號覆蓋，正式流程必須先驗證並登記 c7，才允許用它當 c8 的前版。發行時仍需核對當時的版本紀錄、手機已安裝和已簽署版號、包名及原憑證。這次沒有交付正式簽署 ZIP，沒有在個人手機使用原金鑰驗收。請勿把測試 APK、來源 ZIP 或證據 ZIP 當作正式更新。

## 各階段判定

PASS 限於本輪實測的功能與輸入。第 7、9 階段將已驗證功能與指定暫留項分列。未確認的功能及外部條件不計入通過項目。

| 階段 | 狀態 | 對照 |
|---|---|---|
| 1 依賴稽核 | PASS | [上游](backend-source-index-3.md)和[修補後](direct-source-index-3.md)逐檔比對，含舊 API、CDN、商店版本查詢、環境變數、遙測及手動開啟的服務。 |
| 2 直接連線 | PASS | 既有介面使用本機目錄、可替換的 RPC 和 Esplora，驗證舊 REST 入口無法送出。核心流程無須 API Key 或專屬伺服器。 |
| 3 Solana | PASS | 真實驗證器、公開 mint、Token-2022 允許和拒絕案例、Token Account 歷史及三種 WebSocket 訂閱。節點裁剪過的歷史可能不完整。 |
| 4 節點管理 | PASS | A 至 C、公開節點身分檢查、編修、切換、快取、限流、斷線重連及僅限自有節點。 |
| 5 裝置端轉帳 | PASS | 軟體錢包本機費用、模擬、人工確認畫面、簽署、送出與確認。硬體操作另列。 |
| 6 Bitcoin | PASS | Esplora、舊地址、UTXO、PSBT、找零及原交易確認。沿用原計費方式，Core 用於驗收，未增加 Electrum 用戶端。 |
| 7 報價和 Swap | PASS（功能） | 選用報價及失效降級、單池交換驗證、拒絕未知路由。公開主網只測到未簽署交易。 |
| 7 CoinGecko 授權 | BLOCKED（按要求保留） | [條款及標示頁](direct-evidence/rc8-public.txt)回傳 403，未取得可核實的授權依據。 |
| 8 隱私 | PASS | 非必要服務預設停用、撤銷權限、外部圖像限制、本機快照刪除和 Release 流量。 |
| 9 已有功能 | PASS（列出的回歸項目） | 建立、匯入、帳戶、生物辨識、收款、Solana Pay 及 MWA，另驗證以上藏品、收益快照和交換修正。沒有找到獨立 NFC 功能，未宣稱 NFC、任意 dApp 或完整舊服務資料等價。 |
| 9 實體 Seed Vault | BLOCKED（按要求保留） | 沒有接上相容實機。程式碼比對、模擬器指紋和橋接測試不能替代硬體簽署。 |
| 10 強制驗收 | PASS | A 至 E、固定來源的 Debug／Release 建置和自動化回歸通過。正式簽署和發行另列。 |

### 功能邊界

- 壓縮藏品需要使用者配置支援 DAS 的 RPC。驗證器測試涵蓋 Bubblegum V1 的證明核對與異動。沒有核實外部索引的完整度，缺項不代表資產消失。另有限制規則、委託或鎖定時拒絕轉移。
- SKR 只使用本機觀察到且能相互核對的部位。七日收益算式有測試，連續七日實際觀察仍未驗證。無法重建舊服務獨有的過往明細。
- 只准許可獨立核對的單一 Whirlpool 路由，不保證有報價或成交。拆單、多跳、Token-2022 交換和未驗證指令均不簽署。這些限制不影響已驗證的普通轉帳。

## 重放及核對方式

在建置專案的完整 Git 檢出中執行，使用 Python 3.11 以上及專案指定的 Android、Java 工具。將已檢出的固定版應用程式放在 `work/upstream`。匯出目的地須為新檔案。ZIP 時間戳會影響雜湊，另以檔案內容和 Git 樹比對。

```bash
pin=7400656b72a9a9bd58364e3165eb5b5c24dd8bcb
python3 -I scripts/preflight-direct.py work/upstream "$pin" --code 7
python3 -I scripts/preflight-direct.py work/upstream "$pin" --code 8
out=$(mktemp -d)
python3 scripts/check-direct-tree.py --source-zip "$out/source.zip"
python3 -I scripts/verify-direct-preservation.py "$out/source.zip"
python3 -m unittest discover tests -p 'test_*.py'
python3 -I scripts/verify-direct-jobs.py --round 3
```

最後一步透過 GitHub CLI 唯讀查核[工作對照](direct-evidence/rc8-jobs.txt)中的 22 個工作，檢查來源、分支、觸發事件、提交關係、工作流程、選定的建置輸入、嘗試次數與結論。它不會重新執行工作，也不能驗證日誌的每一句內容。第三輪與[第二輪](direct-validation-2.md)分開判讀。各工作摘要第一行的網址可連回原始紀錄。Actions 原始日誌及產物有期限，文件只保存已篩選的摘要。詳細測試環境見[工作流程](../.github/workflows)和[測試程式](../tests)。
