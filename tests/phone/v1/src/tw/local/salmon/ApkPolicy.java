package tw.local.salmon;

import com.android.apksig.apk.ApkUtils;
import com.android.apksig.internal.apk.AndroidBinXmlParser;
import com.android.apksig.internal.zip.CentralDirectoryRecord;
import com.android.apksig.internal.zip.LocalFileRecord;
import com.android.apksig.util.DataSource;
import com.android.apksig.util.DataSources;
import org.json.JSONArray;
import org.json.JSONObject;

import java.io.DataInputStream;
import java.io.File;
import java.io.IOException;
import java.io.RandomAccessFile;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;

/** Structural checks for a private, already hash-verified copy. No dynamic loading. */
final class ApkPolicy {
    private static final String PKG = BundleCheck.PACKAGE;
    private static final String RECEIVER = PKG + ".DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION";
    private static final String XML = "AndroidManifest.xml";
    private static final String JS = "assets/index.android.bundle";
    private static final String A = "http://schemas.android.com/apk/res/android";
    private static final String ZIP = "APK 封裝不完整或結構異常";
    private static final String UNSIGNED = "只接受未簽署且未改動的原始 APK";
    private static final String PAYLOAD = "APK 內含未核准的程式、金鑰檔或封裝格式";
    private static final String MANIFEST = "Android 宣告檔或版本資訊與更新紀錄不符";
    private static final String EXPORT = "對外開放的 Android 元件或連結已變更";
    private static final String AUTH = "APK 權限與已核准的範圍不符";
    private static final String MWA = "找不到完整的 MWA 連線入口";
    private static final String OTA = "未確認停用 Expo 遠端更新";
    private static final Pattern DEX = Pattern.compile("classes(?:[2-9]|[1-9][0-9]+)?[.]dex");
    private static final Pattern LIB = Pattern.compile("lib/([^/]+)/lib[A-Za-z0-9_.+-]+[.]so");
    private static final Pattern SIG = Pattern.compile("META-INF/[^/]+[.](SF|RSA|DSA|EC)", Pattern.CASE_INSENSITIVE);
    private static final Pattern OTHER = Pattern.compile(
            "[.](apk|apks|xapk|aab|aar|jar|class|dex|odex|vdex|oat|so|exe|dll|bat|cmd|ps1|sh|"
            + "keystore|jks|p12|pfx|pkcs12|pk8|pem|key|kdbx)$", Pattern.CASE_INSENSITIVE);

    private static final class Rejection extends IOException {
        Rejection(String message) { super(message); }
    }

    private static void must(boolean ok, String message) throws Rejection {
        if (!ok) throw new Rejection(message);
    }

    static void check(File apk, BundleCheck b) throws Exception {
        try {
            must(apk.isFile() && apk.length() > 0 && apk.length() < (1L << 30), ZIP);
            // Bound central-directory allocation before opening the platform ZIP reader.
            try (RandomAccessFile f = new RandomAccessFile(apk, "r")) {
                DataSource source = DataSources.asDataSource(f);
                ApkUtils.ZipSections z = ApkUtils.findZipSections(source);
                long size = z.getZipCentralDirectorySizeBytes();
                int count = z.getZipCentralDirectoryRecordCount();
                must(size > 0 && size <= 2 * 1024 * 1024 && count > 0 && count <= 10000
                        && z.getZipCentralDirectoryOffset() + size == z.getZipEndOfCentralDirectoryOffset(), ZIP);
                try (ZipFile file = new ZipFile(apk)) {
                    inspect(file, source, z, b);
                }
            }
        } catch (Rejection e) {
            throw e;
        } catch (Exception e) {
            // No parser exception text, paths or arbitrary bundle strings reach the UI.
            throw new IOException("無法確認 APK 結構，請重新下載通過驗證的原始更新包");
        }
    }

    private static Set<String> strings(JSONArray values) throws Exception {
        Set<String> result = new HashSet<>();
        for (int i = 0; i < values.length(); i++)
            must(values.get(i) instanceof String && result.add(values.getString(i)), MANIFEST);
        return result;
    }

    private static byte[] read(ZipFile z, ZipEntry entry, int limit, boolean whole) throws IOException {
        long size = entry.getSize();
        must(size >= 0 && (!whole || size <= limit), ZIP);
        byte[] data = new byte[(int)Math.min(limit, size)];
        try (DataInputStream in = new DataInputStream(z.getInputStream(entry))) {
            in.readFully(data);
            if (whole) must(in.read() == -1, ZIP);
        }
        return data;
    }

