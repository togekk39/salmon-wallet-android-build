package io.github.togekk39.mwaclient;

import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.os.Bundle;

/** Public BIP39 all-zero entropy test vector. Only the offline, disposable AVD uses this. */
public final class ImportVector extends Activity {
    @Override protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        getWindow().getDecorView().postDelayed(() -> {
            StringBuilder text = new StringBuilder();
            for (int i = 0; i < 11; i++) text.append("abandon ");
            getSystemService(ClipboardManager.class).setPrimaryClip(
                ClipData.newPlainText("Public test only", text.append("about").toString()));
            finish();
        }, 600);
    }
}
