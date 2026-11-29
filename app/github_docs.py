"""Explicit user-initiated download of upstream text documentation only.
GitHub API, immutable commit, conservative license allowlist; no remote execution.
"""
import json, base64, hashlib, re, tempfile, shutil, posixpath, os, datetime
from collections import deque
from pathlib import Path
import requests
from .contracts import sha256
ROOT=Path(__file__).resolve().parents[1]/'workflows'/'V7'
LICENSES={'MIT','Apache-2.0','BSD-2-Clause','BSD-3-Clause','ISC','CC-BY-4.0','CC0-1.0'}

def registry(pro=False):
    base=json.loads((ROOT/'SKILL_ROUTER.json').read_text(encoding='utf-8'))['sources']
    if not pro:return base
    extra=json.loads((ROOT.parent/'V86'/'ORIGINAL_REGISTRY.json').read_text(encoding='utf-8'))['sources']
    priority=['zenstory-ai/drama-skills','wuwangzhang1216/DirectorSKILL','masonmosen/muse-video-prompt-skill','djyy1031/ai-comic-drama-director-skills','sonlovinbot-team/Muse-animated-short-film','dunkeyyfong/ai-film-director','dichenxiang/muse-video-prompt','xiaobaicy/seedance-short-drama-director-skill','imagineVid/Awesome-muse-video-prompts-and-skills'];return sorted({x['repo']:x for x in base+extra}.values(),key=lambda x:priority.index(x['repo']) if x['repo'] in priority else len(priority))

def markdown_dependencies(path,raw):
    """Only same-repo, relative Markdown references. Bounded traversal; no execution."""
    text=raw.decode('utf-8');found=[]
    for match in re.finditer(r'\]\(([^\s)]+\.md)(?:#[^\s)]*)?\)|`([A-Za-z0-9_./-]+\.md)`',text):
        x=match.group(1) or match.group(2)
        if x.startswith('/') or '://' in x:continue
        # Inline root-relative references (references/foo.md) often appear in SKILL.md.
        candidate=posixpath.normpath(posixpath.join(posixpath.dirname(path),x))
        if re.fullmatch(r'[A-Za-z0-9_./-]+\.md',candidate) and not candidate.startswith('../') and '..' not in candidate.split('/'):
            found.append(candidate)
    return list(dict.fromkeys(found))

def atomic_bytes(path,raw):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.doc_')
    try:
        with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:Path(tmp).unlink(missing_ok=True)

