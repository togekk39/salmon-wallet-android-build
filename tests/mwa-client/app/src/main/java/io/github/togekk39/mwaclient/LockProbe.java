package io.github.togekk39.mwaclient;

import android.accessibilityservice.AccessibilityServiceInfo;
import android.app.Activity;
import android.app.Instrumentation;
import android.app.UiAutomation;
import android.graphics.Rect;
import android.os.Bundle;
import android.os.SystemClock;
import android.view.accessibility.AccessibilityNodeInfo;
import java.util.Set;

/** Fresh AVD only. Returns allowlisted controls and geometry, never field or label contents. */
public final class LockProbe extends Instrumentation {
    private static final String WALLET = "io.github.togekk39.salmonwallet.mwatest";
    private static final Set<String> KNOWN = Set.of(
            "account-add-method-watch-only", "account-add-watch-only-input", "account-add-watch-only-continue-button",
            "account-add-name-input", "account-add-confirm-button", "account-add-reauth-password",
            "account-add-reauth-confirm-button", "account-name-input", "account-name-save-button",
            "settings-item-developer-networks", "settings-item-unverifiedTokens", "settings-item-help",
            "settings-item-security", "settings-item-language", "settings-item-about", "settings-item-trusted-apps",
            "settings-item-accounts", "settings-panel-accounts", "account-add-button", "confirm-dialog-confirm",
            "confirm-dialog-password", "confirm-dialog-hold", "confirm-dialog-error", "test-watch-rename",
            "test-watch-card", "test-watch-remove", "test-watch-active", "test-watch-renamed", "test-other-card",
            "lock-screen", "lock-overlay", "lock-password-input", "lock-unlock-button",
            "lock-error", "lock-throttle-notice", "lock-biometric-button", "lock-notice",
            "select-create-button", "wallet-init-error", "update-required", "home-screen",
            "seed-warning-body", "seed-warning-continue-button", "seed-backup-later", "phrase-reminder-later", "phrase-reminder-open", "seed-length-12", "seed-length-24",
            "wallets-screen", "wallets-add-wallet", "settings-screen", "rpc-test-0", "rpc-save",
            "rpc-http", "rpc-ws", "rpc-chain-solana-localnet", "rpc-chain-bitcoin-regtest", "rpc-done",
            "rpc-genesis", "settings-developer-networks-toggle", "settings-unverified-tokens-toggle",
            "developer-on", "unverified-on", "balance-chain-selector-option-solana-localnet",
            "screen-header-back-button", "analytics-consent-decline", "balance-chain-selector", "balance-chain-selector-option-solana-devnet",
            "balance-chain-selector-option-solana-mainnet", "balance-chain-selector-option-bitcoin-mainnet",
            "balance-chain-selector-option-solana-testnet", "balance-chain-selector-option-bitcoin-testnet",
            "balance-chain-selector-option-bitcoin-regtest", "only-on", "only-off", "failover-on", "failover-off", "no-nodes",
            "node-healthy", "node-failed", "node-invalid", "node-saved", "node-edit", "node-delete", "node-promote", "rpc-test-1",
            "balance-as-of", "home-receive-button", "receive-qr-code", "receive-copy-button",
            "wallet-header-account-switcher", "wallet-header-copy-address", "balance-load-error",
            "token-list-error", "home-loading", "rpc-endpoints", "wallet-header-settings-button",
            "select-recover-button", "recover-paste-button", "recover-next-button", "recover-invalid-phrase",
            "onboarding-networks-option-solana-only", "onboarding-networks-option-solana-bitcoin", "password-input", "password-confirm-input",
            "password-submit-button", "success-go-to-wallet-button", "biometric-skip-button",
            "create-backed-up-button", "create-seed-12-words", "create-seed-24-words");
    private String paymentMint;
    private String destination;
    private int fee;
    // Read only a bounded, public network fee within the disposable review.
    private void findFee(AccessibilityNodeInfo node, int depth) {
        if (node == null || depth > 18 || node.isPassword() || !node.isVisibleToUser()
                || !WALLET.equals(node.getPackageName())) return;
        String row = String.valueOf(node.getText());
        if (bitcoin && row.equals("~0.00000446 BTC")) fee = 446;
        if (!bitcoin && row.matches("~0[.]00000[5-9][0-9]{0,3} SOL")) {
            fee = new java.math.BigDecimal(row.substring(1, row.length()-4)).movePointRight(9).intValueExact();
        }
        for (int i = 0; i < node.getChildCount(); i++) findFee(node.getChild(i), depth + 1);
    }
    private static final Set<String> PAYMENT = Set.of("home-send-button","balance-chain-selector-option-solana-devnet",
        "send-recipient-input","send-continue-button","send-selected-token","send-amount-input","send-review-button",
        "send-confirm-address","send-confirm-amount","send-review-network","send-confirm-button","send-review-fee",
        "send-review-insufficient","send-failure","tx-success-continue-button","send-recipient-screen","send-review-screen",
        "send-amount-screen","token-row-SOL","test-spl","funded-btc","send-review-summary","settings-developer-networks-toggle");
    private final Bundle result = new Bundle();
    private int visited;
    private boolean accountTest;
    private String controlledId;
    private boolean watchBadge;
    private boolean renamed;
    private boolean accountActive;
    private boolean settings;
    private String rpcAction;
    private boolean testWrongNetwork;
    private boolean localLedger, bitcoin;
    private String genesis;

