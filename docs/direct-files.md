# 修改檔案清單

可在已取得固定上游提交的建置專案中執行 `python3 scripts/check-direct-tree.py`，由乾淨的 Git 工作副本重播這次修改。確認 `work/upstream` 的 HEAD 與 [驗收報告](direct-validation.md) 相符。指令不會執行上游程式、啟動簽署或讀取個人錢包。

## 建置專案

以下為相對主分支基準 `e11cb75` 的 53 個追蹤檔案，包括這份清單。產物與個人資料不進 Git。

| 異動 | 路徑 |
|---|---|
| 修改 | `.github/actions/source/action.yml` |
| 新增 | `.github/workflows/direct-build.yml` |
| 新增 | `.github/workflows/direct-check.yml` |
| 新增 | `.github/workflows/direct-integration.yml` |
| 新增 | `.github/workflows/direct-traffic.yml` |
| 修改 | `README.md` |
| 新增 | `docs/backend-dependency-audit.md` |
| 新增 | `docs/backend-source-index.md` |
| 新增 | `docs/direct-evidence/chains.txt` |
| 新增 | `docs/direct-evidence/compile.txt` |
| 新增 | `docs/direct-evidence/local.txt` |
| 新增 | `docs/direct-evidence/mwa.txt` |
| 新增 | `docs/direct-evidence/network-final.txt` |
| 新增 | `docs/direct-evidence/network.txt` |
| 新增 | `docs/direct-evidence/providers.txt` |
| 新增 | `docs/direct-evidence/readback.txt` |
| 新增 | `docs/direct-evidence/settings-extended.txt` |
| 新增 | `docs/direct-evidence/settings.txt` |
| 新增 | `docs/direct-evidence/tools.json` |
| 新增 | `docs/direct-evidence/upgrade.txt` |
| 新增 | `docs/direct-files.md` |
| 新增 | `docs/direct-rpc.md` |
| 新增 | `docs/direct-source-index.md` |
| 新增 | `docs/direct-validation.md` |
| 新增 | `patches/mwa/05-direct-rpc.patch` |
| 新增 | `patches/mwa/06-reviewed-lock.patch` |
| 修改 | `scripts/assemble.sh` |
| 修改 | `scripts/audit-mwa-lock.py` |
| 新增 | `scripts/check-direct-public.py` |
| 新增 | `scripts/check-direct-tree.py` |
| 新增 | `scripts/direct_lock.py` |
| 修改 | `scripts/emulator-smoke.sh` |
| 修改 | `scripts/install.sh` |
| 新增 | `scripts/inventory-direct.py` |
| 修改 | `scripts/package-mwa.py` |
| 修改 | `scripts/prepare.py` |
| 修改 | `scripts/verify-apk.py` |
| 新增 | `tests/direct/bitcoin.sh` |
| 新增 | `tests/direct/bitcoin.ts` |
| 新增 | `tests/direct/local.ts` |
| 新增 | `tests/direct/run-local.sh` |
| 新增 | `tests/direct/upstream-unit.patch` |
| 新增 | `tests/direct/validator.sh` |
| 修改 | `tests/mwa-client/app/src/main/AndroidManifest.xml` |
| 新增 | `tests/mwa-client/app/src/main/java/io/github/togekk39/mwaclient/ImportVector.java` |
| 修改 | `tests/mwa-client/app/src/main/java/io/github/togekk39/mwaclient/LockProbe.java` |
| 修改 | `tests/mwa-session.py` |
| 新增 | `tests/network/AndroidManifest.xml` |
| 新增 | `tests/network/android.py` |
| 新增 | `tests/network/build.sh` |
| 新增 | `tests/network/rpc-tunnel.py` |
| 修改 | `tests/test_apk.py` |
| 修改 | `tests/test_mwa_package.py` |

## Android、共用套件與測試

套用後相對固定上游共 75 個不同路徑。新版執行期差異檔涉及 61 個檔案，依賴差異檔涉及 2 個，其中鎖定檔重疊。另有 10 個對應的上游測試檔。沿用的包名與助記詞長度差異額外涉及 3 個路徑。測試差異不會打進 APK。

