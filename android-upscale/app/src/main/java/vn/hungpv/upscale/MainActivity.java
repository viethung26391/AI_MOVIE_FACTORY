package vn.hungpv.upscale;
import android.app.Activity;
import android.content.ContentValues;
import android.content.Intent;
import android.graphics.Color;
import android.media.MediaMetadataRetriever;
import android.net.Uri;
import android.os.Bundle;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.provider.MediaStore;
import android.view.WindowManager;
import android.widget.*;
import androidx.media3.common.Effect;
import androidx.media3.common.MediaItem;
import androidx.media3.common.MimeTypes;
import androidx.media3.common.util.UnstableApi;
import androidx.media3.effect.Presentation;
import androidx.media3.transformer.*;
import java.io.*;
import java.util.Collections;
import java.util.concurrent.Executors;
import java.util.concurrent.ExecutorService;
@UnstableApi
public final class MainActivity extends Activity {
    private final Handler main=new Handler(Looper.getMainLooper());
    private final ExecutorService io=Executors.newSingleThreadExecutor();
    private Uri source,saved;
    private int[] input;
    private int selected=1080;
    private Button pick,start,cancel,open;
    private RadioGroup choices;
    private TextView info,status;
    private ProgressBar bar;
    private Transformer transformer;
    private File temp;
    private boolean busy,saving,loading;
    private volatile boolean destroyed;
    private final Runnable tick=new Runnable(){public void run(){
        if(transformer==null)return;
        ProgressHolder p=new ProgressHolder();
        if(transformer.getProgress(p)==Transformer.PROGRESS_STATE_AVAILABLE){
            bar.setIndeterminate(false);bar.setProgress(p.progress);status.setText("Đang upscale: "+p.progress+"%");
        }else bar.setIndeterminate(true);
        main.postDelayed(this,500);
    }};
    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        ScrollView scroll=new ScrollView(this);
        LinearLayout root=new LinearLayout(this);root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(20),dp(22),dp(20),dp(24));root.setBackgroundColor(Color.rgb(17,24,39));
        scroll.addView(root);setContentView(scroll);
        root.addView(txt("HUNGPV UPSCALE",26));root.addView(txt("ANDROID • OFFLINE • V1",13));
        pick=button(root,"1. CHỌN VIDEO",()->pickVideo());
        info=txt("Chưa chọn video",16);root.addView(info);
        root.addView(txt("2. CHỌN ĐỘ PHÂN GIẢI",18));
        choices=new RadioGroup(this);choices.setOrientation(RadioGroup.HORIZONTAL);
        for(int n:new int[]{1080,1440,2160}){
            RadioButton b=new RadioButton(this);b.setId(n);b.setText(n==1080?"1080p":n==1440?"2K":"4K");
            choices.addView(b,new RadioGroup.LayoutParams(0,dp(56),1));
        }
        root.addView(choices);choices.check(selected);
        choices.setOnCheckedChangeListener((g,id)->{selected=id;refresh();});
        root.addView(txt("GPU resize • H.264 MP4 • Giữ tỷ lệ\nKhông AI phục hồi chi tiết ở V1",14));
        start=button(root,"3. BẮT ĐẦU UPSCALE",()->begin());
        cancel=button(root,"HỦY",()->cancelExport());
        bar=new ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal);bar.setMax(100);root.addView(bar,new LinearLayout.LayoutParams(-1,dp(22)));
        status=txt("Sẵn sàng",15);root.addView(status);
        open=button(root,"MỞ VIDEO ĐÃ LƯU",()->openOutput());refresh();
    }
    private int dp(int n){return Math.round(n*getResources().getDisplayMetrics().density);}
    private TextView txt(String s,int size){TextView v=new TextView(this);v.setText(s);v.setTextSize(size);v.setTextColor(Color.WHITE);v.setPadding(0,dp(9),0,dp(9));return v;}
    private Button button(LinearLayout l,String s,Runnable action){Button b=new Button(this);b.setText(s);b.setOnClickListener(v->action.run());l.addView(b,new LinearLayout.LayoutParams(-1,dp(56)));return b;}
    private void pickVideo(){Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT);i.addCategory(Intent.CATEGORY_OPENABLE);i.setType("video/*");i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);startActivityForResult(i,41);}
    @Override protected void onActivityResult(int req,int result,Intent data){super.onActivityResult(req,result,data);if(req!=41||result!=RESULT_OK||data==null||data.getData()==null)return;
        source=data.getData();input=null;saved=null;loading=true;status.setText("Đang đọc video…");refresh();Uri uri=source;
        io.execute(()->{try{int[] d=dimensions(uri);main.post(()->{if(destroyed)return;input=d;loading=false;status.setText("Sẵn sàng");refresh();});}
            catch(Exception e){main.post(()->{if(destroyed)return;loading=false;source=null;status.setText("Không đọc được video: "+e.getMessage());refresh();});}});
    }
    private int[] dimensions(Uri uri)throws Exception{MediaMetadataRetriever m=new MediaMetadataRetriever();try{m.setDataSource(this,uri);return readSize(m);}finally{m.release();}}
    private int[] dimensions(File file)throws Exception{MediaMetadataRetriever m=new MediaMetadataRetriever();try{m.setDataSource(file.getAbsolutePath());return readSize(m);}finally{m.release();}}
    private static int[] readSize(MediaMetadataRetriever m){String r=m.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_ROTATION);return Dimensions.oriented(Integer.parseInt(m.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_WIDTH)),Integer.parseInt(m.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_HEIGHT)),r==null?0:Integer.parseInt(r));}
    private void refresh(){
        pick.setEnabled(!busy&&!loading);start.setEnabled(!busy&&!loading&&input!=null&&selected>=Math.min(input[0],input[1]));
        cancel.setEnabled(busy&&!saving);open.setEnabled(!busy&&saved!=null);
        for(int i=0;i<choices.getChildCount();i++)choices.getChildAt(i).setEnabled(!busy&&!loading);
        if(input==null){info.setText(loading?"Đang đọc video…":"Chưa chọn video");return;}
        int[] d=Dimensions.target(input[0],input[1],selected);
        info.setText(input[0]+" × "+input[1]+" → "+d[0]+" × "+d[1]+(selected<Math.min(input[0],input[1])?"\nHãy chọn độ phân giải cao hơn.":""));
    }
    private void begin(){if(busy||source==null||input==null)return;
        int[] dest=Dimensions.target(input[0],input[1],selected);int target=selected;
        if(Math.min(input[0],input[1])>target)return;
        busy=true;saving=false;saved=null;refresh();getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        bar.setProgress(0);bar.setIndeterminate(true);status.setText("Đang chuẩn bị…");
        try{
            temp=new File(getCacheDir(),"upscale_"+System.nanoTime()+".mp4");
            int bitrate=target==1080?16000000:target==1440?28000000:48000000;
            DefaultEncoderFactory factory=new DefaultEncoderFactory.Builder(this).setEnableFallback(false)
                .setRequestedVideoEncoderSettings(new VideoEncoderSettings.Builder().setBitrate(bitrate).build()).build();
            transformer=new Transformer.Builder(this).setVideoMimeType(MimeTypes.VIDEO_H264).setEncoderFactory(factory)
                .addListener(new Transformer.Listener(){
                    @Override public void onCompleted(Composition c,ExportResult r){transformer=null;main.removeCallbacks(tick);publish(dest,target);}
                    @Override public void onError(Composition c,ExportResult r,ExportException e){transformer=null;finish("Xuất thất bại: "+e.getMessage(),false);}
                }).build();
            Effect scale=Presentation.createForWidthAndHeight(dest[0],dest[1],Presentation.LAYOUT_SCALE_TO_FIT);
            EditedMediaItem item=new EditedMediaItem.Builder(MediaItem.fromUri(source)).setEffects(new Effects(Collections.emptyList(),Collections.singletonList(scale))).build();
            transformer.start(item,temp.getAbsolutePath());main.post(tick);
        }catch(Exception e){if(transformer!=null){transformer.cancel();transformer=null;}finish("Không thể xuất: "+e.getMessage(),false);}
    }
    private void publish(int[] dest,int target){saving=true;refresh();bar.setIndeterminate(true);status.setText("Đang kiểm tra và lưu…");File file=temp;
        io.execute(()->{Uri out=null;try{
            int[] actual=dimensions(file);if(actual[0]!=dest[0]||actual[1]!=dest[1])throw new IOException("Thiết bị xuất "+actual[0]+" × "+actual[1]+", không đúng mức đã chọn.");
            ContentValues v=new ContentValues();v.put(MediaStore.Video.Media.DISPLAY_NAME,"HUNGPV_"+(target==2160?"4K":target==1440?"2K":"1080p")+"_"+System.currentTimeMillis()+".mp4");
            v.put(MediaStore.Video.Media.MIME_TYPE,"video/mp4");v.put(MediaStore.Video.Media.RELATIVE_PATH,Environment.DIRECTORY_MOVIES+"/HUNGPV_UPSCALE");v.put(MediaStore.Video.Media.IS_PENDING,1);
            out=getContentResolver().insert(MediaStore.Video.Media.EXTERNAL_CONTENT_URI,v);if(out==null)throw new IOException("Không tạo được file đích");
            try(InputStream in=new FileInputStream(file);OutputStream os=getContentResolver().openOutputStream(out,"w")){if(os==null)throw new IOException("Không mở được file đích");byte[] buf=new byte[1024*1024];int n;while((n=in.read(buf))!=-1)os.write(buf,0,n);}
            ContentValues done=new ContentValues();done.put(MediaStore.Video.Media.IS_PENDING,0);if(getContentResolver().update(out,done,null,null)!=1)throw new IOException("Không hoàn tất được file đích");
            Uri finalOut=out;main.post(()->{if(destroyed)return;saved=finalOut;finish("HOÀN TẤT • "+actual[0]+" × "+actual[1]+"\nMovies/HUNGPV_UPSCALE",true);});
        }catch(Exception e){if(out!=null)getContentResolver().delete(out,null,null);main.post(()->{if(!destroyed)finish("Lỗi lưu: "+e.getMessage(),false);});}
        finally{file.delete();}});
    }
    private void cancelExport(){if(transformer!=null){transformer.cancel();transformer=null;finish("Đã hủy",false);}}
    private void finish(String msg,boolean ok){main.removeCallbacks(tick);if(temp!=null)temp.delete();temp=null;busy=false;saving=false;bar.setIndeterminate(false);bar.setProgress(ok?100:0);status.setText(msg);getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);refresh();}
    private void openOutput(){if(saved==null)return;try{Intent i=new Intent(Intent.ACTION_VIEW);i.setDataAndType(saved,"video/mp4");i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);startActivity(i);}catch(Exception e){status.setText("Đã lưu trong Movies/HUNGPV_UPSCALE");}}
    @Override protected void onDestroy(){destroyed=true;main.removeCallbacks(tick);if(transformer!=null){transformer.cancel();transformer=null;}if(!saving&&temp!=null)temp.delete();io.shutdown();super.onDestroy();}
}