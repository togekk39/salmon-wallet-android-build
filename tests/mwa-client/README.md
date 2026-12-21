# 獨立 MWA 測試用戶端

僅供拋棄式 Android 模擬器使用。用戶端 `io.github.togekk39.mwaclient` 透過 [Solana Mobile Android clientlib 2.2.1](https://repo.maven.apache.org/maven2/com/solanamobile/mobile-wallet-adapter-clientlib/2.2.1/) 建立本機工作階段，僅接受不同簽章的 `io.github.togekk39.salmonwallet.mwatest/.MwaActivity`。它宣告保留的測試網址 `https://mwa-test.invalid`，預期錢包會顯示未驗證身分。

使用 JDK 21、Gradle 9.4.1、Android SDK 37.0、Build Tools 37.0.0。從倉庫根目錄執行 `gradle -p tests/mwa-client :app:verifyMwa :app:assembleDebug` 可比對兩份官方 MWA AAR 的 SHA-256 並產生未簽署測試套件。GitHub 託管測試工作執行 `tests/mwa-client/build.sh`，核對 Gradle 發行檔雜湊，建立單次簽章。私鑰隨暫存目錄刪除。禁止將用戶端當作錢包發布。

[裝置測試](../mwa-session.py) 在關閉外部網路時啟動 `.MainActivity`。每次使用全新工作階段，只讀當前用戶端 PID 下 `MWAClient` 的固定狀態。不要上傳原始 logcat、畫面或 UI 樹。

| 模式 | 通過條件 |
| --- | --- |
| `--ez capabilities_only true` | 完成協定連線且取得能力回應，依序出現 `MWA_ASSOCIATED`、`MWA_CAPABILITIES_OK`。 |
| 無參數 | 上述條件加上 `solana:devnet` 連線授權，收到非空白授權憑證與一個 32 位元組帳戶公鑰，才顯示 `MWA_AUTHORIZED`。 |
| `--ez verify_previous true` | 覆蓋安裝錢包後再次明確核准，公鑰必須相同，先顯示 `MWA_SAME_ACCOUNT` 再顯示 `MWA_AUTHORIZED`。 |

用戶端在模擬器的私有儲存空間保留第一個測試帳戶公鑰的 SHA-256 供比對，以及一次性測試公鑰供隔離付款驗收，不保存授權憑證。錢包採用的 walletlib 2.0.2 未將選填的 `chains` 欄位寫入回應。測試指定 Devnet、檢查錢包的切換畫面，若回應提供網路清單則須包含 Devnet。這些檢查不涵蓋鏈上操作、登入簽章、訊息簽章、交易簽章或舊憑證的靜默重用。
