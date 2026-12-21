package tw.local.salmon;

import java.io.File;

/** Non-release format test only. Does not create a Records.Source, access a key or save a record. */
public final class VerifyCandidate {
    public static void main(String[] args) throws Exception {
        if (args.length != 7) throw new IllegalArgumentException();
        File archive = new File(args[0]), extracted = new File(args[1]);
        int code = Integer.parseInt(args[4]);
        BundleCheck bundle = BundleCheck.read(archive, extracted, args[2], args[3]);
        if (bundle.code != code || bundle.previous != code - 1 ||
                !bundle.recipe.equals(args[5]) || bundle.info.getLong("runId") != Long.parseLong(args[6]) ||
                !bundle.review.getBoolean("isolatedFormatTest") ||
                !Signer.hash(extracted).equals(args[3])) throw new IllegalStateException();
        ApkPolicy.check(extracted, bundle);
        Records.newer(code, code - 1, code - 1);
        System.out.println("PASS original phone BundleCheck, ApkPolicy and Records.newer c" +
            (code - 1) + " to c" + code + " (local format test only)");
    }
}
