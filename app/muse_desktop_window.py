"""Open the local studio as a standalone Chromium app window, no BAT or extra packages."""
import json, os, subprocess, urllib.request
from pathlib import Path

PORT=19731
PRODUCT="HUNGPV_MUSE_DESKTOP_V1"

def browser():
    roots=[Path(os.environ.get(k,"C:/Program Files")) for k in ("ProgramFiles","ProgramFiles(x86)")]
    if os.environ.get("LOCALAPPDATA"):roots.append(Path(os.environ["LOCALAPPDATA"]))
    for p in roots:
        for tail in ("Google/Chrome/Application/chrome.exe","Microsoft/Edge/Application/msedge.exe"):
            candidate=p/tail
            if candidate.is_file():return candidate
    raise RuntimeError("Chrome or Edge not found")

def open_window(url,folder):
    profile=Path(folder)/"DESKTOP_PROFILE"
    profile.mkdir(parents=True,exist_ok=True)
    subprocess.Popen([str(browser()),"--user-data-dir="+str(profile),"--no-first-run","--app="+url,"--start-maximized"],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)

def existing(base_id):
    """Do not open an unrelated service that happens to occupy our port."""
    try:
        op=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with op.open("http://127.0.0.1:"+str(PORT)+"/desktop-info",timeout=2) as response:
            data=json.loads(response.read(4096))
        return data=={"product":PRODUCT,"workspace":base_id}
    except Exception:return False

def show_error(message):
    if os.name=="nt":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None,str(message),"HUNGPV MUSE MOVIE FACTORY PRO",0x10)
