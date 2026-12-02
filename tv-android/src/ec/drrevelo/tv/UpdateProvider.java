package ec.drrevelo.tv;
import android.content.*;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import java.io.*;
public final class UpdateProvider extends ContentProvider {
    @Override public boolean onCreate(){return true;}
    private File file(Uri u)throws FileNotFoundException{
        if(!"/verified.apk".equals(u.getPath()))throw new FileNotFoundException();
        File f=new File(getContext().getCacheDir(),"tv-updates/verified.apk");
        if(!f.isFile())throw new FileNotFoundException();return f;
    }
    @Override public ParcelFileDescriptor openFile(Uri u,String mode)throws FileNotFoundException{
        if(!"r".equals(mode))throw new FileNotFoundException();return ParcelFileDescriptor.open(file(u),ParcelFileDescriptor.MODE_READ_ONLY);
    }
    @Override public String getType(Uri u){return "application/vnd.android.package-archive";}
    @Override public Cursor query(Uri u,String[] projection,String selection,String[] args,String sort){
        String[] cols=projection==null?new String[]{OpenableColumns.DISPLAY_NAME,OpenableColumns.SIZE}:projection;
        MatrixCursor c=new MatrixCursor(cols);try{File f=file(u);Object[] values=new Object[cols.length];for(int j=0;j<cols.length;j++){if(OpenableColumns.DISPLAY_NAME.equals(cols[j]))values[j]="dr-revelo-tv.apk";if(OpenableColumns.SIZE.equals(cols[j]))values[j]=f.length();}c.addRow(values);}catch(FileNotFoundException ignored){}return c;
    }
    @Override public Uri insert(Uri u,ContentValues v){throw new UnsupportedOperationException();}
    @Override public int update(Uri u,ContentValues v,String s,String[] a){throw new UnsupportedOperationException();}
    @Override public int delete(Uri u,String s,String[] a){throw new UnsupportedOperationException();}
}
