# Android MWA 後端依賴稽核

## 第三輪 staging 再稽核

本輪固定 `7400656b72a9a9bd58364e3165eb5b5c24dd8bcb`。新版的檔名和服務位置請查閱[上游逐檔索引](backend-source-index-3.md)與[套用修補後的逐檔索引](direct-source-index-3.md)。兩份索引均涵蓋行動端和共用程式，列出命中的群組與行號。註解、宣告及使用者自行開啟的連結也會命中。對照[第三輪驗收](direct-validation-3.md)的實際流量紀錄判讀。

| 重新檢查的路徑 | 依賴與處置 |
|---|---|
| `packages/shared/src/api`、`apps/mobile/.env.example` | 既有 API 和 CDN 傳輸入口繼續封鎖。舊 CloudFront 網址仍出現在範例註解。目錄、功能開關和版本檢查無需呼叫 Salmon。 |
| `packages/shared/src/api/services/index.ts`、`apps/mobile/src/updates` | 上游新增的商店最低版本查詢經由共用匯出被打包，先前 APK 檢查因 `mobile-release.json` 拒絕了該版。將讀取程式移到未掛載的舊商店模組，移除共用匯出。保留原商店測試，另在預建置及 APK 驗證兩處防止回歸。 |
| `packages/shared/src/direct/{collectibles,compressed}.ts` | 移除對伺服器藏品交易的需求。自訂 Solana 節點可以提供選用的 DAS 索引和證明。僅傳送公開持有者地址或資產 ID。證明或支援不足時不建構壓縮資產交易。 |
| `packages/shared/src/direct/{skr,skr-history,snapshots}.ts` | 移除對質押歷史服務的需求，以鏈上資料及本機觀察計算。舊服務保管的歷史明細不會被搬到新裝置。 |
| `packages/shared/src/direct/whirlpool.ts`、`powerups/swap/api.ts` | Jupiter 只在啟用服務後取得詢價和建構參數。使用者的 RPC 檢查帳戶和交易池。在本機重建受限指令，拒絕無法解釋的路由。 |
| `patches/mwa/06-reviewed-lock.patch`、`scripts/audit-mwa-lock.py` | 鎖定開發工具所需的 plist 與 XML 解析器。保留全依賴及正式依賴兩道稽核，沒有放寬舊版例外。 |

## 前版的依賴和替代

基準為版號 6，Salmon-HQ/salmon-wallet-frontend 固定於 22c5a0b9311d31cc8f2f57f6ccd553f5d03f87a1。建置端為 e11cb75。以下路徑相對上游，S 代表 packages/shared/src，M 代表 apps/mobile。附錄 [逐檔行號](backend-source-index.md) 由 scripts/inventory-direct.py 讀取 git 追蹤的行動端、共用、素材、UI、擴充套件程式產生，含註解及非執行期字串。擴充套件不進 Android APK。另查核建置專案、原生插件、環境變數與舊 APK。靜態盤點無法證明動態流量。

未找到 api.salmonwallet.io 的直接字面引用。真正的正式入口為 te4x28v8e0.execute-api.us-east-1.amazonaws.com/prod 及 d1fh2pwo7kzely.cloudfront.net，測試環境另有 vdlgzf8qjd.execute-api.us-east-1.amazonaws.com/staging 與同名 CDN 的 staging 路徑。只封一個域名仍會連外。

