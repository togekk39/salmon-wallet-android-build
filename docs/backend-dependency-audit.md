# Android MWA 後端依賴稽核

基準為版號 6，Salmon-HQ/salmon-wallet-frontend 固定於 22c5a0b9311d31cc8f2f57f6ccd553f5d03f87a1。建置端為 e11cb75。以下路徑相對上游，S 代表 packages/shared/src，M 代表 apps/mobile。附錄 [逐檔行號](backend-source-index.md) 由 scripts/inventory-direct.py 讀取 git 追蹤的行動端、共用、素材、UI、擴充套件程式產生，含註解及非執行期字串。擴充套件不進 Android APK。另查核建置專案、原生插件、環境變數與舊 APK。靜態盤點無法證明動態流量。

未找到 api.salmonwallet.io 的直接字面引用。真正的正式入口為 te4x28v8e0.execute-api.us-east-1.amazonaws.com/prod 及 d1fh2pwo7kzely.cloudfront.net，測試環境另有 vdlgzf8qjd.execute-api.us-east-1.amazonaws.com/staging 與同名 CDN 的 staging 路徑。只封一個域名仍會連外。

| 來源 | 用途和影響 | 替代及稽核時進度 |
|---|---|---|
| S/api/config.ts、client.ts，M/.env*.example、eas.json，建置端 config/upstream.json、scripts/{prepare,verify-apk,package-mwa}.py | API、靜態 CDN、分析網址和平台標頭。舊 APK 驗證器要求存在官方 URL。 | 待改為直接版環境與反向禁用檢查，保留歷史版驗證。 |
| S/api/services/network.ts、hooks/useAvailableNetworks.ts、utils/{account,derived-accounts}.ts、hooks/useDataAttribution.ts | /v1/networks 遙控鏈、功能、RPC，建立、還原、解鎖、MWA 都可能等待。 | 待換本地目錄，帳戶不依網路可達性。 |
| S/api/services/solana.ts、blockchain/solana/{SolanaReadAccount,signature-status,networks}.ts | balance、transactions 由服務彙整，餘額、掃描及歷史依賴它。直接 RPC 建立處分散。 | 待統一路由與鏈上資料。 |
| S/blockchain/solana/{transfer,confirm,simulation*,prepared-transactions,transaction-request*,domains}.ts、core/{broadcast,signing} | SOL、SPL、ATA、費率、部分 Token-2022、域名解析、簽署已在本地。商家連結可索取未簽交易。 | 保留原簽署器，強化交易限制與網路策略。 |
| S/api/services/bitcoin.ts、config/bitcoin-relays.ts、blockchain/bitcoin/{BitcoinAccount,transfer}.ts | 官方查 UTXO、餘額與歷史，mempool.space 和 blockstream.info 讀父交易及中繼。 | 待統一 Esplora。保留本地 PSBT 及原地址。 |
| S/api/services/ethereum.ts、blockchain/ethereum、config/blockchains.ts | Ethplorer、LlamaRPC、Sepolia 及後端合約。ETH 不在已啟用鏈中。 | 不新增 ETH，阻止背景探索。 |
| S/api/services/{price,exchangeRates,tokens}.ts、hooks/useBalance.ts | 法幣、走勢、幣別、搜索和驗證標記。 | 待隔離報價，不以符號推定可信 mint。 |
| S/api/services/{staking,solana-nft,nft-transfer,nft-burn}.ts | 委託、SKR、NFT 索引及伺服器組交易。 | 待移除後端路徑。未具等價實作前拒絕，列為功能缺口。 |
| S/api/services/{powerups,dapp}.ts、powerups/{backend,swap}/api.ts、M/src/powerups | 功能開關、dApp 資料、Swap 和其他建構器，不能信任伺服器交易。 | 待關閉未驗證建構功能，保留本地 MWA。 |
| M/index.js、src/analytics/appAnalytics.ts、S/analytics/{transport,types}.ts | 啟動、背景轉前景、裝置能力及使用事件，選用上傳 /v1/events。 | 待移除初始化與上傳。 |
| M/app/_layout.tsx、src/updates/{useStoreUpdateGate,useMandatoryUpdate}.ts、app.json | www.salmonwallet.io/app/mobile-release.json 最低版號、Expo OTA。 | OTA 已由 01-community.patch 停用，待移除官方更新閘門。 |
| S/utils/{avatar,balance,transactions,url}.ts、S/hooks/useHomeShell.ts、M/src/components 下各影像元件 | static.salmonwallet.io、GitHub、IPFS、Arweave、商家與 dApp 圖片足以外洩使用時間和 IP。 | 待套用媒體策略，涵蓋舊儲存的頭像。 |
| M/app/(auth)/password.tsx、S/{config/links,config/explorers,types/settings}.ts | 條款、FAQ、社群與區塊瀏覽器屬手動外連，外部瀏覽器獨立。 | 揭露，移除官方執行期需求。 |
| M/plugins/{withMobileWalletAdapter,withSeedVault,withQuietDevMenu}.js、M/src/{mwa,seed-vault,security}、M/src/providers/AppProviders.tsx | 本機 dApp 通道、Seed Vault、生物辨識、網路重抓及商家 fetch。 | 保留本機通道，商家受隱私控制。沒有找到獨立 NFC 支付模組或定期上傳的 Android Worker。 |
| 建置端 tests/catalog-tunnel.py、tests/mwa-session.py、scripts/emulator-smoke.sh | 舊測試在建立及解鎖時要求連上官方目錄。 | 須讓新版在完全斷網時通過，同時驗證舊版升級。 |

## 基準驗證

上一版 APK 回讀有 2 個 DEX、132 個原生庫。修改前執行 Solana 轉帳、模擬、確認、狀態、Bitcoin 交易與助記詞共七組測試，371 通過、7 跳過。未執行的項目不算成功。
