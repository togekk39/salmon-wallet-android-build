# MWA Android 直接連線版

此專案保留上游原始碼與授權，另在固定提交上套用可檢閱的差異檔。Android 身分為 `io.github.togekk39.salmonwallet.mwatest`，本次版本為 1.5.0，versionCode 為 7。這是測試分支，與商店版以及其他社群包名分開。正式排程不會自動採用這份分支。

## 給使用者

1. 初次設定不用申請 API Key。Solana 使用各網路的公用 JSON-RPC，Bitcoin 先使用 Blockstream，再依順序嘗試 mempool.space。
2. 從 Settings 選 Network & privacy，再開啟 RPC Endpoints。逐條鏈新增 HTTPS，Solana 可指定同一主機的 WSS。Bitcoin 請輸入 Esplora 的 API 基底，勿填入 Bitcoin Core 的管理密碼或 Electrum 的 TCP 位置。
3. 第一筆為主要節點。新增自訂節點即取代該網路全部預設節點。使用 Use as primary 改順序，關閉 Automatic failover 後只使用第一筆。Test 會重新查驗鏈身分並顯示該次延遲。狀態反映最近一次請求，不代表節點誠實或持續可用。
4. 啟用 Only my nodes 後，沒有自訂節點的網路會停止連線。此時也禁止查價、外部圖片及商家請求。若關閉僅限自有節點並刪除最後一筆設定，該網路回到初始公開清單。變更設定會取消進行中的舊網路工作。已經送出的請求無法收回。
5. 餘額下方顯示最後一筆成功讀取的時間，離線資料標為快取。確認付款仍需要連線。若交易結果不明，先查原簽章或 txid，避免再建立付款。
6. 公開節點知道使用者 IP、公開地址、交易及查詢時機。只輸入可信任的網址。若供應者把 API Key 放在 URL，該網址視同機密，不應分享或提供給問題回報。助記詞、錢包私鑰和 APK 簽署金鑰都不屬於節點設定。

## 資料流

```mermaid
flowchart TD
    UI[Android / MWA] --> AC[原有帳戶與付款流程]
    AC --> NET[裝置內網路目錄]
    AC --> SO[SolanaRpcProvider]
    AC --> BT[BitcoinProvider / Esplora]
    SO --> MGR[RpcEndpointManager]
    BT --> MGR
    MGR --> SOL[驗證 genesis 的 HTTPS RPC 及 WSS]
    MGR --> BTC[驗證區塊 0 的 Esplora HTTPS]
    AC --> TX[本機建構與使用者確認]
    TX --> SIGN[原有本機簽署器或 Seed Vault]
    SIGN --> SO
    SIGN --> BT
    UI --> CACHE[SecureStore 中的節點設定及餘額快照]
    AC -. 自選報價 .-> PR[PriceProvider]
```

### 介面及失敗處理

- 保留共用層的 `SolanaAccountApiFunctions` 和 `BitcoinAccountApiFunctions` 注入介面。沒有合併兩條鏈不同的交易格式。Solana Kit 從 `direct/rpc.ts` 取得 HTTP 與訂閱 transport，Bitcoin 的 `BitcoinProvider` 在 `direct/bitcoin.ts` 實作。交易建構器、廣播器和簽署器沿用原專案的鏈別模組。
- `direct/endpoints.ts` 控制每條鏈最多八筆節點、速率限制、退避及熔斷。預設單次 HTTP 逾時九秒，讀取最多三輪，開始下一次嘗試前檢查時間預算。429 遵守 Retry-After，重複失敗冷卻三十秒，錯網冷卻五分鐘。廣播送出後不由管理器重送。身分核對快取六十秒，設定變更時清除。HTTPS 驗證創世值，WS 限同主機，沒有獨立證明 WS 路徑或回覆有效性。鏈識別不能防止有意說謊的 RPC。
- `apps/mobile/src/providers/AppProviders.tsx` 在錢包及 MWA 根元件共用初始化，未讀到可用策略時拒絕傳輸。讀取失敗不恢復預設。Expo SecureStore 分開儲存連線設定與餘額快照。快照依帳戶、鏈與顯示設定分隔，不用來建立或簽署交易。既有金鑰格式、備份、密碼、生物辨識與助記詞流程沒有搬到服務端。清除錢包後是否清除每個快照尚需單獨測試。
- `WalletHeader` 等圖片來源經 `PrivateImage` 檢查。舊官方頭像拒載。使用者開啟外部圖片後，第三方仍可記錄來源 IP，原生圖片庫的重導和快取也需另查。商家 HTTPS 會另傳使用者同意交易的公開地址，直接掃碼的轉帳請求不必開啟商家取交易功能。
- 舊 REST 和 CDN client 在送出前回報錯誤。歷史功能的舊原始碼和使用者主動開啟的外部連結仍存在。開機不讀取官方最低版本，沒有啟用遠端 Expo 更新。追蹤器不初始化，不傳送事件。

