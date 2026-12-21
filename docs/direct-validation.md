# Android MWA 直接連線版第一輪驗收紀錄

以下為歷史測試。後續修補及重新驗證請見[第二輪紀錄](direct-validation-2.md)。

本分支是獨立驗收版本，**尚未達到完整交付條件，不適合存放真實資產**。既有主分支、版本歷史、正式更新排程和使用者的簽署金鑰均未變動。請勿把實驗版的 c7 當成已取得正式版號的更新檔。

| 項目 | 驗證範圍 |
|---|---|
| 建置專案 | [togekk39/salmon-wallet-android-build](https://github.com/togekk39/salmon-wallet-android-build/tree/codex/direct-rpc)，從 e11cb75 建立 codex/direct-rpc |
| Android 原始碼 | [Salmon-HQ/salmon-wallet-frontend](https://github.com/Salmon-HQ/salmon-wallet-frontend/tree/22c5a0b9311d31cc8f2f57f6ccd553f5d03f87a1) 固定提交 22c5a0b9311d31cc8f2f57f6ccd553f5d03f87a1 |
| 候選版 | 1.5.0，versionCode 7，io.github.togekk39.salmonwallet.mwatest。建置配方 7142825，補充測試 ba05657 |
| 修改項目 | [完整檔案清單](direct-files.md) 包含建置專案及套用後的上游差異。上游另保留 LICENSE 及 NOTICE |
| 稽核 | [依賴、用途、替代方案和狀態](backend-dependency-audit.md) · [原始索引](backend-source-index.md) · [修改後索引](direct-source-index.md) |
| 架構 | [節點、隱私、交易與失敗處理](direct-rpc.md) |

## 哪些連線已移除

- 原先的 AWS API Gateway 正式與 staging 環境、CloudFront 靜態 API、網路設定、中心化餘額及交易紀錄、官方交易組裝、版本封鎖、遠端頭像和事件上傳不再是核心操作的輸入。原有 REST 與 CDN client 拒絕連線。建置不再注入這三項 Salmon API、靜態與分析 URL。
- Solana 使用本機網路目錄、Solana Kit、RPC 和 WebSocket。Bitcoin 使用獨立的 Esplora 介面。簽署器、衍生路徑和加密儲存沿用原專案。第三方報價和圖片預設關閉。
- 仍需要可用的鏈節點。內建 Solana 三個網路的公共 RPC，Bitcoin 使用 Blockstream、mempool.space 的主網及測試網。均可自行替換。每個 Solana 網路預設一筆，設定第二筆才能切換備援。公共節點可限流、拒絕或回傳過期資料。
- 額外服務有 Jupiter、CoinGecko、使用者允許的商家，以及自選外部圖片來源。主動開啟文件、官網、社群、法律條款及區塊瀏覽器會離開 App。這些網址仍可出現在字串或程式碼中。舊 c6 升級測試僅在準備舊錢包時允許其取得舊的官方目錄。

## 直接節點與交易證據

[實際鏈測試與回歸結果](direct-evidence/chains.txt) · [GitHub Actions](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50822772187) · [公開節點及官方文件](direct-evidence/providers.txt)

| 對象 | 實際結果 |
|---|---|
| Agave 2.3.13 | 本機測試帳本建立 SOL、SPL 及 Token-2022 交易，計算費用和 ATA 租金、模擬、簽署、廣播與確認。測試轉帳費、Scaled UI Amount 和不可轉帳的 mint。每組均讀取只有代幣帳戶可找到的歷史及後續分頁。 |
| 網路故障 | 真實 HTTPS 測試轉送到驗證節點。注入 429、500、逾時、DNS 失敗、轉址、無法解析的 JSON、錯誤資料型別、錯網及斷線。測試熔斷、停用切換、指定節點、已存在用戶端套用新 HTTPS 和 WSS 路徑、三種訂閱及重新訂閱。 |
| 防重複付款 | 節點已接收付款後丟棄回覆，確認鏈上只有相同已簽內容的付款，查得原簽章結果。改動收款意圖、重複確認或區塊雜湊真實過期時拒絕送出新交易。 |
| Bitcoin Core 29.0 | 隔離 regtest 產生真實可花費輸出、查父交易、建構 PSBT、簽署、進入記憶池、挖礦及確認。手續費 446 sat。此處透過本機 Core 測試介面廣播。公開 Testnet Esplora 另行實測身分、UTXO、歷史、原交易和狀態，未用 Esplora 對外送幣。 |
| 公開服務 | 3 個 Solana、4 個 Bitcoin 端點的創世身分均與預期相符。Jupiter 與 CoinGecko 回傳市場報價。拒絕或失敗時仍可讀鏈上原幣數量。所有主網測試均限讀取。 |
| 程式回歸 | 共享層 371 + 486 + 115，手機端 151，共 1,123 通過。另有 7 項原測試跳過，未列為通過。兩套 TypeScript 檢查均完成。建置專案另有 68 項測試通過。原專案部分單元測試使用替身，並未用這些結果代替實際鏈與 Android 驗收。未執行上游所有非手機平台測試。 |

## 相依套件和安全範圍

- [原始鎖定檔](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50819328374) 共 9 個中度警示，正式環境子集有 5 個。此次固定 css-what 8.1.0、semver 6.3.2 與 7.8.6，以 test-exclude 7.0.2 移除較舊 glob。沒有擴大舊例外清單，直接版若仍有公告就停止建置。
- 依賴在執行安裝程式前，以隔離的 pnpm 稽核完整和正式鎖定檔。修補版的兩者均為 0 筆已知警示。改造後的完整原始碼另執行一次凍結安裝及兩次稽核。[本機複核摘錄](direct-evidence/local.txt) 包含檔案重播、型別、Hermes 及掃描範圍。
- Gitleaks 對建置專案未報告洩漏。對套用後的上游程式報告 10 個可能的 API key，定位到測試資料，逐一確認為可解析的 Solana 公開地址。沒有把實際助記詞、解密資料、節點憑證或個人簽署金鑰收進報告。
- 靜態及執行期檢查都有邊界。pnpm 稽核不涵蓋未公開漏洞、全部原生與 Gradle 依賴、上游維護者惡意行為、硬體、每個 dApp 或所有第三方服務。尚未完成獨立專業審計，無法證明沒有任何後門、木馬或漏洞。

## APK 和簽署邊界

[建置紀錄](direct-evidence/compile.txt) · [工具版本](direct-evidence/tools.json) · [本機回讀](direct-evidence/readback.txt) · [原始工作](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50822015223)

| 檔案 | 大小 | SHA-256 |
|---|---:|---|
| Salmon-Direct-c7-unsigned.apk | 141,000,087 bytes | `7629692e07cb3b752b4e8923a0f68df9414dea9844695c19bbaf31beb7ed97c7` |
| Salmon-Direct-c7-debug.apk | 179,500,003 bytes | `0649b4082cd493dadf2998604b1f8ef2c4fee716064e5e1c7412ce76c537abac` |

- 逐一核對 GitHub 的 14 個分段封裝雜湊，再對完整 APK 核對建置端 SHA-256 與 ZIP CRC。另比對模擬器下載的 Release 原始雜湊及工具資訊。Release 經建置驗證器重新檢查，支援 arm64-v8a、armeabi-v7a、x86 和 x86_64。未簽署，不能直接安裝。Debug 的 Android 測試簽章通過 v2 驗證，支援 arm64-v8a 及 x86_64，需要開發環境，無法覆蓋正式簽署的錢包。
- 掃描 Release 的 JS、DEX 和其他封裝內容，沒有找到已停用的 7 個服務標記。Hermes 包含預期的 5 個內建服務基址。仍可看到 Devnet、Testnet、debug、localhost 等警示。localhost 的 8545 和 8081 字串在 ethers、Expo 或 React Native 套件也有出現。套件仍含 Salmon 的條款、隱私、文件、FAQ 和客服信箱。分析傳輸模組中的「Telemetry disabled」為明確拒絕傳輸的錯誤字串。
- 每次驗收只為安裝副本產生臨時測試用簽署身分，沒有正式簽署。測試版沿用 MWA 包名，Android 正式覆蓋更新還需要相同的正式憑證和更高的版號。這次沒有將版本寫進 mwa-history，也沒有建立取代官方版本紀錄的 state.json。手機離線簽署工具只接受通過其版本和封裝驗證的 ZIP，單獨的 APK 不能直接交給該工具。若自行簽入主要錢包，可能與後續排程指派的 c7 衝突。

## Android 實際驗收

[修補版流量和升級工作](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50834458673) · [第一次流量測試的清理錯誤](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50826085522)

舊依賴版本在第一輪流程中通過 Android 升級測試。第一輪流量工作雖完成 UI 和連線斷言，模擬器關機時仍寫入檔案，導致刪除暫存目錄失敗。現在等待模擬器退出後才清理，逾時也回報失敗。以下數據只採用修補相依套件之後的 APK。

流量檢查使用可拋棄的 Android 36 AOSP x86_64 模擬器。Android UID 防火牆限制錢包的 IPv4 和 IPv6 外連，只允許本機通訊和專屬代理。該代理只允許對三個 Solana 公用節點的 HTTPS CONNECT，記錄收到回傳資料的連線數和被拒次數。沒有解密 TLS、匯出畫面或紀錄私密輸入。這能觀察直接的目的地主機，但不能證明每個 RPC 方法的請求內容安全，也不涵蓋所有由系統服務代送的 DNS、所有離線時間點、圖像重導、使用者主動跳轉外部瀏覽器及未執行功能。

### 測試工具的修正與複測

- [修補版單獨升級](direct-evidence/mwa.txt) 和 [另一部模擬器的升級](direct-evidence/upgrade.txt) 產生一致的授權、帳戶與解鎖結果。兩次測試的短期金鑰不同，同一次升級的前後兩份安裝檔使用相同憑證。
- 第一個修補版設定測試誤用返回鍵關閉設定對話框。[改用兩個輸入欄位](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50832567803) 後仍未看到儲存結果。第三次嘗試遇到 [Maven Central HTTP 429](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50834130541)。這些工作均有失敗，不列為全通過。
- 目前用無網路權限的獨立 Android 測試 APK，在系統無障礙介面操作原始 Release 的輸入欄位和按鈕。它只能寫入預先指定的公共 RPC。MWA 驗收另編譯完整 dApp，使用原本的 MWA 客戶端。沒有替換錢包內的節點、簽署器、儲存器或回應內容。
- [獨立流量複測](direct-evidence/network-final.txt) 再次觀察到兩條 RPC TLS 連線，沒有被拒連線。[節點設定複測](direct-evidence/settings.txt) 裡關閉自動切換並啟用僅用自訂節點，確認空清單不會偷偷恢復內建節點。填入公開節點的 HTTPS 及 WSS 後，重新啟動仍有自訂設定。測試按鈕回報身分驗證成功並顯示延遲，主網獲得 1 條有回傳資料的 TLS 連線，其他目的地 0 條。最後刪除節點，畫面回到沒有允許節點的狀態。
- [擴充的設定頁測試](direct-evidence/settings-extended.txt) 已成功編輯主要節點、拒絕將 Devnet 誤認為 Mainnet、重新啟用備援、加入主網節點、提升為主要節點並驗證其身分。這段額外的錯網測試刻意允許兩個公開目的地。連線計數包括 Mainnet 2 次、Devnet 1 次。這些查詢不會移動資產。
- [首次擴充測試](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50835739143) 中有一部模擬器無法確認啟動時處於離線，故停止該工作。現在必須連續五次確認飛航模式和無預設網路，才會繼續安裝。參閱 [修正後的驗收工作](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50836271734) 和 [前一次三項均通過的工作](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50834458673)。

### 強制測試的界線

| 測試 | 狀態 | 已觀察的結果及未覆蓋部分 |
|---|---|---|
| A 封鎖 Salmon | BLOCKED | [全新安裝](direct-evidence/network.txt) 可冷啟動、建立錢包、匯入公開測試向量、顯示地址與收款 QR、取得原幣餘額並結束載入。持有非零 SPL 的測試錢包、完整簽署及確認在本機 Agave 上驗證，尚未在這個 Android 防火牆內完成整筆轉帳。 |
| B 只允許 RPC | BLOCKED | 只放行 RPC 時可以取得新快照。報價故障降級、SPL 和付款在共享層有獨立證據。未在封鎖其他流量的 Release 介面逐一重做。 |
| C 節點故障 | PASS | [直接供應者及鏈上測試](direct-evidence/chains.txt) 涵蓋列出的故障、錯網、失聯、重訂閱、模擬失敗、過期及不重複付款。故障注入在共享層執行，未宣稱在每款手機複現。 |
| D 完全斷網 | BLOCKED | 重啟解鎖後有快取時間及地址，離線建立與還原均能顯示收款 QR。已打開帳戶管理清單及新增入口，沒有在離線情況完成多帳戶增刪、重新命名及路徑比對。 |
| E Release 網路 | PASS | [UID 流量證據](direct-evidence/network.txt) 的受控時段有 2 條主網 RPC TLS 連線獲得回應，0 條 Salmon、0 條其他被拒目的地，IPv4 和 IPv6 額外封包攔截數均為 0。只適用於本次 Android 版本、設定與操作。 |

### 覆蓋安裝與 MWA

[Android 36 驗收摘錄](direct-evidence/upgrade.txt) 使用封存 c6 的未簽署原檔，SHA-256 為 `e997f2ab31f2ab7bc2ca322a977b116401ec27509e4dc524de260cc06a6f5a3f`。兩份副本用同一個臨時憑證。測試 dApp 與錢包是不同 App。先完成本機 association、getCapabilities 與 Devnet 授權，再以 `adb install -r` 覆蓋為 c7。套件 UID 不變，原密碼能開啟保留的錢包，測試 dApp 取得相同帳戶，從啟動器解鎖也成功。新建錢包預設 24 詞並可切換 12／24 詞。完全關閉外網時可再次建立錢包並授權本機 dApp。本次 MWA 測試沒有向測試錢包要求訊息或交易簽章。

### 各階段判定

PASS 只代表列出的範圍通過，FAIL 表示已知功能缺口，BLOCKED 表示仍缺必要的完整驗證。任一階段未通過即不視為完成 Definition of Done。

| Phase | 判定 | 依據與缺口 |
|---|---|---|
| 1 架構稽核 | PASS | 已盤點 Android、共用層、擴充套件、建置配置、API、環境變數、啟動及背景路徑，附改造前後逐檔索引與替代方式。稽核只涵蓋指定提交。 |
| 2 直連架構 | PASS | 依原專案的帳戶注入介面實作鏈別供應者、節點管理器、行情及報價介面，沿用既有簽署和廣播模組。共享層與 Android 型別檢查及實際本機鏈測試通過。 |
| 3 Solana | FAIL | 一般 SOL、SPL、Token-2022 和現有代幣帳戶歷史已驗證。尚無已關閉代幣帳戶的完整歷史，非 ATA 餘額無法全部作為來源，wrapped SOL 無獨立列。未對實際 USDC 及每種股票代幣進行鏈上轉帳驗收。 |
| 4 RPC 節點 | PASS | Android 已驗證新增、修改、刪除、設定 HTTPS 及 WSS、選擇主要節點、備援、停用切換、只用指定清單、測試網路身分與延遲及重啟保留。真實鏈測試另驗證切換、退避、熔斷、WebSocket 及快取。WSS 目前限制與 HTTPS 同主機。 |
| 5 本機交易 | BLOCKED | 已在本機驗證 SOL 與代幣的費用、模擬、確認意圖、簽署、廣播、防重付與確認。缺 Android 從審閱畫面完成鏈上付款，以及實體 Seed Vault 簽署的端到端證據。 |
| 6 Bitcoin | BLOCKED | 已保留帳戶、衍生與 PSBT，通過 Core regtest 及公開 Esplora 讀取。完整 Android 經 Esplora 送出和確認、舊 Bitcoin 帳戶實機還原尚未驗證。手續費沿用本機簡化公式。 |
| 7 報價與 Swap | FAIL | 選用價格供應者失效可降級。缺乏對任意第三方路由完整解碼能力，僅供詢價，拒絕送簽。CoinGecko 完整授權條款仍未核實。 |
| 8 隱私 | BLOCKED | 已移除自動事件、最低版本、網路探索並加入隱私設定。受控流量測試通過，仍未驗證所有原生記錄、遠端圖像重導、重設後的快取清除及每個選用服務。 |
| 9 功能相容 | FAIL | MWA、覆蓋、原帳戶、助記詞選擇、QR 和若干 Solana Pay、安全儲存測試通過。依賴舊索引的 NFT、質押、行情圖及 Swap 缺少等價替代。Seed Vault、生物辨識及所有 dApp 未逐一實機驗證。上游沒有找到獨立 NFC 支付模組。 |
| 10 強制驗收 | FAIL | Debug、Release 均已建置，部分驗收缺少相同 APK 上的完整證據，不能標示全通過。 |

## 如何重現

1. 查看 `.github/workflows/direct-build.yml`、`direct-integration.yml` 和 `direct-traffic.yml`。全部在隔離工作區執行，測試不需要個人金鑰。Android 指令依賴 Linux、KVM、SDK 和指定版本的 JDK。流程綁定上游、舊版及本次建置的 SHA 和產物 ID。GitHub 暫存產物有有效期限，過期後需重建並重新驗證對應的 SHA。
2. 在已下載上游提交的建置工作區執行 `python3 scripts/check-direct-tree.py`，比對原始碼差異。執行 `python3 -m unittest discover tests -p 'test_*.py'` 可複核建置工具。共享層測試的完整指令和固定版測試鏈由 `.github/workflows/direct-integration.yml` 記錄。
3. 取得 Release 後執行 `sha256sum Salmon-Direct-c7-unsigned.apk`。可在裝有指定 SDK 的建置專案中執行 `python3 scripts/verify-apk.py mwa-unsigned Salmon-Direct-c7-unsigned.apk io.github.togekk39.salmonwallet.mwatest 1.5.0 7` 複核檔案。請勿用個人資產或日常錢包進行驗收。