def sync(cache,progress=None):
    cache=Path(cache);cache.mkdir(parents=True,exist_ok=True);results=[];session=requests.Session()
    def get(url):
        r=session.get('https://api.github.com/'+url,timeout=(8,20),allow_redirects=False,headers={'Accept':'application/vnd.github+json','User-Agent':'HungPV-Studio-R7-docs'});r.raise_for_status();return r.json()
    for i,item in enumerate(registry(pro=True),1):
        repo=item['repo'];key=repo.replace('/','__');status={'repo':repo,'status':'UNAVAILABLE'}
        try:
            from urllib.parse import quote
            root='repos/'+repo;meta=get(root);branch=meta['default_branch'];commit=get(root+'/commits/'+quote(branch,safe=''))['sha'];assert re.fullmatch('[0-9a-f]{40}',commit)
            license_data=get(root+'/license?ref='+commit);spdx=license_data.get('license',{}).get('spdx_id')
            if spdx not in LICENSES:status['status']='LICENSE_RESTRICTED';raise ValueError('Giấy phép không nằm trong danh sách cho phép: '+str(spdx))
            lic=base64.b64decode(license_data['content'],validate=False);lic.decode('utf-8');assert len(lic)<100000
            docs={'LICENSE.txt':lic};total=len(lic)
            # Only entrypoints and directly relevant reference markdown. No external cases/media or executable files.
            paths=deque(item['entrypoints']);visited=set();missing=[]
            while paths and len(visited)<32:
                p=paths.popleft()
                if p in visited:continue
                visited.add(p)
                if not re.fullmatch(r'[A-Za-z0-9_./-]+\.md',p) or '..' in p.split('/'):continue
                try:
                    with session.get('https://raw.githubusercontent.com/'+repo+'/'+commit+'/'+p,timeout=(8,20),allow_redirects=False,stream=True,headers={'User-Agent':'HungPV-Studio-V86-docs'}) as r:
                        if r.status_code!=200:missing.append(p);continue
                        chunks=[];size=0
                        for chunk in r.iter_content(16384):
                            size+=len(chunk)
                            if size>160000:raise ValueError('Document too large')
                            chunks.append(chunk)
                        raw=b''.join(chunks)
                    raw.decode('utf-8');assert 0<len(raw)<160000
                    if total+len(raw)>450000:missing.append(p);continue
                    docs[p]=raw;total+=len(raw)
                    paths.extend(q for q in markdown_dependencies(p,raw) if q not in visited)
                except Exception:missing.append(p)
            missing.extend(x for x in paths if x not in visited)
            if len(docs)==1:raise ValueError('Không tải được entrypoint')
            with tempfile.TemporaryDirectory(dir=cache) as td:
                temp=Path(td)/'docs';temp.mkdir()
                for p,b in docs.items():f=temp/p;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(b)
                report={'repo':repo,'commit':commit,'license':spdx,'files':{p:sha256(b) for p,b in docs.items()},'status':'ORIGINAL_FETCHED','retrieved_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source_url':item['url'],'missing_paths':list(dict.fromkeys(missing))[:100]}
                (temp/'SOURCE.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
                dest=cache/key/commit;dest.parent.mkdir(exist_ok=True)
                if not dest.exists():temp.rename(dest)
                else:
                    # Refresh an existing commit cache; old builds did not add newly discovered files.
                    for p,b in docs.items():atomic_bytes(dest/p,b)
                    atomic_bytes(dest/'SOURCE.json',(temp/'SOURCE.json').read_bytes())
                atomic_bytes(cache/key/'current.txt',commit.encode('ascii'));status=report
        except Exception as ex:status['reason']=str(ex)[:220]
        results.append(status)
        atomic_bytes(cache/key/'last_sync.json',json.dumps(status,ensure_ascii=False).encode())
        if progress:progress('Tải tài liệu GitHub (không chạy code)',i,len(registry(pro=True)),repo+' '+status['status'])
    return results

def cached_docs(cache,pro=False):
    cache=Path(cache);files={};statuses=[]
    for item in registry(pro=pro):
        repo=item['repo'];key=repo.replace('/','__');p=cache/key
        try:
            commit=(p/'current.txt').read_text().strip();assert re.fullmatch('[0-9a-f]{40}',commit)
            root=p/commit;meta=json.loads((root/'SOURCE.json').read_text());assert meta['repo']==repo and meta['commit']==commit and meta['license'] in LICENSES
            part={};total=0
            for name,h in meta['files'].items():
                assert re.fullmatch(r'[A-Za-z0-9_./-]+\.(md|txt)',name) and '..' not in name.split('/') and not name.startswith('/')
                f=root/name;assert root.resolve() in f.resolve().parents and f.is_file() and not f.is_symlink();b=f.read_bytes();assert sha256(b)==h and len(b)<=160000;total+=len(b);assert total<=450000
                part['github_skills/'+key+'/'+name]=b
            assert 'github_skills/'+key+'/LICENSE.txt' in part
            files.update(part);meta=dict(meta);last=p/'last_sync.json'
            if last.is_file():
                try:meta['last_sync_status']=json.loads(last.read_text(encoding='utf-8')).get('status')
                except (ValueError,OSError):pass
            statuses.append(meta)
        except Exception:
            try:failed=json.loads((p/'last_sync.json').read_text(encoding='utf-8'));statuses.append({'repo':repo,'url':item['url'],'status':failed.get('status','UNAVAILABLE') if failed.get('status') in ('UNAVAILABLE','LICENSE_RESTRICTED') else 'UNAVAILABLE','reason':failed.get('reason','Cache missing or invalid')})
            except (OSError,ValueError):statuses.append({'repo':repo,'url':item['url'],'status':'LINK_ONLY'})
    files['context/github_sources.json']=statuses
    return files
