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
            "lock-screen", "lock-overlay", "lock-password-input", "lock-unlock-button",
            "lock-error", "lock-throttle-notice", "lock-biometric-button", "lock-notice",
            "select-create-button", "wallet-init-error", "update-required", "home-screen",
            "seed-warning-body", "seed-warning-continue-button", "seed-length-12", "seed-length-24",
            "wallets-screen", "wallets-add-wallet", "settings-screen", "rpc-test-0", "rpc-save",
            "rpc-http", "rpc-ws", "only-on", "only-off", "failover-on", "failover-off", "no-nodes",
            "node-healthy", "node-failed", "node-invalid", "node-saved", "node-edit", "node-delete", "node-promote", "rpc-test-1",
            "balance-as-of", "home-receive-button", "receive-qr-code", "receive-copy-button",
            "wallet-header-account-switcher", "wallet-header-copy-address", "balance-load-error",
            "token-list-error", "home-loading", "rpc-endpoints", "wallet-header-settings-button",
            "select-recover-button", "recover-paste-button", "recover-next-button", "recover-invalid-phrase",
            "onboarding-networks-option-solana-only", "password-input", "password-confirm-input",
            "password-submit-button", "success-go-to-wallet-button", "biometric-skip-button",
            "create-backed-up-button", "create-seed-12-words", "create-seed-24-words");
    private final Bundle result = new Bundle();
    private int visited;
    private boolean settings;
    private String rpcAction;
    private boolean testWrongNetwork;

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
        settings = arguments != null && "rpc".equals(arguments.getString("screen"));
        rpcAction = settings ? arguments.getString("rpcAction") : null;
        testWrongNetwork = settings && "devnet".equals(arguments.getString("endpoint"));
        start();
    }

    private void inspect(AccessibilityNodeInfo node, int depth) {
        if (node == null || depth > 80 || ++visited > 3000) return;
        if (!WALLET.equals(node.getPackageName())) return;
        String id = node.getViewIdResourceName();
        if (id != null && id.startsWith(WALLET + ":id/")) id = id.substring(WALLET.length() + 4);
        if (id == null || !KNOWN.contains(id)) id = rpcControl(node);
        if (id != null && KNOWN.contains(id) && node.isVisibleToUser() && node.isEnabled()) {
            // Only the public Solana test targets and Save are actionable on this disposable AVD.
            if (id.equals(rpcAction) && !result.containsKey("performed")) {
                boolean ok = false;
                if (id.equals("rpc-save")) {
                    ok = node.performAction(AccessibilityNodeInfo.ACTION_CLICK);
                } else if ((id.equals("rpc-http") || id.equals("rpc-ws")) && node.isEditable() && node.isPassword()) {
                    Bundle value = new Bundle();
                    value.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE,
                            (id.equals("rpc-http") ? "https://" : "wss://") +
                            (testWrongNetwork ? "api.devnet.solana.com" : "api.mainnet-beta.solana.com"));
                    ok = node.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, value);
                }
                result.putString("performed", ok ? "yes" : "no");
            }
            Rect r = new Rect();
            node.getBoundsInScreen(r);
            if (!r.isEmpty()) {
                result.putString(id, node.isFocused() + " " + node.isPassword() + " "
                        + r.left + " " + r.top + " " + r.right + " " + r.bottom);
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
                inspect(root, 0);
                break;
            }
            SystemClock.sleep(150);
        }
        finish(Activity.RESULT_OK, result);
    }
}