    private static void inspect(ZipFile file, DataSource src, ApkUtils.ZipSections sections, BundleCheck b)
            throws Exception {
        long cd = sections.getZipCentralDirectoryOffset();
        ByteBuffer records = src.getByteBuffer(cd, (int)sections.getZipCentralDirectorySizeBytes())
                .order(ByteOrder.LITTLE_ENDIAN);
        must(file.size() == sections.getZipCentralDirectoryRecordCount(), ZIP);
        Set<String> names = new HashSet<>(), abis = new HashSet<>();
        long next = 0, total = 0;
        int dexes = 0;
        for (int i = 0; i < file.size(); i++) {
            CentralDirectoryRecord r = CentralDirectoryRecord.getRecord(records);
            String name = r.getName();
            must(!name.isEmpty() && name.length() <= 512 && names.add(name)
                    && !name.startsWith("/") && !name.contains("\\") && !name.contains("\0")
                    && !("/" + name + "/").contains("/../") && !("/" + name + "/").contains("/./")
                    && !name.contains("//") && (r.getGpFlags() & 1) == 0, ZIP);
            must(!SIG.matcher(name).matches() && !name.equals("stamp-cert-sha256"), UNSIGNED);
            ZipEntry entry = file.getEntry(name);
            must(entry != null && entry.getMethod() == r.getCompressionMethod()
                    && (entry.getMethod() == ZipEntry.STORED || entry.getMethod() == ZipEntry.DEFLATED)
                    && entry.getSize() == r.getUncompressedSize() && entry.getCompressedSize() == r.getCompressedSize()
                    && entry.getCrc() == r.getCrc32() && r.getLocalFileHeaderOffset() == next, ZIP);
            total += entry.getSize();
            must(total < (1L << 31), ZIP);
            LocalFileRecord local = LocalFileRecord.getRecord(src, r, cd);
            if (!local.isDataCompressed()) {
                long payload = next + local.getDataStartOffsetInRecord();
                must(payload % (name.endsWith(".so") ? 16384 : 4) == 0, "APK 未依照 Android 規格對齊");
            }
            next += local.getSize();
            must(next <= cd, ZIP);
            if (DEX.matcher(name).matches()) dexes++;
            checkHeader(file, entry, abis);
        }
        // No preamble, no unexplained gaps or trailing signing block before the central directory.
        must(next == cd && !records.hasRemaining(), UNSIGNED);
        must(names.containsAll(Arrays.asList(XML, "resources.arsc", "assets/app.config", JS, "classes.dex"))
                && file.getEntry(JS).getSize() > 0 && file.getEntry("resources.arsc").getSize() > 0, ZIP);
        for (int i = 2; i <= dexes; i++) must(names.contains("classes" + i + ".dex"), ZIP);
        must(abis.contains("arm64-v8a") && abis.equals(strings(b.info.getJSONArray("abi"))),
                "APK 處理器架構與建置報告不符");
        JSONObject config = new JSONObject(new String(
                read(file, file.getEntry("assets/app.config"), 131072, true), StandardCharsets.UTF_8));
        JSONObject android = config.getJSONObject("android");
        must(PKG.equals(android.get("package")) && b.version.equals(config.get("version"))
                && android.getLong("versionCode") == b.code
                && "Salmon Wallet (Unofficial MWA Test)".equals(config.get("name")), MANIFEST);
        JSONObject updates = config.getJSONObject("updates");
        must(Boolean.FALSE.equals(updates.get("enabled")) && !updates.has("url"), OTA);
        byte[] raw = read(file, file.getEntry(XML), 262144, true);
        must(PKG.equals(ApkUtils.getPackageNameFromBinaryAndroidManifest(ByteBuffer.wrap(raw)))
                && ApkUtils.getLongVersionCodeFromBinaryAndroidManifest(ByteBuffer.wrap(raw)) == b.code
                && !ApkUtils.getDebuggableFromBinaryAndroidManifest(ByteBuffer.wrap(raw)), MANIFEST);
        checkManifest(parse(raw), b);
    }

