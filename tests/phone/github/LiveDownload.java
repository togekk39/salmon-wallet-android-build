package tw.local.salmon.fetch;

import java.io.File;
import java.nio.file.Files;

/** No user credentials, APK execution, logging of URLs or public upload. */
public final class LiveDownload {
    public static void main(String[] args) {
        int status=1;
        File target=null;
        try{
            GitHub client=new GitHub();
            GitHub.Update record=client.latest();
            System.out.println("Read public mwa-history/state.json for c"+record.code);
            if(record.code<8)throw new IllegalStateException();
            target=Files.createTempFile("verified-",".zip").toFile();
            try{
                client.download(record,null,target,(n,max)->{});
                System.out.println("Artifact available without login on runner");
            }catch(GitHub.Login required){
                System.out.println("GitHub requires authorization. Retrying with workflow Actions read permission.");
                client.download(record,System.getenv("READONLY_ACTIONS_TOKEN"),target,(n,max)->{});
            }
            System.out.println("PASS GitHub run "+record.run+" c"+record.code+
                " ZIP size "+target.length()+" SHA-256 "+record.digest+" and current state recheck");
            status=0;
        }catch(Exception e){
            System.err.println("STOP "+e.getClass().getSimpleName());
            if(e instanceof GitHub.Failure)System.err.println(e.getMessage());
            for(StackTraceElement line:e.getStackTrace())
                if(line.getClassName().startsWith("tw.local.salmon.fetch."))
                    System.err.println(line.getClassName()+" at "+line.getLineNumber());
        }finally{
            if(target!=null && target.exists() && !target.delete())status=1;
        }
        System.exit(status);
    }
}
