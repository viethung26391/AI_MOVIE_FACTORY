"""Safe local handoff exporter. No network, no Git push, no runtime mutation."""
from pathlib import Path
import argparse,hashlib,json,shutil,subprocess,datetime
ROOT=Path(__file__).resolve().parents[1]
EXCLUDE={'.git','.venv','.venv_BEFORE_PY312_20261124_201909_941884','.venv_fix01j_converter','__pycache__','.pytest_cache','LOCAL_BACKUPS','source_backups','build','dist','models'}
EXT={'.db','.sqlite','.sqlite3','.mp4','.mov','.mkv','.wav','.mp3','.m4a','.flac','.png','.jpg','.jpeg','.webp','.onnx','.bin','.safetensors'}
NAMES={'.env','credentials.json','cookies.json','profile.json'}

def skip(p):
    rel=p.relative_to(ROOT)
    if set(rel.parts)&EXCLUDE or p.name in NAMES or p.suffix.lower() in EXT:return True
    low=p.name.lower()
    return any(x in low for x in ('apikey','api_key','access_token','refresh_token','secret','credential','cookie','password')) and p.suffix.lower() not in {'.py','.md','.txt','.bat','.json'}

def files():return [p for p in ROOT.rglob('*') if p.is_file() and not skip(p)]
def git(cmd):
    try:return subprocess.check_output(['git',*cmd],cwd=ROOT,text=True,stderr=subprocess.STDOUT).strip()
    except Exception:return ''
def main(kind):
    stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d_%H%M%S')
    out=ROOT/'EXPORTS'/f'{kind}_{stamp}';out.mkdir(parents=True)
    rows=[]
    for p in files():
        rel=p.relative_to(ROOT);dest=out/'FULL_SOURCE'/rel;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,dest);rows.append({'path':rel.as_posix(),'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
    (out/'BASELINE.json').write_text(json.dumps({'created_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'branch':git(['branch','--show-current']),'commit':git(['rev-parse','HEAD']),'remote':git(['remote','get-url','origin']),'kind':kind,'files':len(rows)},ensure_ascii=False,indent=2),encoding='utf-8')
    (out/'SHA256SUMS.txt').write_text('\n'.join(f"{r['sha256']}  {r['path']}" for r in rows)+'\n',encoding='utf-8')
    print(out)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('kind',choices=['PROGRESS','DELTA_HANDOFF','FULL_HANDOFF']);main(p.parse_args().kind)