    private static void checkHeader(ZipFile file, ZipEntry entry, Set<String> abis) throws Exception {
        String name = entry.getName();
        if (name.equals("assets/expo-root.pem")) {
            String pem = new String(read(file, entry, 16384, true), StandardCharsets.US_ASCII).trim();
            must(pem.startsWith("-----BEGIN CERTIFICATE-----") && pem.endsWith("-----END CERTIFICATE-----")
                    && !pem.contains("PRIVATE KEY"), PAYLOAD);
            return;
        }
        byte[] h = read(file, entry, 96, false);
        String header = new String(h, StandardCharsets.ISO_8859_1);
        if (DEX.matcher(name).matches()) {
            must(header.startsWith("dex\n"), PAYLOAD);
            return;
        }
        Matcher m = LIB.matcher(name);
        if (m.matches()) {
            String arch = m.group(1);
            int machine = "arm64-v8a".equals(arch) ? 183 : "armeabi-v7a".equals(arch) ? 40
                    : "x86_64".equals(arch) ? 62 : "x86".equals(arch) ? 3 : -1;
            must(machine > 0 && h.length >= 20 && header.startsWith("\177ELF") && h[5] == 1
                    && h[4] == (arch.contains("64") ? 2 : 1) && h[16] == 3 && h[17] == 0
                    && (h[18] & 255) == machine && h[19] == 0, PAYLOAD);
            abis.add(arch);
            return;
        }
        must(!name.startsWith("lib/") && !OTHER.matcher(name).find()
                && !header.startsWith("PK\003\004") && !header.startsWith("dex\n") && !header.startsWith("cdex")
                && !header.startsWith("\177ELF") && !header.startsWith("MZ") && !header.startsWith("#!")
                && !(header.trim().startsWith("-----BEGIN ") && header.contains("PRIVATE KEY")), PAYLOAD);
    }

    private static final class Node {
        final String tag;
        final Map<String,String> attrs = new HashMap<>();
        final List<Node> children = new ArrayList<>();
        Node(String tag) { this.tag = tag; }
        String attr(String key) { return attrs.get(key); }
        boolean has(String key) { return attrs.containsKey(key); }
        boolean is(String key, String value) { return value.equals(attr(key)); }
    }

    private static Node parse(byte[] raw) throws Exception {
        AndroidBinXmlParser p = new AndroidBinXmlParser(ByteBuffer.wrap(raw));
        ArrayDeque<Node> stack = new ArrayDeque<>();
        Node root = null;
        int elements = 0, text = 0;
        for (int e = p.next(); e != AndroidBinXmlParser.EVENT_END_DOCUMENT; e = p.next()) {
            if (e == AndroidBinXmlParser.EVENT_START_ELEMENT) {
                must(++elements <= 1024 && stack.size() < 12 && p.getAttributeCount() <= 80, MANIFEST);
                Node n = new Node(p.getName());
                if (stack.isEmpty()) {
                    must(root == null && "manifest".equals(n.tag), MANIFEST);
                    root = n;
                } else stack.peek().children.add(n);
                for (int i = 0; i < p.getAttributeCount(); i++) {
                    String ns = p.getAttributeNamespace(i);
                    String key = p.getAttributeName(i);
                    if (ns == null || ns.isEmpty()) key = ":" + key;
                    else must(ns.equals(A), MANIFEST);
                    String value = p.getAttributeStringValue(i);
                    text += key.length() + value.length();
                    must(text <= 262144 && n.attrs.put(key, value) == null, MANIFEST);
                }
                stack.push(n);
            } else if (e == AndroidBinXmlParser.EVENT_END_ELEMENT) {
                must(!stack.isEmpty() && stack.pop().tag.equals(p.getName()), MANIFEST);
            }
        }
        must(root != null && stack.isEmpty(), MANIFEST);
        return root;
    }