    // Match only known English controls in the RPC modal. Never read an input.
    private String rpcControl(AccessibilityNodeInfo node) {
        if (!settings || node.isEditable() || node.isPassword() || !node.isVisibleToUser()) return null;
        if (node.isCheckable()) {
            String label = String.valueOf(node.getContentDescription());
            if (label.equals("Only my nodes · block optional services")) return node.isChecked() ? "only-on" : "only-off";
            if (label.equals("Automatic failover")) return node.isChecked() ? "failover-on" : "failover-off";
        }
        String type = String.valueOf(node.getClassName());
        if (!type.equals("android.widget.TextView") && !type.equals("android.widget.Button")) return null;
        String caption = String.valueOf(node.getText() != null ? node.getText() : node.getContentDescription());
        if (caption.equals("Could not save. Check URLs, duplicates and available space.")) return "node-invalid";
        if (caption.equals("No allowed endpoints")) return "no-nodes";
        if (caption.equals("Saved on this device")) return "node-saved";
        if (caption.matches("Network verified · [0-9]+ ms")) return "node-healthy";
        if (caption.equals("Connection or network check failed")) return "node-failed";
        if (caption.equals("Delete")) return "node-delete";
        if (caption.equals("Edit")) return "node-edit";
        if (caption.equals("Use as primary")) return "node-promote";
        return null;
    }

    @Override public void onCreate(Bundle arguments) {
        super.onCreate(arguments);
        localLedger = arguments != null && "local".equals(arguments.getString("endpoint"));
        bitcoin = arguments != null && "regtest".equals(arguments.getString("endpoint"));
        if (bitcoin) localLedger = true;
        if (localLedger) genesis = arguments.getString("genesis");
        accountTest = arguments != null && "accounts".equals(arguments.getString("screen"));
        settings = arguments != null && "rpc".equals(arguments.getString("screen"));
        rpcAction = settings || accountTest ? arguments.getString("rpcAction") : null;
        testWrongNetwork = settings && "devnet".equals(arguments.getString("endpoint"));
        if(arguments!=null && "settlement".equals(arguments.getString("screen"))){
            paymentMint=arguments.getString("mint");
            destination=arguments.getString("destination");
            rpcAction=arguments.getString("rpcAction");
        }
        start();
    }

