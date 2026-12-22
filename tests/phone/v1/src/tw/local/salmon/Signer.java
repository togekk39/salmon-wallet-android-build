package tw.local.salmon;

import java.io.*;
import java.util.*;
import java.security.*;
import java.security.cert.X509Certificate;
import java.nio.*;
import java.nio.charset.StandardCharsets;
import com.android.apksig.*;
import org.bouncycastle.jce.provider.BouncyCastleProvider;

/** The signer has no network or Android dependencies. It accepts just the pinned update family. */
final class Signer {
    static final class Problem extends IOException { Problem(String s) { super(s); } }
    static void need(boolean ok, String msg) throws Problem { if(!ok) throw new Problem(msg); }
    static String hex(byte[] bytes) {
        StringBuilder s=new StringBuilder();
        for(byte b:bytes) s.append("0123456789abcdef".charAt((b&255)>>>4)).append("0123456789abcdef".charAt(b&15));
        return s.toString();
    }
    static String hash(File file) throws Exception {
        try(InputStream in=new FileInputStream(file)) { return copy(in,null,1L<<30); }
    }
    static String copy(InputStream in,OutputStream out,long limit) throws Exception {
        MessageDigest digest=MessageDigest.getInstance("SHA-256");
        byte[] buf=new byte[131072]; long n=0;
        for(int count;(count=in.read(buf))!=-1;){
            n+=count;
            need(n<=limit && count>0,"檔案大小不符合限制。");
            digest.update(buf,0,count);
            if(out!=null) out.write(buf,0,count);
        }
        need(n>0,"選取的檔案是空的。");
        return hex(digest.digest());
    }
    static String cert(byte[] der) throws Exception {
        return hex(MessageDigest.getInstance("SHA-256").digest(der));
    }
    // The password file format matches keytool -storepass:file. Do not trim actual whitespace.
    private static char[] decodePassword(byte[] raw) throws Exception {
        int end=raw.length;
        if(end>0 && raw[end-1]==10)end--;
        if(end>0 && raw[end-1]==13)end--;
        need(end>0 && end<=1024,"請選擇原本的密碼文字檔。");
        for(int i=0;i<end;i++)need(raw[i]!=10 && raw[i]!=13 && raw[i]!=0,"密碼檔必須只有一行。");
        CharBuffer cb=StandardCharsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(raw,0,end));
        char[] pass=new char[cb.remaining()];
        cb.get(pass); if(cb.hasArray())Arrays.fill(cb.array(),'\0');
        return pass;
    }
    static void sign(File input, File output, BundleCheck b, byte[] store, byte[] password) throws Exception {
        char[] pass=null;
        boolean created=false, success=false;
        try {
            need(hash(input).equals(b.apkHash),"暫存更新檔已變動，請重新選取。");
            created=output.createNewFile();
            need(created,"輸出檔已存在，請重試。");
            KeyStore ks;
            PrivateKey key;
            X509Certificate certificate;
            try {
                pass=decodePassword(password);
                // Explicit provider for PBES2 PKCS#12 made by recent JDKs. No global provider changes.
                ks=KeyStore.getInstance("PKCS12",new BouncyCastleProvider());
                ks.load(new ByteArrayInputStream(store),pass);
                certificate=(X509Certificate)ks.getCertificate("mwatest");
                need(certificate!=null && cert(certificate.getEncoded()).equals(BundleCheck.CERT),
                        "更新憑證不符，請使用原本的 Salmon-MWA-Update.p12。");
                certificate.checkValidity();
                key=(PrivateKey)ks.getKey("mwatest",pass);
                need(key!=null && "RSA".equals(key.getAlgorithm()),"金鑰格式不符。");
            } catch(Problem e){throw e;}
            catch(Exception e){throw new Problem("無法開啟原金鑰，請核對 .p12 和密碼檔。");}
            finally { if(pass!=null)Arrays.fill(pass,'\0');Arrays.fill(store,(byte)0);Arrays.fill(password,(byte)0); }
            ApkSigner.SignerConfig signer=new ApkSigner.SignerConfig.Builder("MWATEST",key,
                    Collections.singletonList(certificate)).build();
            new ApkSigner.Builder(Collections.singletonList(signer))
                .setMinSdkVersion(24).setInputApk(input).setOutputApk(output)
                .setV1SigningEnabled(false).setV2SigningEnabled(true).setV3SigningEnabled(true)
                .setV4SigningEnabled(false).setAlignmentPreserved(true).setLibraryPageAlignmentBytes(16384)
                .setDebuggableApkPermitted(false).setOtherSignersSignaturesPreserved(false).build().sign();
            verify(output);
            success=true;
        } finally {
            if(pass!=null)Arrays.fill(pass,'\0');
            Arrays.fill(store,(byte)0);Arrays.fill(password,(byte)0);
            if(created&&!success)output.delete();
        }
    }
    static void verify(File output) throws Exception {
        ApkVerifier.Result r=new ApkVerifier.Builder(output).setMinCheckedPlatformVersion(24)
                .setMaxCheckedPlatformVersion(36).build().verify();
        need(r.isVerified() && r.isVerifiedUsingV2Scheme() && r.isVerifiedUsingV3Scheme()
                && r.getSignerCertificates().size()==1
                && cert(r.getSignerCertificates().get(0).getEncoded()).equals(BundleCheck.CERT),
                "簽章驗證未通過，已停止輸出。");
    }
}