| 來源 | 用途和影響 | c7 的替代、處置與缺口 |
|---|---|---|
| S/api/config.ts、client.ts，M/.env*.example、eas.json，建置端 config/upstream.json、scripts/{prepare,verify-apk,package-mwa}.py | API、靜態 CDN、分析網址和平台標頭。舊 APK 驗證器要求存在官方 URL。 | c7 移除建置端三個 URL 變數，舊 REST 與 CDN client 在送出前回報 OFFICIAL_SERVICE_DISABLED。封存版維持反向的原有驗證要求。 |
| S/api/services/network.ts、hooks/useAvailableNetworks.ts、utils/{account,derived-accounts}.ts、hooks/useDataAttribution.ts | /v1/networks 遙控鏈、功能、RPC，建立、還原、解鎖、MWA 都可能等待。 | 本機目錄只列 Solana 三網與 Bitcoin 兩網。舊名稱與部分合併程式仍在，輸入已是本機常數。沒有透過伺服器發現 RPC。 |
| S/api/services/solana.ts、blockchain/solana/{SolanaReadAccount,signature-status,networks}.ts | balance、transactions 由服務彙整，餘額、掃描及歷史依賴它。直接 RPC 建立處分散。 | 改由 direct/rpc.ts 及 direct/solana.ts 取得 SOL、兩種 Token Program 的帳戶與歷史。已關閉的歷史代幣帳戶可能無法發現。 |
| S/blockchain/solana/{transfer,confirm,simulation*,prepared-transactions,transaction-request*,domains}.ts、core/{broadcast,signing} | SOL、SPL、ATA、費率、部分 Token-2022、域名解析、簽署已在本地。商家連結可索取未簽交易。 | 轉帳增加未簽模擬、完整意圖及節點設定綁定、拒絕不支援的擴充。商家協定須先啟用，僅允許 HTTPS。MWA 與 Solana Pay 的請求仍需錢包既有確認。 |
| S/api/services/bitcoin.ts、config/bitcoin-relays.ts、blockchain/bitcoin/{BitcoinAccount,transfer}.ts | 官方查 UTXO、餘額與歷史，mempool.space 和 blockstream.info 讀父交易及中繼。 | 改走 Esplora，父交易重新計算 txid。保留原地址、PSBT 及本機費率公式。Electrum 及 Core 沒有當作 Esplora 網址使用。 |
| S/api/services/ethereum.ts、blockchain/ethereum、config/blockchains.ts | Ethplorer、LlamaRPC、Sepolia 及後端合約。ETH 不在已啟用鏈中。 | 本機網路目錄不列 ETH，移除 Ethplorer 搜索和回退。第三方套件仍有靜態 EVM 網址。 |
| S/api/services/{price,exchangeRates,tokens}.ts、hooks/useBalance.ts | 法幣、走勢、幣別、搜索和驗證標記。 | 餘額不再需要報價。選用 Jupiter 或 CoinGecko 美元現價，預設關閉。以可關閉的 CoinGecko 查詢取代舊圖表、現價與匯率。未收錄幣種缺少價格時仍顯示鏈上數量。 |
| S/api/services/{staking,solana-nft,nft-transfer,nft-burn}.ts | 委託、SKR、NFT 索引及伺服器組交易。 | 改以 RPC 查詢 SOL 和 SKR 部位、支援的鏈上藏品。S/direct/skr.ts 驗證質押程式和 PDA，缺乏歷史索引時 APY 留空。一般藏品使用受限的本機傳送及銷毀流程。壓縮及可編程藏品仍有缺口。 |
| S/api/services/{powerups,dapp}.ts、powerups/{backend,swap}/api.ts、M/src/powerups | 功能開關、dApp 資料、Swap 和其他建構器，不能信任伺服器交易。 | 取消遙控目錄，只允許本機功能。S/powerups/backend/api.ts 本機建立 Memo。S/direct/whirlpool.ts 驗證單一路徑、程式、費用及端點，僅本機建立允許的 SOL／USDC 交易。拒簽其他路由。既有 MWA 授權走本機協定。 |
| M/index.js、src/analytics/appAnalytics.ts、S/analytics/{transport,types}.ts | 啟動、背景轉前景、裝置能力及使用事件，選用上傳 /v1/events。 | 取消啟動、首開同意頁與傳送器。舊追蹤呼叫仍有原始碼，沒有初始化傳送對象。Babel 遮蔽 app 和 shared 的一般 console 呼叫，無法涵蓋所有原生日誌。 |
| M/app/_layout.tsx、src/updates/{useStoreUpdateGate,useMandatoryUpdate}.ts、app.json | www.salmonwallet.io/app/mobile-release.json 最低版號、Expo OTA。 | 移除開機時強制檢查。OTA 保持關閉。舊更新 hook 的原始碼仍在上游，未掛載或隨直接版 App 初始化。 |
| S/utils/{avatar,balance,transactions,url}.ts、S/hooks/useHomeShell.ts、M/src/components 下各影像元件 | static.salmonwallet.io、GitHub、IPFS、Arweave、商家與 dApp 圖片足以外洩使用時間和 IP。 | 預設禁遠端圖，內建頭像改用資料 URI，非本機圖交由 PrivateImage 檢查。S/direct/images.ts 拒絕舊官方頭像、轉址、超限回應和不支援的圖像類型。開啟外部圖片後第三方會看到來源 IP。 |
| M/app/(auth)/password.tsx、S/{config/links,config/explorers,types/settings}.ts | 條款、FAQ、社群與區塊瀏覽器屬手動外連，外部瀏覽器獨立。 | 保留作者資訊、條款、FAQ、社群與區塊瀏覽器的手動連結。可分別失效，無須開啟即可使用核心功能。外部瀏覽器不受 App 內節點策略約束。 |
| M/plugins/{withMobileWalletAdapter,withSeedVault,withQuietDevMenu}.js、M/src/{mwa,seed-vault,security}、M/src/providers/AppProviders.tsx | 本機 dApp 通道、Seed Vault、生物辨識、網路重抓及商家 fetch。 | 保留 Android 本機通道與商家開關。未找到獨立 NFC 支付模組或定期傳輸的 Android Worker。未進行實體硬體測試。 |
| 建置端 tests/catalog-tunnel.py、tests/mwa-session.py、scripts/emulator-smoke.sh | 舊測試在建立及解鎖時要求連上官方目錄。 | 舊 c6 前置測試仍只讓測試帳戶接觸舊目錄。c7 改用飛航模式建立、解鎖與授權。另以全新安裝測試外連，避免把舊版本流量算入新版。 |

## 改造後再查核

完整的上游原始碼與這份建置專案是兩個版本庫。APK 套用的修改由 [05 核心](../patches/mwa/05-direct-rpc.patch)、[06 鎖定檔](../patches/mwa/06-reviewed-lock.patch) 及 [07 功能修補](../patches/mwa/07-direct-recovery.patch) 追蹤。參閱 [套用後的逐檔索引](direct-source-index.md)、[架構與邊界](direct-rpc.md) 及 [第二輪驗證](direct-validation-2.md)。索引含工具、未用服務、外部連結和註解，舊路徑仍可能存在於原始碼。實際傳輸、端點字串與可執行功能分別核對。

## 基準驗證

上一版 APK 回讀有 2 個 DEX、132 個原生庫。修改前執行 Solana 轉帳、模擬、確認、狀態、Bitcoin 交易與助記詞共七組測試，371 通過、7 跳過。未執行的項目不算成功。
