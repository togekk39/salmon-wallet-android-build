# Android 模擬器啟動測試

`scripts/emulator-smoke.sh UNSIGNED.apk` 只用於全新的 GitHub 託管 Linux x64 工作。先在該工作核對候選 APK 的來源、雜湊、manifest 與 ABI，再傳給腳本。該步驟需設 `SMOKE_RUNNER` 為 `${{ runner.environment }}`，不傳入 GitHub token 或任何發布金鑰。讓 runner 在完成後銷毀，不與建置、正式簽署或發布工作共用。

- Runner 需提供 KVM、JDK 的 `keytool`、OpenSSL、Android SDK 的 `adb`、`sdkmanager`、`avdmanager` 以及已接受的 SDK 授權。若 runner 無法寫入 KVM，腳本只為該使用者取得 `/dev/kvm` 的讀寫權。
- 透過官方 SDK Manager 安裝 Build Tools 37.0.0、emulator 及 Android 36 AOSP x86_64 映像。下載 SDK 需要網路。這個映像不需登入 Play 商店。APK 必須含 x86_64 原生函式庫。僅有 arm64 的候選檔會停止測試。
- Android 安裝時必須驗證簽章。腳本用隨機密碼及當次生成的一日測試憑證，簽署放在 runner 暫存區的副本。金鑰在簽完後立刻刪除，副本在安裝後刪除。結束時清理 AVD、事件紀錄及暫存檔。不要上傳測試用簽署檔、UI、截圖或裝置紀錄。
- 在安裝前開啟飛航模式、停用 Wi-Fi 與行動數據，檢查 Android 沒有作用中的預設網路。冷啟動後檢查主畫面在前景，UIAutomator 必須找到上游歡迎頁的 `select-create-button` 和 `select-recover-button`。強制停止後再驗一次。偵測到當機、ANR、開發選單、連線狀態不明或無法離線到達歡迎頁都會失敗。升級 Android 或變更歡迎畫面時須重新審閱這些判斷條件。

本測試不按下任何錢包按鈕，不建立、匯入或讀取錢包。飛航模式只檢查 Android 網路狀態，無法證明真機連線目的地安全。上游 Maestro 流程預期官方包名、開發版、後端與測試錢包，不能直接套在此離線候選版。正式簽章、持續更新後的資料保留、Samsung A55、Seed Vault、MWA、測試網及線上行為都需要另行驗證。
