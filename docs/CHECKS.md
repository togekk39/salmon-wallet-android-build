# 上游原始碼檢查

從配方根目錄執行 `scripts/check-upstream.sh work/upstream`。先在該上游目錄用選定版本的 Node 和 pnpm 完成 `pnpm install --frozen-lockfile`，保持 Git 追蹤檔案原樣，且先不要產生原生目錄。這個順序讓 `check:fingerprint` 可以檢查上游的基準。腳本不會重寫該基準。請只在沒有簽署金鑰、寫入權杖或真實錢包資料的隔離環境執行。

| 檢查 | 判定範圍 |
| --- | --- |
| 原生指紋與 Git 差異 | 依上游規則比較目前原生依賴與上次基準，檢查執行前後的追蹤檔案 |
| 偵測器測試、`check:no-secrets`、`check:hidden-unicode` | 執行上游的測試案例，掃描錢包敏感資料與隱藏字元 |
| `check:single-kit`、`check:audit` | 檢查鎖檔內的 Solana 套件及 npm 已知的高危、重大通報。服務無法連線也會失敗 |
| `check:contracts`、`check:architecture`、`check:backend-routes`、`check:e2e-selectors` | 檢查 Powerups 契約、API 分層、路由、錯誤分類和端對端測試選擇器 |
| `test:security` | 執行 shared 的安全性回歸測試 |
| mobile、shared、ui | 逐一執行 `typecheck`、`lint` 和 `test:coverage`，沿用上游 Jest 或 Vitest 設定及覆蓋率下限，每套最多用兩個 worker |

`check:backend-routes` 依官方 CI 讀取 [後端的公開契約索引](https://raw.githubusercontent.com/Salmon-HQ/salmon-wallet-backend/staging/docs/features/index.json)。這個外部檢查會隨時間變動，既不執行下載的程式，也不將該索引或測試端點編入 APK。它不能證明正式服務可用。裝置啟動、MWA、Seed Vault 和保留測試資料的升級流程仍需另外驗證。

腳本會繼續跑完其餘檢查，只要有一項失敗就傳回非零狀態。公開日誌只列出檢查名稱與結果，避免測試失敗時把資料樣本帶進日誌。詳細紀錄在忽略的 `work/checks.*` 目錄，僅供本機檢查，不要上傳。若結果不一致，先確認 SHA、工具版本及鎖檔相符，再查私人日誌內的隨機測試順序編號，保留原始失敗紀錄。

## 首次驗證結果

[配方 135b690](https://github.com/togekk39/salmon-wallet-android-build/commit/135b690edeb8af307feff254aaf6f92896932680) 在 [GitHub Actions 的 quality 工作](https://github.com/togekk39/salmon-wallet-android-build/actions/runs/50692130604/job/156421590438) 上完成全部 21 項檢查。mobile、shared、ui 的型別檢查、lint、單元測試及覆蓋率門檻均通過，執行後的追蹤檔案沒有變動。這個結果只涵蓋上游原始碼，不代表同一次執行的其他工作、APK 或簽署流程也通過。

本機另跑至安全性測試，170 項檢查工具測試及 13 項 shared 安全性測試均通過。原生指紋與上游 1.5.0 基準 `83f5a328ab5ac69ce8528e59741e8b82ecf252cf` 一致。後端契約涵蓋 23 條路由，46 個錯誤碼均有分類。確認上述 Actions 工作完成後，停止本機重複的型別檢查，其餘套件結果以該次 Actions 紀錄為準。

## 首次鎖檔稽核

本機檢查 [22c5a0b9](https://github.com/Salmon-HQ/salmon-wallet-frontend/commit/22c5a0b9311d31cc8f2f57f6ccd553f5d03f87a1) 時，Node 24.21.0、pnpm 10.34.5 的 `pnpm check:audit` 通過上游 high 門檻。`pnpm audit --json` 回傳 1，列出 0 個 high、0 個 critical 及 9 筆 moderate，涉及下列 5 項不同的通報。

| 相依路徑 | 筆數 | 通報 |
| --- | ---: | --- |
| mobile → react-native-svg → css-select → css-what 6.2.2 及 extension → wxt → linkedom → css-select → css-what 8.0.0 | 6 | [GHSA-4x64-245j-54h4](https://github.com/advisories/GHSA-4x64-245j-54h4)、[GHSA-2xp8-p559-r942](https://github.com/advisories/GHSA-2xp8-p559-r942)、[GHSA-9j36-46c5-8qff](https://github.com/advisories/GHSA-9j36-46c5-8qff) |
| mobile → Jest preset → 測試工具 → glob 7.2.3 | 1 | [GHSA-c6wh-w8c3-cv3g](https://github.com/advisories/GHSA-c6wh-w8c3-cv3g) |
| ESLint 外掛 → semver 7.8.5 或 6.3.1 | 2 | [GHSA-rfgr-cjwv-66j6](https://github.com/advisories/GHSA-rfgr-cjwv-66j6) |

發布前須審查行動版是否把不受信任的 SVG 或 CSS 選擇器傳給受影響的程式，並追蹤上游修正。單憑鎖檔無法判定發行版中是否有程式路徑會觸發這些問題。本配方未擅自改動上游依賴。
