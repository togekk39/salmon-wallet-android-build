# Android 模擬器啟動與升級測試

`scripts/emulator-smoke.sh UNSIGNED.apk UPGRADE.apk` 只用於全新的 GitHub 託管 Linux x64 工作。先在該工作核對候選 APK 的來源、雜湊、manifest 與 ABI，再傳給腳本。該步驟需設 `SMOKE_RUNNER` 為 `${{ runner.environment }}`，從 workflow 取得 CODE、VERSION 和 CHANNEL，不傳入 GitHub token 或任何發布金鑰。讓 runner 在完成後銷毀，不與建置、正式簽署或發布工作共用。

- Runner 需提供 KVM、JDK 的 `keytool`、OpenSSL、Android SDK 的 `adb`、`sdkmanager`、`avdmanager` 以及已接受的 SDK 授權。若 runner 無法寫入 KVM，腳本只為該使用者取得 `/dev/kvm` 的讀寫權。
- 透過官方 SDK Manager 安裝 Build Tools 37.0.0、emulator 及 Android 36 AOSP x86_64 映像。下載 SDK 需要網路。這個映像不需登入 Play 商店。APK 必須含 x86_64 原生函式庫。僅有 arm64 的候選檔會停止測試。
- Android 安裝時必須驗證簽章。腳本用隨機密碼及當次生成的一日測試憑證，簽署放在 runner 暫存區的兩個副本，使用 apksigner 驗證並比對兩個憑證的 SHA-256。金鑰在簽完後立刻刪除，副本在安裝後刪除。結束時清理 AVD、事件紀錄及暫存檔。不要上傳測試用簽署檔、UI、截圖或裝置紀錄。
- 在安裝前開啟飛航模式、停用 Wi-Fi 與行動數據，檢查 Android 沒有作用中的預設網路。冷啟動後檢查主畫面在前景，UIAutomator 必須找到上游歡迎頁的 `select-create-button` 和 `select-recover-button`。強制停止後再驗一次。偵測到當機、ANR、開發選單、連線狀態不明或無法離線到達歡迎頁都會失敗。升級 Android 或變更歡迎畫面時須重新審閱這些判斷條件。

## 原地升級及離線資料保留

1. 使用同一 SHA、同一包名、同一測試金鑰及 [只增加 versionCode 的差異](../tests/upgrade.patch)。兩份未簽署 APK 各自通過候選檢查。第二份只在獨立的 `upgrade-test-…` 附件保留一天，不會送入正式簽署。
2. 在沒有網路和真實資料的 AVD 中，由 App 建立一次性測試錢包。測試操作只使用預期按鈕。裝置端篩選 UI 資訊，只傳回指定控制項、狀態、座標及縮短的公開地址。禁止擷取、複製或列印助記詞。隨機密碼只供此程序使用，經標準輸入送到測試裝置，不記錄密碼、地址或畫面。若有統計同意畫面則選擇拒絕。
3. 強制停止後執行 `adb install -r`，核對版號增加一、UID 相同，檢查重新啟動、當機及 ANR。已建立測試錢包時，解鎖後比對升級前後地址的前後各四碼。這只能驗證可見的帳戶識別與解鎖狀態，仍須在測試機確認完整公開地址、備份復原、其他帳戶與設定。
4. 若離線流程或 UI 選擇器無法完成，仍嘗試覆蓋安裝。PR 與開發通道會明示 `UNVERIFIED`，不能將工作成功解讀為資料保留已通過。穩定通道在無法驗證資料保留時停止。安裝失敗、已建立卻回到歡迎頁、地址變動或當機都視為失敗。

飛航模式只檢查 Android 網路狀態，無法證明真機連線目的地安全。上游 Maestro 流程預期官方包名、開發版、後端與測試錢包，不能直接套在此離線候選版。正式簽章的跨版更新、Samsung A55、Seed Vault、MWA、測試網及線上行為都需要另行驗證。
