package tw.local.salmon;

import org.json.JSONArray;
import org.json.JSONObject;
import org.json.JSONTokener;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.io.RandomAccessFile;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.StandardOpenOption;
import java.security.MessageDigest;
import java.util.Arrays;
import java.util.Enumeration;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;

/** Read only the verified Actions format. Both paths must belong to our private job directory. */
public final class BundleCheck {
    public static final String PACKAGE = "io.github.togekk39.salmonwallet.mwatest";
    public static final String CERT = "72f93ce5b571730973014563db7023a821dd42132066a6d5a5e66788b97f7ddb";
    private static final String REPO = "togekk39/salmon-wallet-android-build";
    private static final String SOURCE = "Salmon-HQ/salmon-wallet-frontend";
    private static final String APK = "unsigned.apk", SUMS = "SHA256SUMS.txt";
    private static final String[] MEMBERS = {APK, "LICENSE", "NOTICE", "tools.json", "review.json", "build-info.json"};
    private static final String BAD_ZIP = "更新包結構不符，請使用原始 MWA-verified ZIP。";
    private static final String BAD_META = "建置紀錄或審查資料不完整，無法確認此版本。";
    private static final String BAD_SUM = "更新包內的校驗紀錄不符，請重新下載。";

    public final int code, previous;
    public final String version, sha, recipe, zipHash, apkHash;
    public final JSONObject info, review;

    private static final class Rejected extends IOException {
        Rejected(String message) { super(message); }
    }

    private static void check(boolean ok, String message) throws Rejected {
        if (!ok) throw new Rejected(message);
    }

    /** The two expected hashes must come from a trusted source independent of the ZIP. */
    public static BundleCheck read(File zip, File apk, String expectedZip, String expectedApk) throws IOException {
        check(expectedZip != null && expectedApk != null && expectedZip.matches("[a-f0-9]{64}")
                && expectedApk.matches("[a-f0-9]{64}"), "請核對原始 ZIP 和未簽署 APK 的兩組 SHA-256。");
        boolean created = false, success = false;
        try {
            check(!apk.exists(), "已存在輸出檔，請重新開始。");
            long length = zip.length();
            check(zip.isFile() && length > 22 && length < (2L << 30), BAD_ZIP);
            try (InputStream in = new FileInputStream(zip)) {
                check(expectedZip.equals(copyDigest(in, null, length, null)),
                        "ZIP 的 SHA-256 不符，請核對來源與檔案。");
            }
            checkDirectory(zip);
            BundleCheck result;
            try (ZipFile z = new ZipFile(zip)) {
                Set<String> pending = new HashSet<>(Arrays.asList(MEMBERS));
                pending.add(SUMS);
                Enumeration<? extends ZipEntry> entries = z.entries();
                while (entries.hasMoreElements()) {
                    ZipEntry e = entries.nextElement();
                    String name = e.getName();
                    long limit = APK.equals(name) ? 1L << 30 : "review.json".equals(name) ? 4L << 20 : 256L << 10;
                    check(pending.remove(name) && !e.isDirectory() && e.getSize() > 0 && e.getSize() < limit
                            && (e.getMethod() == ZipEntry.STORED || e.getMethod() == ZipEntry.DEFLATED), BAD_ZIP);
                }
                check(pending.isEmpty(), BAD_ZIP);
                Map<String, String> sums = new HashMap<>();
                String[] lines = text(z, SUMS, null).split("\\r?\\n", -1);
                check(lines.length == MEMBERS.length || (lines.length == MEMBERS.length + 1
                        && lines[MEMBERS.length].isEmpty()), BAD_SUM);
                for (int i = 0; i < MEMBERS.length; i++) {
                    String line = lines[i];
                    check(line.matches("[0-9a-f]{64}  [A-Za-z0-9.\\-]+")
                            && sums.put(line.substring(66), line.substring(0, 64)) == null, BAD_SUM);
                }
                check(sums.keySet().equals(new HashSet<>(Arrays.asList(MEMBERS))), BAD_SUM);
                check(expectedApk.equals(sums.get(APK)), "APK 的 SHA-256 與校驗清單不符。");
                Map<String, JSONObject> meta = new HashMap<>();
                for (String name : MEMBERS) {
                    if (name.equals(APK)) continue;
                    String data = text(z, name, sums.get(name));
                    if (name.endsWith(".json")) meta.put(name, new Metadata(data).object());
                }
                result = new BundleCheck(meta, expectedZip, expectedApk);
                ZipEntry entry = z.getEntry(APK);
                // No archive member name is ever used to construct a filesystem path.
                try (InputStream in = z.getInputStream(entry);
                     OutputStream out = Files.newOutputStream(apk.toPath(), StandardOpenOption.CREATE_NEW,
                             StandardOpenOption.WRITE)) {
                    created = true;
                    check(apk.setReadable(false, false) && apk.setWritable(false, false)
                            && apk.setReadable(true, true) && apk.setWritable(true, true), "無法限制暫存檔權限。");
                    check(expectedApk.equals(copyDigest(in, out, entry.getSize(), entry)),
                            "實際 APK 的 SHA-256 不符，已拒絕簽署。");
                }
            }
            success = true;
            return result;
        } catch (Rejected e) {
            throw e;
        } catch (Exception e) {
            // Do not forward file names, archive text, or parser exceptions to the UI.
            throw new IOException("驗證更新包失敗，請確認原始 ZIP、讀取權限和可用空間。");
        } finally {
            if (created && !success && !apk.delete() && apk.exists()) {
                throw new IOException("無法移除暫存檔，請清除簽署器快取後重試。");
            }
        }
    }

