package io.github.togekk39.mwaprobe;

import android.app.Activity;
import android.content.Intent;
import android.content.pm.ActivityInfo;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.net.Uri;
import android.util.Log;

/** A separate Android UID exercises package visibility and dispatch. No MWA session. */
public final class Probe extends Activity {
    private static final String WALLET = "io.github.togekk39.salmonwallet.mwatest";
    private boolean launched;

    @Override protected void onResume() {
        super.onResume();
        if (launched) return;
        launched = true;
        getWindow().getDecorView().post(this::discover);
    }

    @SuppressWarnings("deprecation") // int flags overload is available back to API 24.
    private void discover() {
        String run = getIntent().getStringExtra("run");
        if (run == null || !run.matches("[0-9a-f]{16}")) {
            finish();
            return;
        }
        // No association key or port. The bridge must not establish a session.
        Intent view = new Intent(Intent.ACTION_VIEW, Uri.parse("solana-wallet:/v1/associate/local"))
                .addCategory(Intent.CATEGORY_BROWSABLE)
                .addFlags(Intent.FLAG_INCLUDE_STOPPED_PACKAGES);
        PackageManager pm = getPackageManager();
        int matches = 0;
        for (ResolveInfo result : pm.queryIntentActivities(view, PackageManager.MATCH_DEFAULT_ONLY)) {
            ActivityInfo handler = result.activityInfo;
            if (!WALLET.equals(handler.packageName)) continue;
            if (handler.exported && handler.enabled && handler.applicationInfo.enabled
                    && (WALLET + ".MwaActivity").equals(handler.name)) matches++;
            else throw new IllegalStateException("Unexpected handler in test APK");
        }
        if (matches != 1 || pm.checkSignatures(getPackageName(), WALLET)
                != PackageManager.SIGNATURE_NO_MATCH) {
            throw new IllegalStateException("Expected a single independently signed test wallet handler");
        }
        // Restrict dispatch to the test build, still relying on its public intent filter.
        Log.i("MWAProbe", "discovered " + run);
        startActivity(view.setPackage(WALLET));
        finish();
    }
}