| 異動 | 路徑 |
|---|---|
| 修改 | `apps/mobile/__tests__/app/password.test.tsx` |
| 修改 | `apps/mobile/app/(app)/(tabs)/index.tsx` |
| 修改 | `apps/mobile/app/(app)/send/review.tsx` |
| 修改 | `apps/mobile/app/(app)/settings/index.tsx` |
| 修改 | `apps/mobile/app/(auth)/analytics-consent.tsx` |
| 修改 | `apps/mobile/app/(auth)/success.tsx` |
| 修改 | `apps/mobile/app/_layout.tsx` |
| 修改 | `apps/mobile/babel.config.js` |
| 修改 | `apps/mobile/index.js` |
| 修改 | `apps/mobile/src/components/AccountAvatar/AccountAvatar.tsx` |
| 修改 | `apps/mobile/src/components/AccountAvatarPanel/AccountAvatarPanel.tsx` |
| 修改 | `apps/mobile/src/components/NftCard/NftCard.tsx` |
| 修改 | `apps/mobile/src/components/NftMedia/NftMedia.tsx` |
| 新增 | `apps/mobile/src/components/PrivateImage.tsx` |
| 修改 | `apps/mobile/src/components/TokenLogo/TokenLogo.tsx` |
| 修改 | `apps/mobile/src/components/TransactionConfirmation/RequesterRow.tsx` |
| 修改 | `apps/mobile/src/components/TransactionDetail/TransactionDetailTransfer.tsx` |
| 修改 | `apps/mobile/src/components/TrustedAppsSelector/TrustedAppsSelector.tsx` |
| 修改 | `apps/mobile/src/components/WalletHeader/WalletHeader.tsx` |
| 修改 | `apps/mobile/src/providers/AppProviders.tsx` |
| 新增 | `apps/mobile/src/settings/RpcSettings.tsx` |
| 修改 | `package.json` |
| 修改 | `packages/shared/package.json` |
| 修改 | `packages/shared/src/analytics/transport.ts` |
| 修改 | `packages/shared/src/api/client.ts` |
| 修改 | `packages/shared/src/api/config.ts` |
| 修改 | `packages/shared/src/api/services/bitcoin.ts` |
| 修改 | `packages/shared/src/api/services/ethereum.ts` |
| 修改 | `packages/shared/src/api/services/network.ts` |
| 修改 | `packages/shared/src/api/services/powerups.ts` |
| 修改 | `packages/shared/src/api/services/solana.ts` |
| 修改 | `packages/shared/src/api/services/tokens.ts` |
| 修改 | `packages/shared/src/blockchain/solana/SolanaAccount.test.ts` |
| 修改 | `packages/shared/src/blockchain/solana/SolanaAccount.ts` |
| 修改 | `packages/shared/src/blockchain/solana/SolanaReadAccount.ts` |
| 修改 | `packages/shared/src/blockchain/solana/confirm.test.ts` |
| 修改 | `packages/shared/src/blockchain/solana/confirm.ts` |
| 修改 | `packages/shared/src/blockchain/solana/known-mints.ts` |
| 修改 | `packages/shared/src/blockchain/solana/networks.ts` |
| 修改 | `packages/shared/src/blockchain/solana/signature-status.test.ts` |
| 修改 | `packages/shared/src/blockchain/solana/signature-status.ts` |
| 修改 | `packages/shared/src/blockchain/solana/solana-transfer.test.ts` |
| 修改 | `packages/shared/src/blockchain/solana/transfer.ts` |
| 修改 | `packages/shared/src/config/explorers.ts` |
| 新增 | `packages/shared/src/direct/bitcoin.ts` |
| 新增 | `packages/shared/src/direct/endpoints.ts` |
| 新增 | `packages/shared/src/direct/market.ts` |
| 新增 | `packages/shared/src/direct/rpc.ts` |
| 新增 | `packages/shared/src/direct/solana.ts` |
| 修改 | `packages/shared/src/hooks/useAccountActivity.test.tsx` |
| 修改 | `packages/shared/src/hooks/useAccountActivity.ts` |
| 修改 | `packages/shared/src/hooks/useAvailableNetworks.test.ts` |
| 修改 | `packages/shared/src/hooks/useAvailableNetworks.ts` |
| 修改 | `packages/shared/src/hooks/useBalance.ts` |
| 修改 | `packages/shared/src/hooks/useEnsureMirrorNetworks.ts` |
| 修改 | `packages/shared/src/hooks/useSendFlowState.test.tsx` |
| 修改 | `packages/shared/src/hooks/useSendFlowState.ts` |
| 修改 | `packages/shared/src/hooks/useSendTransaction.test.tsx` |
| 修改 | `packages/shared/src/hooks/useSendTransaction.ts` |
| 修改 | `packages/shared/src/index.ts` |
| 修改 | `packages/shared/src/locales/en/translation.json` |
| 修改 | `packages/shared/src/locales/es/translation.json` |
| 修改 | `packages/shared/src/powerups/swap/api.ts` |
| 修改 | `packages/shared/src/types/blockchain.ts` |
| 修改 | `packages/shared/src/types/send.ts` |
| 修改 | `packages/shared/src/utils/avatar.ts` |
| 修改 | `packages/shared/src/utils/derived-accounts.ts` |
| 修改 | `packages/shared/src/utils/mwa-sign.test.ts` |
| 修改 | `packages/shared/src/utils/network.ts` |
| 修改 | `packages/shared/src/utils/networkDisplay.ts` |
| 修改 | `packages/shared/src/utils/url.ts` |
| 修改 | `pnpm-lock.yaml` |

## 另沿用的舊版差異

這些來源檔在 12／24 詞選擇或 MWA 身分設定時就有修改，這次沒有改動原有差異檔。兩份語言檔在既有與新版差異中都有變更，前表已列出。

| 異動 | 路徑 |
|---|---|
| 修改 | `apps/mobile/app.json` |
| 修改 | `apps/mobile/app/(auth)/create.tsx` |
| 修改 | `apps/mobile/app/(auth)/seed-warning.tsx` |

Android 原生專案由 Expo 在建置時產生。其未簽署與 R8 設定沿用 `patches/02-unsigned.patch` 及 `patches/mwa/03-r8.patch`。原始碼封存不含 node_modules、Gradle 快取、私人憑證及簽署紀錄。