    private static String copyDigest(InputStream in, OutputStream out, long size, ZipEntry entry) throws Exception {
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        CRC32 crc = new CRC32();
        byte[] buffer = new byte[65536];
        int n;
        while ((n = in.read(buffer)) != -1) {
            check(n > 0 && (size -= n) >= 0, BAD_ZIP);
            digest.update(buffer, 0, n);
            if (entry != null) crc.update(buffer, 0, n);
            if (out != null) out.write(buffer, 0, n);
        }
        check(size == 0 && (entry == null || entry.getCrc() == crc.getValue()), BAD_ZIP);
        StringBuilder hex = new StringBuilder(64);
        for (byte b : digest.digest()) {
            hex.append(Character.forDigit((b & 255) >>> 4, 16)).append(Character.forDigit(b & 15, 16));
        }
        return hex.toString();
    }

    private static String text(ZipFile z, String name, String hash) throws Exception {
        ZipEntry e = z.getEntry(name);
        ByteArrayOutputStream data = new ByteArrayOutputStream((int) e.getSize());
        try (InputStream in = z.getInputStream(e)) {
            String actual = copyDigest(in, data, e.getSize(), e);
            check(hash == null || hash.equals(actual), BAD_SUM);
        }
        return StandardCharsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(data.toByteArray())).toString();
    }

    // java.util.zip hides UNIX type and encryption flags. This channel has seven small
    // directory entries, no ZIP comment and no need for multidisk or ZIP64 directories.
    private static void checkDirectory(File file) throws IOException {
        try (RandomAccessFile in = new RandomAccessFile(file, "r")) {
            ByteBuffer header = ByteBuffer.allocate(46).order(ByteOrder.LITTLE_ENDIAN);
            long end = in.length() - 22;
            in.seek(end);
            in.readFully(header.array(), 0, 22);
            int count = MEMBERS.length + 1;
            int start = header.getInt(16);
            check(header.getInt(0) == 0x06054b50 && header.getInt(4) == 0
                    && header.getShort(8) == count && header.getShort(10) == count
                    && start > 0 && end - start == header.getInt(12) && end - start <= 65535
                    && header.getShort(20) == 0, BAD_ZIP);
            in.seek(start);
            for (int i = 0; i < count; i++) {
                in.readFully(header.array());
                int flags = header.getShort(8), attrs = header.getInt(38), type = (attrs >>> 16) & 0170000;
                check(header.getInt(0) == 0x02014b50 && (flags & ~0x080e) == 0
                        && (attrs & 0x10) == 0 && (type == 0 || type == 0100000), BAD_ZIP);
                in.seek(in.getFilePointer() + (header.getShort(28) & 65535)
                        + (header.getShort(30) & 65535) + (header.getShort(32) & 65535));
            }
            check(in.getFilePointer() == end, BAD_ZIP);
        }
    }

    private BundleCheck(Map<String, JSONObject> meta, String expectedZip, String expectedApk) throws Exception {
        apkHash = expectedApk;
        zipHash = expectedZip;
        info = meta.get("build-info.json");
        review = meta.get("review.json");
        for (String key : new String[]{"repository","upstream","sha","recipe","runId","versionName","versionCode","previousCode"}) {
            check(info.get(key).equals(review.get(key)), BAD_META);
        }
        check(REPO.equals(info.get("repository")) && SOURCE.equals(info.get("upstream"))
                && PACKAGE.equals(info.get("packageId")) && "mwa-test".equals(info.get("channel"))
                && CERT.equals(info.get("certificateSha256")) && apkHash.equals(info.get("sha256")),
                "套件、來源或更新憑證不屬於此 Salmon MWA 測試版。");
        check(Long.valueOf(1).equals(info.get("schema")) && Boolean.FALSE.equals(info.get("signed"))
                && Boolean.TRUE.equals(info.get("mwaVerified")) && Boolean.TRUE.equals(info.get("upgradeVerified")),
                "僅接受通過 MWA 連線及覆蓋更新測試的未簽署版本。");
        long run = (Long) info.get("runId"), current = (Long) info.get("versionCode"), prior = (Long) info.get("previousCode");
        check(run > 0 && prior >= 4 && current > 4 && prior == current - 1 && current <= 2100000000L
                && ("https://github.com/" + REPO + "/actions/runs/" + run).equals(info.get("runUrl")), BAD_META);
        code = (int) current;
        previous = (int) prior;
        sha = (String) info.get("sha");
        recipe = (String) info.get("recipe");
        version = (String) info.get("versionName");
        String old = (String) review.get("previousSha");
        check(sha.matches("[a-f0-9]{40}") && recipe.matches("[a-f0-9]{40}") && old.matches("[a-f0-9]{40}")
                && version.matches("[0-9]+[.][0-9]+[.][0-9]+") && version.length() <= 64, BAD_META);
        String source = (String) review.get("sourceOfPrevious");
        check(("archived".equals(source) || "rebuilt".equals(source)) && source.equals(info.get("sourceOfPrevious"))
                && Boolean.TRUE.equals(review.get("reviewBeforeSigning"))
                && "refs/heads/staging".equals(review.get("ref"))
                && ("https://github.com/" + SOURCE + "/compare/" + old + "..." + sha).equals(review.get("compareUrl")), BAD_META);
        JSONObject tools = meta.get("tools.json"), declared = info.getJSONObject("tools");
        check(tools.length() > 0 && tools.length() == declared.length(), BAD_META);
        for (java.util.Iterator<String> keys = tools.keys(); keys.hasNext();) {
            String key = keys.next();
            check(tools.get(key) instanceof String && tools.get(key).equals(declared.get(key)), BAD_META);
        }
        strings(info, "warnings");
        check(strings(info, "abi").length() > 0 && strings(info, "permissions").length() > 0, BAD_META);
        JSONArray files = strings(review, "files"), sensitive = strings(review, "sensitiveFiles");
        int index = 0;
        for (int i = 0; i < files.length(); i++) {
            String name = files.getString(i);
            if (!(name.startsWith("docs/") && name.endsWith(".md"))) {
                check(name.equals(sensitive.get(index++)), BAD_META);
            }
        }
        check(index == sensitive.length(), BAD_META);
    }

    private static JSONArray strings(JSONObject source, String key) throws Exception {
        JSONArray array = source.getJSONArray(key);
        for (int i = 0; i < array.length(); i++) {
            Object value = array.get(i);
            check(value instanceof String && !((String) value).isEmpty(), BAD_META);
        }
        return array;
    }

    // Android's JSONObject(String) normally overwrites repeated keys. Parse the
    // limited metadata schema explicitly, bounding depth and integer conversion.
    private static final class Metadata {
        final JSONTokener in;
        int tokens;
        Metadata(String data) { in = new JSONTokener(data); }
        JSONObject object() throws Exception {
            Object root = value(0);
            check(root instanceof JSONObject && in.nextClean() == 0 && !in.more(), BAD_META);
            return (JSONObject) root;
        }
        Object value(int depth) throws Exception {
            check(depth <= 12 && ++tokens <= 50000, BAD_META);
            char first = in.nextClean();
            if (first == '"') return in.nextString('"');
            if (first == '{') {
                JSONObject obj = new JSONObject();
                char key = in.nextClean();
                if (key == '}') return obj;
                do {
                    check(key == '"' && obj.length() < 256, BAD_META);
                    String name = in.nextString('"');
                    check(!obj.has(name) && in.nextClean() == ':', BAD_META);
                    obj.put(name, value(depth + 1));
                    char separator = in.nextClean();
                    if (separator == '}') return obj;
                    check(separator == ',', BAD_META);
                    key = in.nextClean();
                } while (true);
            }
            if (first == '[') {
                JSONArray array = new JSONArray();
                if (in.nextClean() == ']') return array;
                in.back();
                do {
                    array.put(value(depth + 1));
                    char separator = in.nextClean();
                    if (separator == ']') return array;
                    check(separator == ',', BAD_META);
                } while (true);
            }
            check(first == 't' || first == 'f' || (first >= '0' && first <= '9'), BAD_META);
            in.back();
            String literal = in.nextTo(",}] \t\r\n");
            if ("true".equals(literal)) return Boolean.TRUE;
            if ("false".equals(literal)) return Boolean.FALSE;
            check(literal.matches("0|[1-9][0-9]{0,18}"), BAD_META);
            return Long.valueOf(literal);
        }
    }
}
