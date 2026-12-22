# MWA 自動更新與本機簽署

自動化只提供**未簽署的非官方測試版**。c11 起，使用[獨立維護的錢包原始碼](MWA-FORK.md)整合 Salmon Wallet V3 的 `staging`，請只用全新無資產的測試錢包。勿在此版本輸入現有助記詞或操作主網資產。

**簽署前請閱讀[安全檢查和未解決事項](MWA-SAFETY.md)。** c7 起基本收付款改由[裝置直連](direct-rpc.md)處理，仍有主網功能。請勿複製機密到剪貼簿，拒絕無法驗證來源的 dApp。

## 找到可簽署的下載檔

1. 登入 GitHub，開啟 [Salmon MWA unsigned updates](https://github.com/togekk39/salmon-wallet-android-build/actions/workflows/track-upstream.yml)，選 `main` 成功執行的摘要。無更新時，摘要也會連到上次通過的版本。[最新紀錄](https://github.com/togekk39/salmon-wallet-android-build/blob/mwa-history/state.json)列出版號、上游 SHA、APK 和 ZIP 的 SHA-256、runId 及 artifact。
2. 從「手機簽署下載」摘要或同一次成功工作的 **Artifacts** 下載下列兩份檔案。比對版號、上游 SHA 前 12 碼和執行次數，三者都要一致。不要使用 `internal-`、`review-`、`unsigned-`、PR 或失敗工作的輸出。兩份檔案保留 90 天。
   - `MWA-state-c<版號>-<上游SHA前12碼>-<執行次數>.json` 是可直接匯入的 `state.json`，無須解壓或改名。
   - `MWA-verified-c<版號>-<上游SHA前12碼>-<執行次數>.zip` 含已驗證的未簽署 APK。Actions 可能省略顯示 `.zip`。保留原檔，勿解壓後重打包。
3. 簽署前閱讀 `review.json` 內的 `compareUrl`、`files`、`sensitiveFiles` 及 `build-info.json` 內的警告、權限、來源和版號。特別審核金鑰處理、相依套件、網路端點、原生模組與交易確認的更動。如果安全性不明，保留原版。通過模擬器測試不代表已經完成安全稽核。

## Android 手機簽署

若有離線簽署器 1.1.0 搭配同一工具憑證的 GitHub 下載助手，可按「檢查並下載最新版」。它只讀取固定專案的 `mwa-history/state.json` 及相應的成功建置，下載後回到無網路權限的簽署器核對。GitHub 若要求授權，只在下載助手使用此專案限時的 Actions 唯讀細部權限權杖。不要提供密碼、助記詞或任何簽署檔案給下載助手。手動方式如下。

1. 對照原建置摘要和 `mwa-history` 相同版號的紀錄，核對 APK 與 ZIP 的 SHA-256。不要把歷史 ZIP 配上另一版的最新紀錄。舊建置頁不會補檔，可從下方的手動複驗取得最新已登記的一對檔案。
2. 初次使用或換機時，先匯入自己的最新 `signed-versions.json`。這是個人的簽署紀錄，請另外保管。每次更新時，在離線簽署器選「其他版本 · 匯入 state.json」，選取這次的 `MWA-state-….json`，再點「選取 ZIP 並驗證」選取對應原始 ZIP。
3. 確認版號高於已安裝及曾簽署的版本，使用原本的錢包更新金鑰與密碼檔在手機上簽署。先備份新版 `signed-versions.json` 和已簽 APK，再點「安裝更新」。若要求解除安裝，請停止並保留原錢包。此流程不需要助記詞。

## 電腦簽署前的準備

使用乾淨的本機目錄放置從可信提交取得的簽署工具。需要 Python 3.11 以上、JDK 21、Android SDK Build Tools 37.0.0 和 Android SDK Command-line Tools 安裝在 `cmdline-tools/latest`，並設定 `ANDROID_HOME`。以下使用 Linux Bash。Windows 可在配置 Linux 版工具的 WSL 裡操作，金鑰和密碼檔放在有 Unix 權限的 Linux 家目錄下。

從原版號 4 的加密備份取回 `Salmon-MWA-Update.p12`、`Salmon-MWA-Public.der` 和 `signed-versions.json`，一起放在簽署工具目錄外的私人資料夾。保留固定 alias `mwatest`，復原密碼另行保管。若已簽過後續版本，請用最近的紀錄。公開憑證 SHA-256 必須是 `72f93ce5b571730973014563db7023a821dd42132066a6d5a5e66788b97f7ddb`。

```bash
export ANDROID_HOME="$HOME/Android/Sdk"
export KEYSTORE="$HOME/salmon-key/Salmon-MWA-Update.p12"
export PASSWORD_FILE="$HOME/private/Salmon-MWA-Password.txt"
chmod 600 "$KEYSTORE" "$PASSWORD_FILE"
keytool -exportcert -alias mwatest -keystore "$KEYSTORE" -storepass:file "$PASSWORD_FILE" | sha256sum
```

**金鑰和密碼不放在 GitHub、APK、Git 或下載檔內。** 僅在你掌控的電腦使用。測試 App 的更新金鑰與錢包助記詞不同，沒有任何步驟需要助記詞。

## 每次簽署和覆蓋更新

進入可信的簽署工具根目錄，執行 `bash sign-local.sh`。只需提供下載的原始 ZIP 絕對路徑、同一次成功執行摘要的 APK 和 ZIP 兩個 SHA-256、金鑰與密碼檔絕對路徑。檢查顯示的版本、上游、差異清單、依賴通報及權限後，輸入畫面指定的 `SIGN <版號>`。任何其他輸入都會取消。成功時在 ZIP 旁產生 `-signed.apk`。

若直接使用 Python，以下範例假設把下載的 ZIP 重新命名成 `update.zip` 放在家目錄的 `Downloads`。請一樣在離線環境執行。

```bash
read -r -p 'APK SHA-256  ' APK_SHA
read -r -p 'ZIP SHA-256  ' ZIP_SHA
python3 -I scripts/sign-mwa-update.py \
  --bundle "$HOME/Downloads/update.zip" \
  --sha256 "$APK_SHA" --bundle-sha256 "$ZIP_SHA" \
  --keystore "$KEYSTORE" --password-file "$PASSWORD_FILE" \
  --output "$HOME/Downloads/Salmon-MWA-signed.apk"
```

- 工具會比對 ZIP、檔案清單、實際 APK、來源、權限、固定憑證、版號及驗收欄位，最後核對 v2、v3 簽章。無須手動更改 SHA、版本設定或 `config` 檔。它會拒絕覆寫既有輸出檔，請依版號另存每次簽出的 APK。
- 工具只接受比本機已簽紀錄更新的版本，允許跳過中間的候選版。每次簽署後，立即備份金鑰旁的最新 `signed-versions.json`，並同步你自己保管的離線備份。勿在兩台電腦同時使用舊紀錄簽署。
- 確認已自行離線備份測試錢包，再把簽好的 APK 傳到手機。包名必須是 `io.github.togekk39.salmonwallet.mwatest`，簽章必須與原版相同。Android 應顯示「更新」。若要求解除安裝，停止操作，切勿清除資料。開啟後用原密碼解鎖，在相同 Devnet dApp 再次授權並核對地址。安裝後可撤銷檔案管理員的安裝權限。
- 自動驗收由上一個通過的候選升級到新候選。若你跳版，請額外測試實際的跨版資料移轉。Samsung A55、所有外部 dApp、訊息和交易簽署仍需另行驗證。

## 排程及失敗處理

- [追蹤工作](../.github/workflows/track-upstream.yml)在 `main` 每 6 小時查詢一次，UTC 00:17、06:17、12:17、18:17，臺灣時間 02:17、08:17、14:17、20:17。GitHub 可能延遲執行。公開倉庫連續 60 天沒有活動可能停用排程，可從 Actions 頁面選 Enable workflow。
- 首次從已驗證的版號 4 建立自動化基準版 5。成功後，只有上游 `staging` 新 SHA 會自動產生下一版，兩次檢查間的多次提交合併成當時最新的候選。會驗證官方倉庫、完整來源及快轉歷史。上游分支改名、歷史分歧、工具鏈漂移、補丁不適用、測試失敗時停止，不把失敗版本記成成功。
- 手動選 **Run workflow → main → mwa** 可立即查詢。通常不要勾 `rebuild`。若下載檔過期或已審查的建置配方需要重建，勾選後，即使上游 SHA 相同也會在成功後使用新號碼。失敗後先查看失敗步驟，再以新的工作重試。
- [重新檢查已通過的下載檔](https://github.com/togekk39/salmon-wallet-android-build/actions/workflows/mwa-inspect.yml)可在 `main` 手動執行。只要最新已登記的原始 ZIP 尚未過期，複驗通過後，同一頁的 Artifacts 就會提供原始 ZIP 和配對 JSON。這是原檔副本，JSON 內的 `runId` 和 `artifact` 仍指向原建置。無須私鑰、不重新簽署、不分配新號碼。
- 如離線傳輸有檔案大小限制，可在手動複驗時勾選 `offline_parts`。通過後提供五個分段，保留一天。解壓分段後按順序執行 `cat section-{0..4} > update.zip`，並核對原始紀錄的完整 ZIP SHA-256。一般下載請直接使用原本的 `MWA-verified` ZIP。
- [MWA 驗收流程](../.github/workflows/mwa-auto.yml)獨立取得上一版和這次的未簽署 APK。若前版已過保存期限，會重建前版並將 `sourceOfPrevious` 記為 `rebuilt`，不宣稱與過期檔案逐位元相同。預設按先前的配方重新建置，初始版號 4 過期則使用當前配方加上鎖定的原始碼與版號。
- 在全新 Android 36 AOSP 模擬器，用同一把一次性測試金鑰簽署兩個暫存副本。由獨立 Android App 透過 Solana Mobile clientlib 連接並取得 Devnet 授權，`adb install -r` 更新，檢查 UID、原密碼、重授權帳戶及桌面啟動。這項測試不會簽署任何交易或訊息，也不會接觸原更新私鑰。
- 自動建置回讀 ZIP 並驗證 APK 後，才會以單一 JSON 原檔上傳相同版號的紀錄。登記前再次核對兩個 Artifacts 的來源、名稱、執行次數和雜湊。JSON 的位元組須與即將寫入的 `state.json` 完全一致。上傳失敗或配對不符時停止登記，請勿使用失敗工作的檔案。
- 打包時獨立核對供下載的未簽署 APK 雜湊與模擬器輸入相符。唯有最後的 `record` 工作可寫入 `mwa-history/state.json`，更新時核對原始檔案 SHA，衝突就停止。這個專用分支保存每次成功的版號與雜湊，請保護分支，勿刪除、重設或直接修改。它與你本機保存的實際簽署紀錄分開管理。原始正式通道保持隔離，不會自動發布 Release。


### 以相同來源更新 Android 功能

手動執行「Salmon MWA unsigned updates」時，選擇 `mwa-recorded` 就會使用 `mwa-history/state.json` 中的上游 SHA 和 versionName，不查詢 staging 的最新提交。只適用於已登記的來源，仍須通過全部建置與升級驗證才會推進版號。原本的 `mwa` 排程不變。

c9、c10 使用 `patches/mwa/08-android-access.patch`。c11 起將這項功能保留在完整原始碼內，驗收時直接檢查 Android 強生物辨識的能力判斷、取消後回到密碼、12／24 詞稍後備份與自願確認。Android 36 模擬器會分別驗證顯示助記詞與不顯示助記詞的建立方式。模擬器不能證明特定手機的臉部感測器符合 Class 3。需在手機上登錄臉部，在錢包的 Settings → Security 中啟用，用「Lock wallet now」試一次成功解鎖和一次取消後輸入密碼。請勿把助記詞或密碼傳出裝置。

c10 透過 `patches/mwa/09-return-grace.patch` 加入返回寬限，c11 起由原始碼維護。主畫面在已解鎖且有密碼保護時，允許使用者切到別的 App 後，在 15 秒內直接返回。計時資料只留在記憶體。Android 主程式用 `SystemClock.elapsedRealtime()` 比對到期時間，監聽熄屏，在回到前景前再檢查一次。JavaScript 另檢查時鐘和經過時間，避免系統暫停背景計時或使用者回調時鐘而延長寬限。這段時間內他人拿到已解鎖的手機也可能直接進入錢包。使用者可手動鎖定，熄屏即終止寬限。MWA 授權視窗保留獨立的鎖定規則。

Android 36 驗收會檢查同一程序內短暫切換、離開超過 15 秒、熄屏後快速返回和升級後冷啟動。任何一項失敗都會阻止驗證 ZIP 與更新紀錄發布。
