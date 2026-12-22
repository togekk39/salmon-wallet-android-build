package tw.local.salmon;

import org.json.*;
import java.io.*;
import java.util.*;
import static tw.local.salmon.Signer.need;

final class Records {
    static final String CERT=BundleCheck.CERT, PKG=BundleCheck.PACKAGE;
    static final class Source {
        final int code;
        final String version, sha, recipe, apk, zip;
        final long run;
        Source() {
            code=5; version="1.5.0"; run=50762951021L;
            sha="22c5a0b9311d31cc8f2f57f6ccd553f5d03f87a1";
            recipe="c83f1827c1211b2e52129b155f5c3c869e1e0a1c";
            apk="8b579168d77cc7e704d9d7c3ad352ee28f72295180939580fa147ffe6ab40960";
            zip="69143b837612a69c51742ce318cf58a0239af0f00531f6222325897b41fa8696";
        }
        Source(JSONObject j) throws Exception {
            String msg="請另從 GitHub 的 mwa-history 分支取得原始 state.json。";
            need(CERT.equals(j.get("certificateSha256")) && PKG.equals(j.get("packageId"))
                    && "mwa-test".equals(j.get("channel")) && Integer.valueOf(1).equals(j.get("schema")),msg);
            code=number(j); version=j.getString("versionName"); sha=j.getString("sha");
            recipe=j.getString("recipe"); apk=j.getString("sha256"); zip=j.getString("zipSha256");
            run=j.getLong("runId");
            need(code>=5 && run>0 && j.getLong("artifact")>0 && sha.matches("[0-9a-f]{40}")
                    && version.matches("[0-9]{1,8}\\.[0-9]{1,8}\\.[0-9]{1,8}") && recipe.matches("[0-9a-f]{40}")
                    && zip.matches("[0-9a-f]{64}") && apk.matches("[0-9a-f]{64}"),msg);
            if(code==5)need(zip.equals(new Source().zip) && apk.equals(new Source().apk),msg);
        }
        void check(BundleCheck b) throws Exception {
            need(b.code==code && b.version.equals(version) && b.recipe.equals(recipe)
                    && b.sha.equals(sha) && run==b.info.getLong("runId")
                    && b.apkHash.equals(apk) && b.zipHash.equals(zip),"更新包與選取的版本紀錄不一致。");
        }
    }
    static int number(JSONObject j) throws Exception {
        Object value=j.get("versionCode");
        need(value instanceof Integer && (Integer)value>0 && (Integer)value<=2100000000,"版號格式不符。");
        return (Integer)value;
    }
    // Preserve the original records with their provenance for the desktop signer.
    static int validate(JSONObject history) throws Exception {
        String msg="請從原金鑰備份選取最新的 signed-versions.json。";
        need(PKG.equals(history.get("applicationId")) && CERT.equals(history.get("certificateSha256")),msg);
        JSONArray rows=history.getJSONArray("versions");
        need(rows.length()>=4,msg);
        int last=0;
        for(int i=0;i<rows.length();i++){
            JSONObject r=rows.getJSONObject(i); int code=number(r);
            need(PKG.equals(r.get("packageId")) && CERT.equals(r.get("certificateSha256"))
                    && code>last && (i>=4 || code==i+1),msg);
            last=code;
        }
        return last;
    }
    static void newer(int version, int local, long device) throws Exception {
        need(version>local && version>device, "版號已簽署、已安裝或較舊。請使用較新版本，或匯出上次完成的 APK。");
    }
    static JSONObject append(JSONObject history, BundleCheck b, String signedHash) throws Exception {
        int last=validate(history); newer(b.code,last,0);
        JSONObject result=new JSONObject(history.toString());
        JSONObject row=new JSONObject();
        for(String key:new String[]{"packageId","versionName","permissions","abi","warnings","certificateSha256"})
            row.put(key,b.info.get(key));
        // BundleCheck parses JSON integers as Long. History requires a 32-bit Android versionCode.
        row.put("versionCode",b.code);
        row.put("sha256",signedHash).put("unsigned_sha256",b.apkHash).put("upstream_sha",b.sha)
            .put("recipe_sha",b.recipe).put("run_id",b.info.getLong("runId")).put("tested_from",b.previous);
        result.getJSONArray("versions").put(row);
        validate(result);
        return result;
    }
    static String lastHash(JSONObject history)throws Exception {
        JSONArray rows=history.getJSONArray("versions");
        return rows.getJSONObject(rows.length()-1).optString("sha256","");
    }
}
