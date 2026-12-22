package tw.local.salmon.fetch;

import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Arrays;
import javax.net.ssl.HttpsURLConnection;
import org.json.JSONObject;

/** A single fixed repository. No URL, file name or credentials are accepted from metadata. */
final class GitHub {
    static final String REPO="togekk39/salmon-wallet-android-build";
    static final String API="https://api.github.com/repos/"+REPO;
    static final String STATE="/contents/state.json?ref=mwa-history";
    static final String CERT="72f93ce5b571730973014563db7023a821dd42132066a6d5a5e66788b97f7ddb";
    static final long REPO_ID=1504871383L, MAX=512L<<20;
    static final class Failure extends IOException { Failure(String message){super(message);} }
    static final class Login extends IOException {}
    interface Progress { void show(long bytes,long size); }
    private volatile boolean stopped;
    private volatile HttpsURLConnection active;
    void cancel(){
        stopped=true;
        HttpsURLConnection c=active;
        if(c!=null)c.disconnect();
    }
    private void checkActive() throws IOException {
        if(stopped || Thread.currentThread().isInterrupted())throw new InterruptedIOException();
    }
    private static void check(boolean ok) throws Failure {
        if(!ok)throw new Failure("來源、版本或雜湊不符，已停止。請核對 GitHub Actions 建置紀錄。");
    }
    static final class Update {
        final String state,sha,recipe,digest;
        final long id,run;
        final int code;
        Update(String raw) throws Exception {
            JSONObject j=new JSONObject(raw);
            state=raw;sha=j.getString("sha");recipe=j.getString("recipe");digest=j.getString("zipSha256");
            id=j.getLong("artifact");run=j.getLong("runId");code=j.getInt("versionCode");
            check(j.length()==12 && Integer.valueOf(1).equals(j.get("schema")) &&
                  "io.github.togekk39.salmonwallet.mwatest".equals(j.get("packageId")) &&
                  "mwa-test".equals(j.get("channel")) && CERT.equals(j.get("certificateSha256")) &&
                  sha.matches("[a-f0-9]{40}") && recipe.matches("[a-f0-9]{40}") &&
                  j.getString("versionName").matches("[0-9]{1,8}\\.[0-9]{1,8}\\.[0-9]{1,8}") &&
                  j.getString("sha256").matches("[a-f0-9]{64}") && digest.matches("[a-f0-9]{64}") &&
                  j.get("versionCode") instanceof Integer && code>=8 && code<=2100000000 &&
                  j.get("runId") instanceof Long && run>0 && j.get("artifact") instanceof Long && id>0);
        }
        void checkRun(JSONObject j)throws Exception {
            JSONObject owner=j.getJSONObject("head_repository");
            check(j.getLong("id")==run && j.getJSONObject("repository").getLong("id")==REPO_ID &&
                  owner.getLong("id")==REPO_ID && REPO.equals(owner.getString("full_name")) &&
                  "main".equals(j.getString("head_branch")) && recipe.equals(j.getString("head_sha")) &&
                  ".github/workflows/track-upstream.yml".equals(j.getString("path")) &&
                  Arrays.asList("schedule","workflow_dispatch").contains(j.getString("event")));
            if(!"completed".equals(j.getString("status")) || !"success".equals(j.optString("conclusion")))
                throw new Failure("建置尚未成功完成，請稍後重試。");
        }
        long checkArtifact(JSONObject j)throws Exception{
            JSONObject wf=j.getJSONObject("workflow_run");
            if(j.getBoolean("expired"))throw new Failure("GitHub 的 ZIP 已到期。需重新建置並驗證。");
            long size=j.getLong("size_in_bytes");
            check(j.getLong("id")==id && wf.getLong("id")==run &&
                  wf.getLong("head_repository_id")==REPO_ID && wf.getLong("repository_id")==REPO_ID &&
                  recipe.equals(wf.getString("head_sha")) && "main".equals(wf.getString("head_branch")) &&
                  j.getString("name").matches("MWA-verified-c"+code+"-"+sha.substring(0,12)+"-[1-9][0-9]*") &&
                  ("sha256:"+digest).equals(j.getString("digest")) && size>0 && size<=MAX);
            return size;
        }
    }
    static URL blob(String location) throws Exception {
        check(location!=null && location.length()<=16384 && location.indexOf('\\')<0);
        URI uri=new URI(location);
        String host=uri.getHost();
        check("https".equals(uri.getScheme()) && host!=null && uri.getRawUserInfo()==null &&
              (uri.getPort()==-1 || uri.getPort()==443) && uri.getRawFragment()==null &&
              (host.matches("productionresultssa[0-9]+\\.blob\\.core\\.windows\\.net") ||
               "results-receiver.actions.githubusercontent.com".equals(host)));
        return uri.toURL();
    }
    static boolean tokenFormat(String token){return token.matches("github_pat_[a-zA-Z0-9_]{35,200}");}
    private HttpsURLConnection open(URL url,String accept,String token)throws Exception {
        checkActive();
        HttpsURLConnection c=(HttpsURLConnection)url.openConnection();
        active=c;
        c.setConnectTimeout(15000);c.setReadTimeout(35000);
        c.setUseCaches(false);c.setInstanceFollowRedirects(false);
        c.setRequestProperty("User-Agent","Salmon-Android-Download/1");
        c.setRequestProperty("Accept",accept);
        c.setRequestProperty("Accept-Encoding","identity");
        c.setRequestProperty("Cache-Control","no-cache");
        if(token!=null){
            // The Android field only accepts a fine-grained PAT. The isolated JVM test
            // can also use the repository's short-lived read-only installation token.
            check((tokenFormat(token) || token.matches("ghs_[a-zA-Z0-9_]{30,512}")) &&
                  "api.github.com".equals(url.getHost()) &&
                  url.toString().startsWith(API+"/actions/"));
            c.setRequestProperty("Authorization","Bearer "+token);
        }
        return c;
    }
    private void close(){
        HttpsURLConnection c=active;active=null;
        if(c!=null)c.disconnect();
    }
    private static void status(int code,boolean anonymous)throws Exception{
        if(code==200)return;
        if(code==429 && !anonymous)throw new Failure("GitHub 暫時限制下載，請稍後重試。");
        if(anonymous && (code==401 || code==403 || code==404 || code==429))throw new Login();
        if(code==401 || code==403 || code==404)
            throw new Failure("無法讀取 Actions。請確認唯讀權限、期限與 GitHub 的請求限制。");
        throw new Failure("GitHub 回應異常，請稍後重試。");
    }
    private String json(String path,String token,int max)throws Exception {
        boolean raw=STATE.equals(path);
        try {
            HttpsURLConnection c=open(new URL(API+path),raw?"application/vnd.github.raw+json":"application/vnd.github+json",token);
            int code=c.getResponseCode();
            // GitHub applies a small anonymous REST limit per IP. The same public
            // branch is also available from its raw file host without a token.
            if(raw && (code==403 || code==429)){
                close();
                c=open(new URL("https://raw.githubusercontent.com/"+REPO+"/mwa-history/state.json"),
                    "application/octet-stream",null);
                code=c.getResponseCode();
            }
            status(code,token==null && !raw);
            check(c.getContentLengthLong()<=max);
            try(InputStream in=c.getInputStream();ByteArrayOutputStream body=new ByteArrayOutputStream()){
                byte[] b=new byte[8192];
                for(int n;(n=in.read(b))!=-1;){
                    checkActive();
                    check(n>0 && body.size()+n<=max);body.write(b,0,n);
                }
                return new String(body.toByteArray(),StandardCharsets.UTF_8);
            }
        } finally {close();}
    }
    Update latest()throws Exception { return new Update(json(STATE,null,32768)); }
    long verify(Update u,String token)throws Exception{
        u.checkRun(new JSONObject(json("/actions/runs/"+u.run,token,1<<20)));
        return u.checkArtifact(new JSONObject(json("/actions/artifacts/"+u.id,token,1<<17)));
    }
    void download(Update u,String token,File file,Progress progress)throws Exception {
        long size=verify(u,token);
        if(file.getParentFile().getUsableSpace()<size+(64L<<20))throw new Failure("手機儲存空間不足，請保留至少 1 GB。");
        boolean complete=false;
        try {
            HttpsURLConnection c=open(new URL(API+"/actions/artifacts/"+u.id+"/zip"),"application/vnd.github+json",token);
            int code=c.getResponseCode();
            if(code==302){
                URL location=blob(c.getHeaderField("Location"));
                close();
                c=open(location,"application/octet-stream",null);
                status(c.getResponseCode(),false);
            }else status(code,token==null);
            long n=c.getContentLengthLong();
            check(n==-1 || n==size);
            try(InputStream in=c.getInputStream();OutputStream out=new FileOutputStream(file)){
                copy(in,out,size,u.digest,progress);
            }
            close();
            checkActive();
            if(!latest().state.equals(u.state))throw new Failure("下載時最新版已變更，請重新檢查。");
            complete=true;
        } finally {
            close();
            if(!complete)file.delete();
        }
    }
    void copy(InputStream in,OutputStream out,long size,String expected,Progress progress)throws Exception {
        check(size>0 && size<=MAX);
        long started=System.nanoTime(),total=0,last=-1;
        MessageDigest md=MessageDigest.getInstance("SHA-256");
        byte[] buf=new byte[65536];
        for(int n;(n=in.read(buf))!=-1;){
            checkActive();
            total+=n;
            check(n>0 && total<=size && System.nanoTime()-started < 900_000_000_000L);
            md.update(buf,0,n);out.write(buf,0,n);
            if(total*100/size!=last){last=total*100/size;progress.show(total,size);}
        }
        StringBuilder hex=new StringBuilder();
        for(byte b:md.digest())hex.append(Integer.toHexString((b&255)|256).substring(1));
        check(total==size && expected.contentEquals(hex));
    }
}
