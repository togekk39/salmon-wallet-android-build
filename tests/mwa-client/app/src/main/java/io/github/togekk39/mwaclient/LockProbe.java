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

/** Test-client instrumentation for a fresh, isolated emulator. No screen contents or text are read. */
public final class LockProbe extends Instrumentation {
    private static final String WALLET = "io.github.togekk39.salmonwallet.mwatest";
    private static final Set<String> KNOWN = Set.of(
            "lock-screen", "lock-overlay", "lock-password-input", "lock-unlock-button",
            "lock-error", "lock-throttle-notice", "lock-biometric-button", "lock-notice",
            "select-create-button", "wallet-init-error", "update-required", "home-screen",
            "seed-warning-body", "seed-warning-continue-button", "seed-length-12", "seed-length-24",
            "wallets-screen", "wallets-add-wallet", "settings-screen", "rpc-test-0", "rpc-save",
            "balance-as-of", "home-receive-button", "receive-qr-code", "receive-copy-button",
            "wallet-header-account-switcher", "wallet-header-copy-address", "balance-load-error",
            "token-list-error", "home-loading", "rpc-endpoints", "wallet-header-settings-button",
            "select-recover-button", "recover-paste-button", "recover-next-button", "recover-invalid-phrase",
            "onboarding-networks-option-solana-only", "password-input", "password-confirm-input",
            "password-submit-button", "success-go-to-wallet-button", "biometric-skip-button",
            "create-backed-up-button", "create-seed-12-words", "create-seed-24-words");
    private final Bundle result = new Bundle();
    private int visited;

    @Override public void onCreate(Bundle arguments) {
        super.onCreate(arguments);
        start();
    }

    private void inspect(AccessibilityNodeInfo node, int depth) {
        if (node == null || depth > 80 || ++visited > 3000) return;
        if (!WALLET.equals(node.getPackageName())) return;
        String id = node.getViewIdResourceName();
        if (id != null && id.startsWith(WALLET + ":id/")) id = id.substring(WALLET.length() + 4);
        if (id != null && KNOWN.contains(id) && node.isVisibleToUser() && node.isEnabled()) {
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
