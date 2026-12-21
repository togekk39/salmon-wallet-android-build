package tw.local.salmon;
import java.io.File;
import java.nio.file.Files;
import java.nio.file.Paths;
import org.json.JSONObject;

/** Compile beside, and directly invoke, the original offline phone checks. No signing inputs. */
public final class VerifyArchive {
    public static void main(String[] args) throws Exception {
        if(args.length!=5)throw new IllegalArgumentException("state, ZIP, temporary APK, signed code, installed code");
        Records.Source source = new Records.Source(new JSONObject(Files.readString(Paths.get(args[0]))));
        File target = new File(args[2]);
        BundleCheck check = BundleCheck.read(new File(args[1]),target,source.zip,source.apk);
        source.check(check);
        ApkPolicy.check(target,check);
        System.out.println("PASS phone archive, independent state, two hashes, APK policy and MWA manifest c"+check.previous+" -> c"+check.code);
        for (int[] codes : new int[][]{{check.code,0},{0,check.code},{check.code+1,0},{0,check.code+1}}) {
            try { Records.newer(check.code,codes[0],codes[1]); }
            catch(Exception expected){ continue; }
            throw new AssertionError("Phone accepted a duplicate or downgrade");
        }
        System.out.println("PASS original phone validator rejects signed or installed duplicate and downgrade");
        // Exercise the real version comparison separately from the real archive.
        // A successful counter check alone says nothing about a future APK.
        for (int candidate=7; candidate<=8; ++candidate) {
            for (int local=6; local<=8; ++local) {
                for (int device=6; device<=8; ++device) {
                    boolean ok = true;
                    try { Records.newer(candidate,local,device); }
                    catch(Exception refused){ ok=false; }
                    if (ok != (candidate > Math.max(local,device))) throw new AssertionError("Unexpected version gate");
                }
            }
        }
        System.out.println("PASS 18 comparisons in original Records.newer, counters only, c7 or c8 versus c6 through c8");
        int signed = Integer.parseInt(args[3]), installed = Integer.parseInt(args[4]);
        if(signed < 0 || installed < 0)throw new IllegalArgumentException();
        Records.newer(check.code,signed,installed);
        System.out.println("PASS code comparison with caller-provided signed="+signed+" installed="+installed);
    }
}
