# APK 驗證與隔離簽署

以下指令在建置倉庫根目錄執行。使用 Python 3.11 以上、JDK 21、Android SDK Build Tools 37.0.0 及 Command-line Tools 的 `apkanalyzer`。設定 `ANDROID_HOME` 指向可信 SDK。驗證時應從自己審閱的 recipe commit 執行腳本，從受信任的設定檔和發布紀錄取得預期值，不能從待查 APK 複製預期值。

```bash
package=io.github.togekk39.salmonwallet
python3 -I scripts/verify-apk.py candidate "$unsigned" "$package" "$version" "$code"
python3 -I scripts/verify-apk.py unsigned "$unsigned" "$package" "$version" "$code"
python3 -I scripts/verify-apk.py signed "$signed" "$package" "$version" "$code" "$pin"
```

`version` 是上游 app.json 的 expo.version，`code` 是本社群通道的 versionCode，`pin` 為獨立核對的憑證 SHA-256（64 位小寫十六進位字元，不含冒號）。成功時標準輸出是一個 JSON 物件，列出套件、版本、ABI、權限、APK SHA-256、憑證指紋和警告。未簽署檔的憑證欄位為 null，不能直接安裝。

- `candidate` 只供隔離分析，接受帶有端點警告的未簽署 APK。其他檢查不通過仍會失敗。
- `unsigned` 供簽署前使用。有任何端點警告都會停止。
- `signed` 只接受符合指定指紋的單一簽署者，且必須通過 `apksigner verify --verbose --print-certs` 的 v2 和 v3 驗證。拒絕 Android Debug 憑證。

僅 [MWA 整合測試](MWA-TEST.md) 使用獨立的 `mwa-unsigned` 和 `mwa-signed` 模式，限定測試包名與標籤，保留既有端點警告，同時要求正式端點存在。正式簽署腳本不接受該身分。

## 檢查範圍

1. 檢查 ZIP 項目、DEX 與 JS bundle 是否存在、arm64-v8a 原生程式庫 ELF 標頭及 `zipalign -c -P 16 4`。未簽署檔不能含既有簽章區塊或 JAR 簽章。若 Gradle 輸出尚未對齊，須先在建置階段對齊，才能計算供核准的雜湊。
2. 使用 `aapt dump badging` 和 `apkanalyzer manifest print` 核對啟動 Activity、非官方顯示名稱、套件、版本、備份、明文傳輸、debug/test 屬性、provider authorities、MWA intent 及 Expo Updates 停用狀態。
3. 權限白名單和必要權限位於 `scripts/verify-apk.py`。權限須與上游插件、原生依賴和合併後的 Manifest 一起審閱。新增或缺少必要權限時先找出來源，勿直接放寬規則。
4. 逐一掃描解壓後的檔案，尋找本機、開發、測試網、staging 與 Expo OTA 網址，並確認 JS 中可找到上游正式 API、靜態服務和 Solana 主網備援網址。這是保守的字串檢查。上游環境表及可選的 devnet、testnet 即使未啟用，也可能觸發阻擋。壓縮、動態組合的網址及執行期下載的 RPC 設定可能無法辨認。需比對固定 SHA 的原始碼、打包環境與實機流量，確認實際選用的服務，經審查後才可修改判定規則。不要移除上游功能或以繞過檢查的方式發布。

## 需在裝置上確認的連結

上游 `22c5a0b9311d` 產生的原生 Manifest 同時註冊 `salmonwallet:`、`exp+salmon-wallet:` 和 MWA 使用的 `solana-wallet:`。前兩者由 MainActivity 接收，第三者由 MwaActivity 接收。已停用 Expo OTA 仍可能保留 Expo 的 URI scheme。發行前需要在社群版單獨安裝及與原廠版並存時，確認連結開啟正確 App 並且不能載入外部 JS，避免把呼叫送到其他錢包。

## 金鑰邊界與測試

`scripts/sign-apk.sh` 只在乾淨的受保護簽署 job 執行。呼叫方須先確認來源、run、artifact ID、雜湊與核准。腳本用私有暫存目錄複製輸入，嚴格驗證未簽署檔，檢查 keystore 公開憑證，再用 SDK 簽署並重驗。未通過時不輸出已簽署成品。禁止在執行上游程式的 runner 使用此腳本或提供正式金鑰。

```bash
scripts/sign-apk.sh "$unsigned" "$signed" "$package" "$version" "$code" "$pin"
```

測試用 `python3 tests/test_apk.py -v`。需安裝 `platforms;android-37.0` 才能執行 SDK 整合測試。測試在暫存目錄以 aapt2、javac、d8 和 SDK 的 ARM64 範例程式庫建一個非錢包測試 APK，使用隨機密碼和一次性測試金鑰，結束後清除。測試不需 Secrets，不能證明錢包已經建好、可安裝或可覆蓋更新。仍須在測試裝置驗證啟動、資料保留、MWA、Seed Vault 及離線狀態。

## 首次 Hermes 匯出的端點檢查

針對 [初次查核基準](VALIDATION.md) 的 Android Expo 匯出執行同一個掃描函式，結果為**阻擋正式簽署**。掃描對象為獨立匯出的 `index-10bcaac1f41deba129716a4857a4355d.hbc`，共 13,973,619 位元組，該 JS 檔 SHA-256 為 `b7373b9efee6ea14e4e4893fe7664c59d4c170ecde21eeff035f8325fb1fef6b`。此雜湊不可用於驗證 APK。

- 已找到預期的正式 API、靜態服務及 Solana 主網備援網址。
- 同時找到上游 staging API、`https://api.devnet.solana.com`、mempool.space 和 blockstream.info 的測試網網址及 `http://localhost:8081`。未找到 `https://u.expo.dev`。
- 掃描結果另含 `debug`。Hermes 的相鄰字串可能產生誤報。字串存在無法證實實際有連線，也無法證明只使用正式端點。請保留阻擋，審閱合約、分支及實機流量。

以本機 Expo Android 匯出目錄 `work/js-export` 重查時，可在 recipe 根目錄執行以下指令。記憶體中的 ZIP 只傳遞單一 bundle 給掃描函式，完整 APK 仍需另驗。

```bash
python3 -I - <<'PY'
import hashlib, io, json, runpy, zipfile
from pathlib import Path
root = Path("work/js-export")
bundle = json.loads((root / "metadata.json").read_text())["fileMetadata"]["android"]["bundle"]
path = (root / bundle).resolve()
assert path.is_relative_to(root.resolve())
data = path.read_bytes()
print(len(data), hashlib.sha256(data).hexdigest())
policy = runpy.run_path("scripts/verify-apk.py")
warnings = set()
with zipfile.ZipFile(io.BytesIO(), "w") as z:
    z.writestr(policy["BUNDLE"], data)
    policy["scan"](z, z.getinfo(policy["BUNDLE"]), warnings)
print(sorted(warnings))
PY
```
