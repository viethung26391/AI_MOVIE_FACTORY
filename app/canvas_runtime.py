"""Background-only image decoding and read-only reuse scans. No Qt objects here."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from collections import OrderedDict
import io, time
from . import asset_reuse

class CanvasRuntime:
    def __init__(self,path):
        self.path=Path(path);self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix='master-scan');self.images=ThreadPoolExecutor(max_workers=2,thread_name_prefix='thumbnail');self.scan=None;self.scan_pid='';self.last={};self.failed={};self.pending={};self.closed=False
    def request_reuse(self,pid,change,force=False,now=None):
        if self.closed or not pid or self.scan is not None:return False
        now=time.monotonic() if now is None else now
        old,t=self.last.get(pid,(None,-1e10))
        # On data change debounce; unchanged projects get a cheap file/metadata check at 30s.
        if not force and (now-t<2 or (change==old and now-t<30)):return False
        self.last[pid]=(change,now);self.scan_pid=pid
        self.scan=self.pool.submit(asset_reuse.scan_background,self.path,pid,self.failed.get(pid,{}));return True
    def take_reuse(self):
        if self.scan is None or not self.scan.done():return None
        f=self.scan;pid=self.scan_pid;self.scan=None;self.scan_pid=''
        prepared,failed=f.result();self.failed[pid]=failed
        return pid,prepared
    def request_image(self,key):
        if self.closed or key in self.pending or len(self.pending)>=8:return
        self.pending[key]=self.images.submit(decode_thumbnail,key)
    def take_images(self):
        ready=[]
        for key,f in list(self.pending.items()):
            if f.done():
                del self.pending[key]
                try:ready.append((key,f.result()))
                except Exception:ready.append((key,None))
        return ready
    def close(self):
        self.closed=True;self.pool.shutdown(wait=False,cancel_futures=True);self.images.shutdown(wait=False,cancel_futures=True)

def image_key(path):
    if not path or Path(path).suffix.lower() not in ('.png','.jpg','.jpeg','.webp'):return None
    stamp=asset_reuse.file_stamp(path)
    return (str(path),stamp) if stamp else None

def decode_thumbnail(key):
    from PIL import Image,ImageOps
    path,stamp=key
    if asset_reuse.file_stamp(path)!=stamp:return None
    try:
        with Image.open(path) as img:
            if img.width*img.height>40_000_000:return None
            img.draft('RGB',(600,450));img.thumbnail((600,450));img=ImageOps.exif_transpose(img);img=img.convert('RGBA' if 'A' in img.getbands() else 'RGB')
            out=io.BytesIO();img.save(out,format='PNG')
        return out.getvalue() if asset_reuse.file_stamp(path)==stamp else None
    except (OSError,ValueError,Image.DecompressionBombError):return None
