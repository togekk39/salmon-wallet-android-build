# 社群版簽署手冊

## 建立固定身分

只在受信任且離線的本機，以 JDK 21 在 Git 儲存庫以外建立金鑰。以下示範首版初始化。如果已有使用中的社群憑證，請先找回原有的加密備份。不可重建一把金鑰假裝能延續原簽章。

```bash
umask 077
mkdir -m 700 "$HOME/salmon-signing" && cd "$HOME/salmon-signing" || exit 1
keytool -genkeypair -keystore community.p12 -storetype PKCS12 \
  -alias community -keyalg RSA -keysize 4096 -validity 12000 \
  -dname 'CN=Unofficial Salmon Wallet Community Android'
keytool -list -v -keystore community.p12 -alias community
keytool -exportcert -keystore community.p12 -alias community -file community.der
sha256sum community.der
```

在提示出現時輸入密碼，不放入命令列、腳本、工作流程或剪貼簿紀錄。使用獨立產生的長隨機密碼。PKCS12 範例的儲存庫與金鑰密碼相同。把公開 DER 的 SHA-256（小寫 64 字元、無冒號）經第二人核對後填入 `config/upstream.json` 的 `certificateSha256`，並透過獨立的可信管道公告。金鑰、明文密碼與 Base64 內容都不可提交。

將加密的 `community.p12` 複製到兩份離線加密媒體，分放不同安全位置，復原密碼置於獨立密碼管理器。記錄 alias、檔案雜湊、公開憑證指紋、有效期、包名和最近一次已發布的 versionCode。以另一部隔離電腦從備份匯出公開憑證並比對指紋，定期做復原演練。金鑰遺失會使既有安裝的後續更新受到影響。

## 設定 GitHub

1. 在 Settings → Environments 建立 `android-signing`，只准 `main` 部署。啟用 Required reviewers 及 Prevent self-review，停用管理員略過保護。指定能獨立審查的維護者。若帳號方案不支援，請維持簽署關閉。先在 Settings → Rules 保護主分支、限制標籤改寫及要求 PR 審查。
2. 只在這個 Environment 設定四個同名 Secrets。不要在倉庫、組織層級複製。於受信任且已驗證 GitHub CLI 身分的電腦操作。下面透過管線傳遞金鑰，不印出到畫面。另三個命令依 CLI 的隱藏輸入提示輸入儲存庫密碼、金鑰 alias 及金鑰密碼。Base64 沒有加密效果。

```bash
repo=togekk39/salmon-wallet-android-build
set -o pipefail
openssl base64 -A -in community.p12 | gh secret set ANDROID_KEYSTORE_BASE64 --repo "$repo" --env android-signing
gh secret set ANDROID_KEYSTORE_PASSWORD --repo "$repo" --env android-signing
gh secret set ANDROID_KEY_ALIAS --repo "$repo" --env android-signing
gh secret set ANDROID_KEY_PASSWORD --repo "$repo" --env android-signing
```

3. 確認有正式版 SHA 與[證據](TRACKING.md)。以 PR 審查上游差異、配方、授權、供應鏈、統計與 API 使用許可、端點、包名、相容性與裝置測試。仍有未釐清事項時保持 `stable: null`。完成後才可將 `stable.reviewed` 設為布林值 `true`，並在 Settings → Secrets and variables → Actions → Variables 設定儲存庫變數 `COMMUNITY_SIGNING_ENABLED=true`。只設 Secrets 不會開啟簽署。
4. 每次核准前，打開同一個 Run 的摘要，核對來源完整 SHA、main 提交、上次成功發行差異、未簽署 APK SHA-256、權限、測試與裝置驗收。確認 `review-…` 附件為本次執行。同意後才允許新 runner 讀取環境金鑰。若審查失敗就拒絕。缺少必要 Secrets、未啟用防自審或審查設定無法驗證，流程無法簽署。
5. 簽署工作只下載該 run/attempt 的指定未簽署 Artifact，重查發行紀錄、雜湊、套件、版本與 Manifest，再以 SDK 簽署。覆核工作在獨立 runner 驗證簽章及雜湊、建立 GitHub attestation。最後由唯一持有 `contents: write` 的發布工作核對已驗證的附件並建立草稿。見 [APK 驗證](APK.md) 與 [發布程序](PUBLISH.md)。

每次拒絕或失敗後請從最新 main 啟動全新執行。重跑時選 **Re-run all jobs**。只重跑失敗工作會因嘗試次數不同而拒用舊附件。