### Solana

`direct/solana.ts` 查詢 SOL 和兩種代幣程式下的帳戶。只對本機已知的網路、mint 及精度組合標示 USDC。其他代幣用 mint 識別，避免單憑名稱或標誌信任資產。歷史對主地址和目前所有可見 Token Account 各自分頁，以簽章去重，依 slot 合併。每次最多並行三個歷史查詢。已關閉的代幣帳戶或節點刪除的歷史可能不完整。原介面將 wrapped SOL mint 保留為原生 SOL 的識別，為避免送錯資產，現階段沒有獨立的 wrapped SOL 付款列。彙總含非 ATA 部位時，轉帳仍只使用來源 ATA。

一般付款使用本機建立的 SOL 或 TransferChecked 指令，必要時同筆建立收款 ATA。使用者可看到完整地址、網路、資產數量、mint、原始單位、代幣扣費、估計開戶租金和網路費。Token-2022 先查 mint、來源和目的帳戶，處理轉帳費、顯示倍率、利息與必要 memo。凍結、不可轉讓、需額外程式的 Transfer Hook、保密轉帳及未知限制拒絕操作。支援顯示倍率不代表支援每種股票代幣。

交易先取得 blockhash 和費用，再模擬未簽署訊息。只在收款地址、金額文字、代幣、鏈、備註、參考鍵、版本、節點策略及簽署者相符且 blockhash 有效時，消耗一次待確認訊息。模擬失敗不得確認。送出後追蹤本機算出的簽章。確認器會查詢 signatureSubscribe 及 getSignatureStatuses，重試前先查原簽章，只能重送完全相同的已簽位元組。一般付款路徑與外部 dApp 授權路徑不同，後者仍須自行核對請求。

### Bitcoin

Esplora 依序讀取區塊 0、UTXO、父交易 hex、歷史與確認狀態，檢查重複輸入、數值和父交易 txid。沿用原有 PSBT、地址及衍生方式。費率為原專案簡化的 2 sat/byte 估算，無動態市場費率保證。廣播後核對本機 txid，回覆遺失先查原 txid，無法確認則提示結果不明。歷史畫面依最新區塊高度計算確認數。收到中繼接受並不等於區塊已確認。

Electrum 需要長連線、TLS、scripthash 查詢與自己的同步協定。Bitcoin Core RPC 需要憑證與錢包或索引管理，不能讓公網節點取得管理密碼。此次只實作可替換的 Esplora 提供者。Core 僅用於隔離 regtest 驗證交易，未把它當作 Esplora。

### 附加服務與授權

- 內建公開 Solana 節點為 `api.mainnet-beta.solana.com`、`api.devnet.solana.com`、`api.testnet.solana.com`。Esplora 使用 `blockstream.info`、`mempool.space` 下的 `/api` 或 `/testnet/api`。均有頻率及可用性限制，無保證服務水準。
- 價格預設關閉。啟用時只查固定清單，不包含錢包或實際持倉地址。成功或失敗皆快取一分鐘，兩秒逾時，失敗保留原幣數量，不補造美元價格。
- [Jupiter 設定](https://dev.jup.ag/docs/api-setup) 與[速率](https://dev.jup.ag/docs/api-rate-limit)載明免 Key 0.5 RPS、每分鐘 30 次，免費有 Key 為每分鐘 60 次。[授權條款](https://dev.jup.ag/docs/legal/sdk-api-license-agreement)另載有限、不可轉授和金鑰使用限制。已實測免 Key 現價。上架或商業散布前仍應確認適用權利，不能由端點能回應推定授權。
- [CoinGecko 認證](https://docs.coingecko.com/reference/authentication)及[限流](https://docs.coingecko.com/reference/common-errors-rate-limit)顯示 Demo 用 x-cg-demo-api-key，每分鐘 100 次，免 Key 依共用 IP 限流。實測免 Key 的 simple/price 能取得美元報價。價格和商業條款頁拒絕存取，完整授權尚未核實。
- `powerups/swap/api.ts` 有唯讀 Jupiter 詢價介面。缺少完整驗證 Program ID、收款、費用、授權和資產異動的解碼器，因此拒絕取用外部未簽交易。Swap 目前不可執行。原有 NFT 索引、NFT 建構、質押及圖表也沒有等價替代。
- 手動開啟的 Solana Explorer、Solscan、Bitcoin 瀏覽器、官網、文件、條款及社群連結會交由外部瀏覽器。圖片可來自 GitHub、IPFS、Arweave 或商家指定主機。MWA 本機連線不等於已核實 dApp 身分。