    private static void checkManifest(Node root, BundleCheck b) throws Exception {
        must(root.is(":package", PKG) && !root.has(":split") && !root.has("sharedUserId")
                && root.is("versionName", b.version) && root.is("versionCode", Integer.toString(b.code))
                && !root.has("versionCodeMajor"), MANIFEST);
        Set<String> required = new HashSet<>(Arrays.asList("android.permission.CAMERA",
                "android.permission.INTERNET", "android.permission.USE_BIOMETRIC",
                "com.solanamobile.seedvault.ACCESS_SEED_VAULT"));
        Set<String> allowed = new HashSet<>(Arrays.asList("android.permission.USE_FINGERPRINT",
                "android.permission.VIBRATE", "android.permission.ACCESS_NETWORK_STATE",
                "android.permission.DETECT_SCREEN_CAPTURE", RECEIVER));
        allowed.addAll(required);
        Set<String> permissions = new HashSet<>();
        boolean sdk = false, custom = false;
        Node app = null;
        for (Node n : root.children) {
            if (n.tag.startsWith("uses-permission")) {
                must(allowed.contains(n.attr("name")), AUTH);
                permissions.add(n.attr("name"));
            } else if (n.tag.equals("uses-sdk")) {
                JSONObject tools = b.info.getJSONObject("tools");
                must(!sdk && n.is("minSdkVersion", "24") && tools.getInt("minSdk") == 24
                        && Integer.parseInt(n.attr("targetSdkVersion")) >= 36
                        && n.is("targetSdkVersion", tools.getString("targetSdk")), MANIFEST);
                sdk = true;
            } else if (n.tag.equals("application")) {
                must(app == null, MANIFEST);
                app = n;
            } else if (n.tag.equals("permission")) {
                must(!custom && n.is("name", RECEIVER)
                        && (n.is("protectionLevel", "0x2") || n.is("protectionLevel", "2")), AUTH);
                custom = true;
            } else must(!n.tag.equals("instrumentation") && !n.tag.startsWith("permission-"), AUTH);
        }
        must(sdk && app != null && app.is("allowBackup", "false") && !app.has("networkSecurityConfig"),
                "APK 備份或網路政策不符");
        must(permissions.containsAll(required) && permissions.equals(strings(b.info.getJSONArray("permissions")))
                && (!permissions.contains(RECEIVER) || custom), AUTH);
        for (String key : Arrays.asList("debuggable", "testOnly", "usesCleartextTraffic", "isSplitRequired"))
            must(!app.has(key) || app.is(key, "false"), "拒絕偵錯、測試或不安全的應用程式設定");
        boolean ota = false, mwa = false, launcher = false;
        for (Node c : app.children) {
            if (c.tag.equals("meta-data")) {
                if (c.is("name", "expo.modules.updates.ENABLED")) {
                    must(!ota && c.is("value", "false") && !c.has("resource"), OTA);
                    ota = true;
                }
                must(!c.is("name", "expo.modules.updates.EXPO_UPDATE_URL"), OTA);
            } else if (c.tag.equals("provider")) {
                must(c.is("exported", "false") && c.has("authorities"), EXPORT);
                for (String authority : c.attr("authorities").split(";", -1))
                    must(authority.startsWith(PKG + "."), EXPORT);
            } else if (Arrays.asList("service", "activity", "activity-alias", "receiver").contains(c.tag)) {
                if (c.is("exported", "false")) continue;
                must(c.is("exported", "true"), EXPORT);
                String name = c.attr("name");
                if (c.tag.equals("receiver") && "androidx.profileinstaller.ProfileInstallReceiver".equals(name)) {
                    must(c.is("permission", "android.permission.DUMP"), EXPORT);
                    continue;
                }
                must(c.tag.equals("activity") && (!c.has("enabled") || c.is("enabled", "true"))
                        && !c.has("permission"), EXPORT);
                if (name.startsWith(".")) name = PKG + name;
                if (name.equals(PKG + ".MwaActivity")) {
                    must(!mwa, MWA);
                    checkFilters(c, true);
                    mwa = true;
                } else {
                    must(!launcher && name.equals(PKG + ".MainActivity"), EXPORT);
                    checkFilters(c, false);
                    launcher = true;
                }
            }
        }
        must(ota, OTA);
        must(launcher && mwa, MWA);
    }

    private static void checkFilters(Node activity, boolean mwa) throws Exception {
        Set<String> expected = new HashSet<>(Arrays.asList("android.intent.category.DEFAULT",
                "android.intent.category.BROWSABLE"));
        boolean primary = false, secondary = false, launch = false;
        for (Node filter : activity.children) {
            if (!filter.tag.equals("intent-filter")) continue;
            Set<String> actions = new HashSet<>(), categories = new HashSet<>(), schemes = new HashSet<>();
            for (Node child : filter.children) {
                if (child.tag.equals("action")) actions.add(child.attr("name"));
                else if (child.tag.equals("category")) categories.add(child.attr("name"));
                else {
                    must(child.tag.equals("data") && child.attrs.size() == 1 && child.has("scheme")
                            && schemes.add(child.attr("scheme")), EXPORT);
                }
            }
            if (mwa) {
                must(schemes.size() == 1 && schemes.contains("solana-wallet"), MWA);
                if (actions.isEmpty()) {
                    must(categories.size() == 1 && categories.contains("android.intent.category.DEFAULT"), MWA);
                    secondary = true;
                } else {
                    must(actions.size() == 1 && actions.contains("android.intent.action.VIEW")
                            && categories.equals(expected), MWA);
                    primary = true;
                }
            } else if (schemes.isEmpty()) {
                must(actions.size() == 1 && actions.contains("android.intent.action.MAIN")
                        && categories.size() == 1 && categories.contains("android.intent.category.LAUNCHER"), EXPORT);
                launch = true;
            } else {
                must(actions.size() == 1 && actions.contains("android.intent.action.VIEW")
                        && categories.equals(expected)
                        && Arrays.asList("salmonwallet", "exp+salmon-wallet").containsAll(schemes), EXPORT);
            }
        }
        must(mwa ? primary && secondary : launch, MWA);
    }
}
