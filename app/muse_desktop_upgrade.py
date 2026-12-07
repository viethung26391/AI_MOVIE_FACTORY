"""Graceful upgrade of the exact local Studio workspace. Never kills processes."""
import hashlib,json,re,sys,time,urllib.request,urllib.error
from pathlib import Path

BASE="http://127.0.0.1:19731"
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def close(data):
    workspace=hashlib.sha256(json.dumps(str(Path(data).resolve()),ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
    op=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    with op.open(BASE+"/desktop-info",timeout=5) as r:
        identity=json.loads(r.read(4096))
    if identity.get("product")!="HUNGPV_MUSE_DESKTOP_V1" or identity.get("workspace")!=workspace:
        raise ValueError("UNRELATED_STUDIO_OR_WORKSPACE")
    with op.open(BASE+"/",timeout=8) as r:
        html=r.read(2*1024*1024+1).decode("utf-8")
    if len(html)>2*1024*1024 or "desktop_exit" not in html:
        raise ValueError("UNRECOGNIZED_STUDIO_EXIT_CONTRACT")
    tokens=set(re.findall(r"""['"]X-Local-Session['"]\s*:\s*"([A-Za-z0-9_-]{43})" """.strip(),html))
    if len(tokens)!=1:raise ValueError("STUDIO_SESSION_NOT_VERIFIED")
    request=urllib.request.Request(BASE+"/pilot",data=b'{"action":"desktop_exit"}',headers={"Origin":BASE,"X-Local-Session":tokens.pop(),"Content-Type":"application/json"},method="POST")
    with op.open(request,timeout=8) as r:
        result=json.loads(r.read(4096))
    if result.get("state")!="CLOSED":raise ValueError("EXIT_NOT_CONFIRMED")
    print("OLD_STUDIO_GRACEFUL_EXIT_PASS",flush=True)

if __name__=="__main__":
    try:close(sys.argv[1])
    except urllib.error.HTTPError as exc:
        print("STUDIO_BUSY_OR_EXIT_BLOCKED_HTTP_"+str(exc.code),file=sys.stderr)
        sys.exit(1)
    except Exception as exc:
        print("STUDIO_EXIT_NOT_CONFIRMED: "+type(exc).__name__,file=sys.stderr)
        sys.exit(1)