    // This branch is used solely on a fresh CI emulator with one generated
    // wallet and a public watch-only fixture. Dynamic account IDs never leave it.
    private String viewId(AccessibilityNodeInfo node) {
        String id = node.getViewIdResourceName();
        if (id != null && id.startsWith(WALLET + ":id/")) id = id.substring(WALLET.length() + 4);
        return id;
    }
    private void findFixture(AccessibilityNodeInfo node, int depth) {
        if (node == null || depth > 80 || ++visited > 3000 || !WALLET.equals(node.getPackageName())) return;
        String id = viewId(node);
        if (id != null && !node.isPassword() && (id.startsWith("wallet-card-") ||
                (id.startsWith("account-item-") && !id.startsWith("account-item-watch-only-")))) {
            String caption = String.valueOf(node.getContentDescription());
            if (caption.matches("Offline(One|Two)(, active)?")) {
                controlledId = id.substring(id.startsWith("wallet-card-") ? "wallet-card-".length() : "account-item-".length());
                renamed = caption.startsWith("OfflineTwo");
                accountActive = caption.endsWith(", active");
            }
        }
        for (int n=0; n<node.getChildCount(); ++n) findFixture(node.getChild(n), depth+1);
    }
    private boolean containsExact(AccessibilityNodeInfo node, String expected, int depth) {
        if(node==null || depth>18 || node.isPassword() || !node.isVisibleToUser() || !WALLET.equals(node.getPackageName()))return false;
        if(expected.equals(String.valueOf(node.getText())) || expected.equals(String.valueOf(node.getContentDescription()))) return true;
        for(int i=0;i<node.getChildCount();i++)if(containsExact(node.getChild(i),expected,depth+1))return true;
        return false;
    }
    private void inspect(AccessibilityNodeInfo node, int depth) {
        if (node == null || depth > 80 || ++visited > 3000) return;
        if (!WALLET.equals(node.getPackageName())) return;
        String id = viewId(node);
        if (accountTest && id != null && controlledId != null) {
            if (id.equals("wallet-rename-" + controlledId)) id = "test-watch-rename";
            if (id.equals("account-item-watch-only-" + controlledId)) watchBadge = true;
            if (id.equals("account-remove-" + controlledId)) id = "test-watch-remove";
            if (id.startsWith("wallet-card-")) {
                if (id.equals("wallet-card-" + controlledId)) {
                    id = "test-watch-card";
                } else id = "test-other-card";
            }
        }
        if (node.isCheckable()) {
            String label = String.valueOf(node.getContentDescription());
            if (label.equals("Developer Networks")) id="settings-developer-networks-toggle";
            if (label.equals("Show unverified tokens")) id="settings-unverified-tokens-toggle";
        }
        boolean solana = paymentMint!=null && paymentMint.matches("[1-9A-HJ-NP-Za-km-z]{32,44}");
        boolean payment = solana || bitcoin;
        if(solana && id!=null && id.equals("token-row-"+paymentMint.substring(0,4)+"…"+paymentMint.substring(paymentMint.length()-4)))id="test-spl";
        // A BTC price card is absent by design with third-party services disabled.
        // Match only the expected amount in the native balance header, never export text.
        if(bitcoin && "balance-amount".equals(id) && containsExact(node,"50 BTC",0)) id="funded-btc";
        if(payment && destination!=null && "send-review-screen".equals(id)) {
            findFee(node,0);
            result.putString("reviewFee", Integer.toString(fee));
            result.putString("reviewAmount",containsExact(node,bitcoin ? "0.001 BTC" : "0.001 SOL",0)?"yes":"no");
            result.putString("reviewRecipient",containsExact(node,destination,0)?"yes":"no");
            result.putString("reviewNetwork",containsExact(node,bitcoin ? "bitcoin-regtest" : localLedger ? "solana-localnet" : "solana-devnet",0)?"yes":"no");
        }
        boolean testField=payment && id!=null && PAYMENT.contains(id);
        if (!testField && (id == null || !KNOWN.contains(id))) id = rpcControl(node);
        if (id != null && (testField || KNOWN.contains(id)) && node.isVisibleToUser() && node.isEnabled()) {
            // Only the public Solana test targets and Save are actionable on this disposable AVD.
            if (id.equals(rpcAction) && !result.containsKey("performed")) {
                boolean ok = false;
                if (testField && destination!=null && destination.matches("[1-9A-HJ-NP-Za-km-z]{32,44}") &&
                        (id.equals("send-recipient-input")||id.equals("send-amount-input")) && node.isEditable() && !node.isPassword()){
                    Bundle value = new Bundle();
                    value.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE,
                        id.equals("send-recipient-input") ? destination : "0.001");
                    ok=node.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT,value);
                } else if (accountTest && node.isEditable() && !node.isPassword() &&
                    (id.equals("account-add-watch-only-input") || id.equals("account-add-name-input")
                    || id.equals("account-name-input"))) {
                    Bundle value = new Bundle();
                    value.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE,
                        id.equals("account-add-watch-only-input") ? "AKnL4NNf3DGWZJS6cPknBuEGnVsV4A4m5tgebLHaRSZ9" :
                        id.equals("account-add-name-input") ? "OfflineOne" : "OfflineTwo");
                    ok = node.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, value);
                } else if (accountTest && (id.equals("account-add-confirm-button") ||
                    id.equals("test-other-card") || id.equals("test-watch-card") ||
                    id.equals("account-name-save-button") || id.equals("account-add-watch-only-continue-button"))) {
                    ok = node.performAction(AccessibilityNodeInfo.ACTION_CLICK);
                } else if (settings && localLedger && id.equals("settings-screen") && node.isScrollable()) {
                    ok = node.performAction(AccessibilityNodeInfo.ACTION_SCROLL_FORWARD);
                } else if (settings && localLedger && id.equals("rpc-genesis") && node.isEditable() &&
                        genesis != null && genesis.matches("[1-9A-HJ-NP-Za-km-z]{32,44}")) {
                    Bundle value = new Bundle();
                    value.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, genesis);
                    ok = node.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, value);
                } else if (settings && id.equals("rpc-save")) {
                    ok = node.performAction(AccessibilityNodeInfo.ACTION_CLICK);
                } else if ((id.equals("rpc-http") || id.equals("rpc-ws")) && node.isEditable() && node.isPassword()) {
                    Bundle value = new Bundle();
                    value.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE,
                            (id.equals("rpc-http") ? "https://" : "wss://") +
                            (localLedger ? "127.0.0.1:18898" : testWrongNetwork ? "api.devnet.solana.com" : "api.mainnet-beta.solana.com"));
                    ok = node.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, value);
                }
                result.putString("performed", ok ? "yes" : "no");
            }
            Rect r = new Rect();
            node.getBoundsInScreen(r);
            if (!r.isEmpty()) {
                result.putString(id, node.isFocused() + " " + node.isPassword() + " "
                        + r.left + " " + r.top + " " + r.right + " " + r.bottom);
                if (node.isChecked() && id.equals("settings-developer-networks-toggle"))
                    result.putString("developer-on", result.getString(id));
                if (node.isChecked() && id.equals("settings-unverified-tokens-toggle"))
                    result.putString("unverified-on", result.getString(id));
                if ("test-watch-card".equals(id)) {
                    if (accountActive) result.putString("test-watch-active", result.getString(id));
                    if (renamed) result.putString("test-watch-renamed", result.getString(id));
                }
            }
        }
        for (int i = 0; i < node.getChildCount(); ++i) inspect(node.getChild(i), depth + 1);
    }

    @Override public void onStart() {
        // The animated home behind the lock may never reach UiAutomator's idle timeout.
        UiAutomation automation = getUiAutomation();
        AccessibilityServiceInfo info = automation.getServiceInfo();
        info.flags |= AccessibilityServiceInfo.FLAG_REPORT_VIEW_IDS
                | AccessibilityServiceInfo.FLAG_INCLUDE_NOT_IMPORTANT_VIEWS;
        automation.setServiceInfo(info);
        for (int attempt = 0; attempt < 8; ++attempt) {
            AccessibilityNodeInfo root = automation.getRootInActiveWindow();
            if (root != null && WALLET.equals(root.getPackageName())) {
                if (accountTest) {
                    findFixture(root, 0);
                    visited = 0;
                }
                inspect(root, 0);
                if (!watchBadge) result.remove("test-watch-remove");
                break;
            }
            SystemClock.sleep(150);
        }
        finish(Activity.RESULT_OK, result);
    }
}
