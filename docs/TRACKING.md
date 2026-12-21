# 追蹤上游與審查候選版本

預設排程只自動執行 [MWA 專用版](MWA-AUTO.md)。下文描述獨立的 `community` 通道。可於手動執行時選 `community`，或在審查後將儲存庫變數 `COMMUNITY_TRACKING_ENABLED` 設為 `true` 一併排程。正式版簽署另有獨立的開關及審查要求。

[上游查核](UPSTREAM.md) 說明為何初始設定只建置開發候選。排程與手動檢查都使用 [config/upstream.json](../config/upstream.json)。識別單位由通道、上游完整 SHA、本專案建置提交的完整 SHA 組成。即使只改本專案的文件，提交改變也會產生新候選，穩定通道仍需逐次核准。

## 排程與手動重試

將 `.github/workflows/track-upstream.yml` 合併到預設分支，確認儲存庫允許 GitHub Actions。到 **Actions** 選取該工作流程，檢查最近一次執行、各 job 的摘要與附件。排程依 UTC 每六小時執行一次，尖峰時可能延遲。需要立即重新檢查時，從預設分支按 **Run workflow**。若 GitHub 因公開儲存庫 60 天沒有活動而停止排程，在該流程頁按 **Enable workflow**，再手動執行驗證。詳見 [GitHub 排程事件說明](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)。

在本機只查詢、不建置時，從本專案的根目錄執行以下命令。公開資料可以匿名讀取，若有權限或 API 配額限制，使用僅具本專案 `contents:read`、`actions:read` 的 `GH_TOKEN`。不要將令牌帶入執行上游程式的環境。

```bash
export GITHUB_REPOSITORY=togekk39/salmon-wallet-android-build
export GITHUB_SHA="$(git rev-parse HEAD)"
python3 scripts/resolve-upstream.py --channel development --output work/development.json
python3 scripts/resolve-upstream.py --channel stable --output work/stable.json
python3 -m unittest discover -s tests -p 'test_resolve.py' -v
```

## 如何判讀檢查結果

- 開發通道讀取官方 `refs/heads/staging` 一次。首次比對以設定檔中的 `development.baseline` 為準。兩者相同時差異清單為空，仍需建立第一個候選。後續比對使用最近一次成功的開發建置。
- 只認可本儲存庫預設分支以排程或手動啟動的追蹤工作流程，且該次完整執行成功、建置提交與嘗試次數均符合的 `success-development-<上游SHA>-<建置SHA>-<run_attempt>` 附件。附件只用於開發通道去重。附件過期或移除後會回到設定檔基準，可能重建一次。這時無法只憑基準識別基準之後的所有歷史改寫。更換基準前先由人員查核歷史。若要強制重建開發版，可對查詢命令加上 `--rebuild`。
- `build=false` 表示無需建置。當 `stable` 為 `null` 時，只列出 `observed_mobile_tags` 供審查。開發附件沒有正式簽署，不提供安裝，暫用 `versionCode=1`。正式版獨立以[已發布版本紀錄](PUBLISH.md)分配下一個版號。
- 查看 `compare_url`、`files` 及 `sensitive_files`。改名時包含新舊路徑。GitHub 比對結果達 300 個檔案時，改用兩端完整 Git 樹比對，資料截斷就停止。首次穩定版以提交連結作為起點，須審查完整來源。摘要最多列 100 個路徑，完整結果在候選 JSON。
- 除 `docs/` 下的 Markdown 以外，一律列為敏感變更。依序檢查 CI 與安裝腳本、鎖檔、建置工具、權限與原生模組、金鑰與交易相關程式、API/RPC、OTA。初次建置、本專案提交變動或任何敏感變更都會要求審查。穩定通道每次都要審查。測試通過不能替代人工安全審閱。
- API 讀取失敗、官方倉庫 ID 或預設分支改變、未知行動版標籤、已核准的標籤消失或移動、歷史不再是快轉時，請停下來查看錯誤及上游 Git 紀錄。確認原因後再執行，勿為消除錯誤而跳過比對或強制更新分支。有暫時性錯誤時，讀取請求最多嘗試三次。每份 API 清單最多讀 100 頁，單次回應上限 16 MiB。超出限制須另行審查。

## 提出穩定版核准

確認官方行動版發布證據與完整提交對應後，透過受保護分支的 PR 將 `stable` 從 `null` 改為含下列欄位的 JSON 物件。請保留證據供審查者重查，無法確認時維持關閉。

| 欄位 | 核對內容 |
| --- | --- |
| `version` | 三段數字，與該 SHA 的 `apps/mobile/app.json` 中 `expo.version` 及 `apps/mobile/native-fingerprint.json` 中 `version` 一致 |
| `sha` | 官方倉庫的完整 40 字元小寫 commit SHA |
| `ref` | 優先使用對應的 `refs/tags/mobile/vX.Y.Z`。如有其他可靠的官方版本對應，可填入與 `sha` 完全相同的值，此時另檢查該提交可從上游 `main` 追溯。只存在於 fork 的物件不接受 |
| `evidence` | 指向上游 GitHub 倉庫、`docs.salmonwallet.io` 或 `www.salmonwallet.io` 的 HTTPS 連結。腳本限制來源，審查者須親自核對內容能證明該行動版出自指定提交 |
| `reviewed` | 完成來源、相容性、風險及發布審查後，才可在核准 PR 設為布林值 `true`。每次簽署另需受保護 Environment 的獨立審核。 |

證據僅以人工審查確認。不可只因出現標籤、版本號相同或 `main` 前進就放行。另依[簽署手冊](SIGNING.md)設定憑證及保護機制。已發布的同一組來源與建置提交會略過，即使指定強制重建也不會再發布。
