package io.github.togekk39.mwaclient;

import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ActivityInfo;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.net.Uri;
import android.os.Bundle;
import android.util.Base64;
import android.util.Log;
import android.view.Gravity;
import android.widget.TextView;

import com.solana.mobilewalletadapter.clientlib.protocol.MobileWalletAdapterClient;
import com.solana.mobilewalletadapter.clientlib.protocol.MobileWalletAdapterClient.AuthorizationResult;
import com.solana.mobilewalletadapter.clientlib.scenario.LocalAssociationIntentCreator;
import com.solana.mobilewalletadapter.clientlib.scenario.LocalAssociationScenario;

import java.security.MessageDigest;
import java.util.Arrays;
import java.util.concurrent.TimeUnit;

/** Disposable, offline Android emulator only. No signing, sign-in or transaction requests. */
public final class MainActivity extends Activity {
    private static final String WALLET = "io.github.togekk39.salmonwallet.mwatest";
    private static final String CHAIN = "solana:devnet";
    private static final Uri IDENTITY = Uri.parse("https://mwa-test.invalid");
    private TextView status;
    private LocalAssociationScenario scenario;
    private boolean launched;

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        status = new TextView(this);
        status.setGravity(Gravity.CENTER);
        status.setText("Salmon MWA test\nDevnet · unverified test identity\n");
        setContentView(status);
        if (state != null) {
            launched = true;
            mark("MWA_FAILED_RESTART");
            return;
        }
    }

    @Override protected void onResume() {
        super.onResume();
        if (!launched && !isFinishing()) {
            launched = true;
            getWindow().getDecorView().post(this::launch);
        }
    }

    private void mark(String event) {
        // Emit only fixed states. Response objects and exception text can contain credentials.
        Log.i("MWAClient", event);
        runOnUiThread(() -> status.append("\n" + event));
    }

    @SuppressWarnings("deprecation")
    private void launch() {
        if (isFinishing() || isDestroyed()) return;
        try {
            boolean capabilitiesOnly = getIntent().getBooleanExtra("capabilities_only", false);
            boolean verifyPrevious = getIntent().getBooleanExtra("verify_previous", false);
            scenario = new LocalAssociationScenario(240_000);
            Intent request = LocalAssociationIntentCreator.createAssociationIntent(
                    null, scenario.getPort(), scenario.getSession())
                    .addFlags(Intent.FLAG_INCLUDE_STOPPED_PACKAGES)
                    .setPackage(WALLET);
            PackageManager pm = getPackageManager();
            ResolveInfo match = pm.resolveActivity(request, PackageManager.MATCH_DEFAULT_ONLY);
            ActivityInfo activity = match == null ? null : match.activityInfo;
            if (activity == null || !activity.exported || !activity.enabled
                    || !WALLET.equals(activity.packageName)
                    || !(WALLET + ".MwaActivity").equals(activity.name)
                    || pm.checkSignatures(getPackageName(), WALLET) != PackageManager.SIGNATURE_NO_MATCH) {
                scenario.close();
                mark("MWA_FAILED_DISCOVERY");
                return;
            }
            // Android activity results do not establish an MWA connection. Require the
            // library's live session, then round-trip both RPCs on that same session.
            startActivityForResult(request, 1);
            new Thread(() -> connect(capabilitiesOnly, verifyPrevious), "mwa-client").start();
        } catch (RuntimeException ignored) {
            if (scenario != null) scenario.close();
            mark("MWA_FAILED_LAUNCH");
        }
    }

    private void connect(boolean capabilitiesOnly, boolean verifyPrevious) {
        String failure = "MWA_FAILED_ASSOCIATION";
        try {
            MobileWalletAdapterClient client = scenario.start().get(45, TimeUnit.SECONDS);
            mark("MWA_ASSOCIATED");
            failure = "MWA_FAILED_CAPABILITIES";
            MobileWalletAdapterClient.GetCapabilitiesResult capabilities =
                    client.getCapabilities().get(20, TimeUnit.SECONDS);
            if (capabilities.supportedTransactionVersions.length == 0) {
                mark(failure);
                return;
            }
            mark("MWA_CAPABILITIES_OK");
            if (capabilitiesOnly) return;

            failure = "MWA_FAILED_AUTHORIZATION";
            AuthorizationResult result = client.authorize(IDENTITY, null, "Salmon MWA test",
                    CHAIN, null, null, null, null).get(240, TimeUnit.SECONDS);
            if (result.accounts.length != 1 || result.authToken.isEmpty() || result.signInResult != null) {
                mark("MWA_FAILED_RESPONSE");
                return;
            }
            AuthorizationResult.AuthorizedAccount account = result.accounts[0];
            // Walletlib 2.0.2 omits optional chains in its response. Salmon checks
            // the requested chain before approval. Reject any conflicting reply.
            if (account.publicKey.length != 32 || Arrays.equals(account.publicKey, new byte[32])
                    || (account.chains != null && !Arrays.asList(account.chains).contains(CHAIN))) {
                mark("MWA_FAILED_ACCOUNT");
                return;
            }

            failure = "MWA_FAILED_CONTINUITY";
            SharedPreferences prefs = getSharedPreferences("ephemeral-test", MODE_PRIVATE);
            String digest = Base64.encodeToString(
                    MessageDigest.getInstance("SHA-256").digest(account.publicKey), Base64.NO_WRAP);
            if (verifyPrevious) {
                if (!digest.equals(prefs.getString("first", null))) {
                    mark(failure);
                    return;
                }
                mark("MWA_SAME_ACCOUNT");
            } else if (!prefs.edit().putString("first", digest).commit()) {
                mark(failure);
                return;
            }
            // Explicit CI-only Devnet funding handoff. Only a 32-byte public
            // address, never the authorization payload or its auth token.
            if (getIntent().getBooleanExtra("devnet_payment_fixture", false)
                    && "solana:devnet".equals(CHAIN) && !verifyPrevious) {
                try (java.io.OutputStream out = openFileOutput("devnet-public", MODE_PRIVATE)) {
                    out.write(account.publicKey);
                }
            }
            mark("MWA_AUTHORIZED");
        } catch (Exception ex) {
            // Treat library messages as private. Emit only predefined failure categories.
            Throwable cause = ex instanceof java.util.concurrent.ExecutionException ? ex.getCause() : ex;
            if (cause instanceof LocalAssociationScenario.ConnectionFailedException) {
                String message = cause.getMessage();
                if ("Unable to connect to websocket server".equals(message)) failure = "MWA_FAILED_WEBSOCKET";
                else if ("Closing before session establishment due to session error".equals(message))
                    failure = "MWA_FAILED_SESSION";
                else if ("Disconnected before session established".equals(message)) failure = "MWA_FAILED_DISCONNECT";
                else if ("Session terminated before session establishment".equals(message))
                    failure = "MWA_FAILED_TERMINATED";
                else failure = "MWA_FAILED_CLOSED";
            } else if (cause instanceof java.util.concurrent.TimeoutException) {
                failure = "MWA_FAILED_TIMEOUT";
            } else if (cause instanceof IllegalStateException) {
                failure = "MWA_FAILED_STATE";
            } else if (cause instanceof SecurityException) {
                failure = "MWA_FAILED_SECURITY";
            } else if (cause instanceof IllegalArgumentException) {
                failure = "MWA_FAILED_ARGUMENT";
            } else if (cause instanceof java.util.concurrent.CancellationException) {
                failure = "MWA_FAILED_CANCELED";
            }
            mark(failure);
        } finally {
            scenario.close();
        }
    }

    @Override protected void onDestroy() {
        Log.i("MWALifecycle", isChangingConfigurations() ? "CLIENT_RECREATED" :
                isFinishing() ? "CLIENT_FINISHED" : "CLIENT_DESTROYED");
        if (scenario != null) scenario.close();
        super.onDestroy();
    }
}
