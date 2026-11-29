"""P3.2.4: public archive-first skill library. No repository code execution.
Only bounded, licensed text reaches the existing V8.6 capsule. Local imports
are user-supplied, never represented as independently verified upstream bytes.
"""
import datetime as dt
import hashlib, io, json, os, re, stat, time, zipfile, shutil, subprocess, tempfile
from pathlib import Path, PurePosixPath
from collections import deque
from filelock import FileLock
import requests
from . import github_docs as old

MAX_ARCHIVE=32*1024*1024
MAX_EXPANDED=128*1024*1024
MAX_DOC=2*1024*1024
MAX_TOTAL=32*1024*1024 # safety bound for eligible text, independent of GPT budget
MAX_LOCAL_ARCHIVE=512*1024*1024
MAX_FILES=12000
LIBRARY_SCHEMA=2
MAX_TRIES=4
REPO=re.compile(r'[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}/[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}\Z')
COMMIT=re.compile(r'[0-9a-f]{40}\Z')
PATH=re.compile(r'[A-Za-z0-9_./-]+\Z')
ROLES={'screenplay','crew','dialogue','hook','reels','animation','movie','long','directing','camera','continuity','prompt','production','editing','audio','character','environment','storyboard','scene','research'}

class Restricted(ValueError): pass
class ArchiveLimit(ValueError): pass
class Deferred(Exception):
    def __init__(self,until,reason):self.until=until;super().__init__(reason)
class RemoteError(Exception):
    def __init__(self,status):self.status=status;super().__init__('HTTP '+str(status))

def now():return time.time()
def stamp():return dt.datetime.now(dt.timezone.utc).isoformat()
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p,default):
    try:return json.loads(Path(p).read_text(encoding='utf-8'))
    except (OSError,ValueError):return default

def write(p,obj):old.atomic_bytes(p,json.dumps(obj,ensure_ascii=False,indent=2).encode())
def repo_name(value):
    s=value.strip().rstrip('/')
    if s.startswith('https://github.com/'):s=s[len('https://github.com/'):]
    if s.endswith('.git'):s=s[:-4]
    if not REPO.fullmatch(s) or any(x in ('.','..') or x.endswith('.') for x in s.split('/')):raise ValueError('Chỉ nhận URL https://github.com/owner/repo hoặc owner/repo')
    return s

def items(cache):
    base={x['repo'].casefold():x for x in old.registry(pro=True)}
    custom=read(Path(cache)/'custom_registry.json',[])
    for x in custom if isinstance(custom,list) else []:
        try:
            repo=repo_name(x['repo']);roles=sorted(set(x['roles'])&ROLES)
            if roles and repo.casefold() not in base:base[repo.casefold()]={'repo':repo,'url':'https://github.com/'+repo,'roles':roles,'entrypoints':['SKILL.md','README.md'],'status':'LINK_ONLY','type':'SKILL'}
        except (ValueError,KeyError,TypeError):continue
    return list(base.values())

def add_repo(cache,url,roles):
    cache=Path(cache);repo=repo_name(url);roles=sorted(set(roles)&ROLES)
    if not roles:raise ValueError('Chọn ít nhất một nhóm Skill')
    cache.mkdir(parents=True,exist_ok=True)
    with FileLock(str(cache/'library.lock'),timeout=0):
        if any(x['repo'].casefold()==repo.casefold() for x in items(cache)):return repo
        if any(x['repo'].replace('/','__').casefold()==repo.replace('/','__').casefold() for x in items(cache)):raise ValueError('Tên nguồn trùng khóa cache')
        p=cache/'custom_registry.json';rows=read(p,[]);rows.append({'repo':repo,'roles':roles});write(p,rows)
    return repo

def item_for(cache,repo):
    repo=repo_name(repo)
    return next(x for x in items(cache) if x['repo'].casefold()==repo.casefold())

def parent(cache,repo):return Path(cache)/repo_name(repo).replace('/','__')

def safe_path(p):
    return bool(PATH.fullmatch(p)) and not p.startswith('/') and all(x not in ('','.','..') for x in p.split('/')) and not any(x.endswith('.') or x.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))} for x in p.split('/'))

def license_id(raw):
    # Conservative match of standard MIT grant, conditions and disclaimer. No inference from filename alone.
    try:t=' '.join(raw.decode('utf-8-sig').lower().split())
    except UnicodeError:return None
    canonical='permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "software"), to deal in the software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the software, and to permit persons to whom the software is furnished to do so, subject to the following conditions: the above copyright notice and this permission notice shall be included in all copies or substantial portions of the software. the software is provided "as is", without warranty of any kind, express or implied, including but not limited to the warranties of merchantability, fitness for a particular purpose and noninfringement. in no event shall the authors or copyright holders be liable for any claim, damages or other liability, whether in an action of contract, tort or otherwise, arising from, out of or in connection with the software or the use or other dealings in the software.'
    t=t.replace('“','"').replace('”','"')
    if t.endswith(canonical):
        prefix=t[:-len(canonical)].strip();
        if not prefix or re.fullmatch(r'(?:mit license\s*)?(?:copyright\s+.{1,240})?',prefix):return 'MIT'
    return {'948703bcf1cb4a2dafd21676dd01e40a58fe21bd9b425c000b9070eccb441092': 'Apache-2.0', '3de3b5118df8d74984d5d56a03ca27484aae85fac8339e6c9faa8b5c4e69460c': 'CC0-1.0'}.get(sha(t.encode()))

def archive_docs(raw):
    """No extractall. Inspect paths/limits before reading selected text."""
    if isinstance(raw,Path):
        if raw.stat().st_size>MAX_LOCAL_ARCHIVE:raise ArchiveLimit('ZIP cục bộ vượt giới hạn 512 MiB')
        source=raw
    else:
        if len(raw)>MAX_ARCHIVE:raise ArchiveLimit('Archive vượt giới hạn 32 MiB')
        source=io.BytesIO(raw)
    with zipfile.ZipFile(source) as z:
        infos=z.infolist();seen=set();roots=set();total=0;docs={}
        if len(infos)>12000:raise ArchiveLimit('Archive quá nhiều mục')
        for f in infos:
            # zipfile normalizes backslashes on Windows and truncates NULs on
            # every platform. Validate the original central-directory name
            # BEFORE using the normalized path, even for ignored/non-text files.
            original=f.orig_filename
            if original != f.filename or '\x00' in original or '\\' in original:
                raise ValueError('Archive path không an toàn (tên gốc bị chuẩn hóa)')
            path=f.filename.rstrip('/')
            # Reject traversal, symlinks, collisions, encrypted entries. Ignore non-ASCII names safely.
            if not path or path.startswith(('/','\\')) or '\\' in path or ':' in path or any(x in ('','.','..') for x in path.split('/')):raise ValueError('Archive path không an toàn')
            if stat.S_ISLNK(f.external_attr>>16) or f.flag_bits&1:raise ValueError('Archive có symlink hoặc mã hóa')
            if path.casefold() in seen:raise ValueError('Archive trùng đường dẫn')
            seen.add(path.casefold());roots.add(path.split('/')[0]);total+=f.file_size
            if total>MAX_EXPANDED:raise ArchiveLimit('Archive giải nén vượt giới hạn')
        # GitHub archives have one outer directory. Also accept flat user ZIP.
        strip=len(roots)==1 and any('/' in f.filename.rstrip('/') for f in infos)
        text_total=0
        for f in infos:
            if f.is_dir():continue
            p=f.filename.split('/',1)[1] if strip and '/' in f.filename else f.filename
            if not safe_path(p):
                if PurePosixPath(p).name.lower() in ('license','license.txt','license.md','copying'):raise Restricted('Đường dẫn giấy phép không an toàn')
                continue
            if f.file_size>MAX_DOC or not f.file_size:
                if PurePosixPath(p).name.lower() in ('license','license.txt','license.md','copying'):raise Restricted('Giấy phép không đọc được: '+p)
                continue
            if p.lower().endswith('.md') or PurePosixPath(p).name.lower() in ('license','license.txt','license.md','copying','notice','notice.txt','notice.md'):
                if text_total+f.file_size>MAX_TOTAL:raise ValueError('Tài liệu archive vượt giới hạn đọc')
                b=z.read(f)
                try:b.decode('utf-8')
                except UnicodeError:
                    if PurePosixPath(p).name.lower() in ('license','license.txt','license.md','copying'):raise Restricted('Giấy phép không đọc được: '+p)
                    continue
                docs[p]=b;text_total+=len(b)
        comment=z.comment.decode('ascii',errors='ignore').strip().lower()
        return docs,comment if COMMIT.fullmatch(comment) else None

def folder_docs(folder):
    folder=Path(folder).resolve();docs={};total=0;count=0
    for root,dirs,files in os.walk(folder,followlinks=False):
        dirs[:]=[x for x in dirs if x not in ('.git','node_modules','.venv') and not (Path(root)/x).is_symlink() and folder in (Path(root)/x).resolve().parents]
        for name in files:
            count+=1
            if count>12000:raise ValueError('Thư mục quá nhiều file')
            p=Path(root)/name;rel=p.relative_to(folder).as_posix()
            if p.is_symlink() or not p.is_file() or folder not in p.resolve().parents or not safe_path(rel):continue
            if not (rel.lower().endswith('.md') or name.lower() in ('license','license.txt','copying','notice','notice.txt')):continue
            if not 0<p.stat().st_size<=MAX_DOC:
                if name.lower() in ('license','license.txt','license.md','copying'):raise Restricted('Giấy phép không đọc được: '+rel)
                continue
            b=p.read_bytes();total+=len(b)
            if total>MAX_TOTAL:raise ValueError('Thư mục quá nhiều tài liệu')
            try:b.decode('utf-8')
            except UnicodeError:
                if name.lower() in ('license','license.txt','license.md','copying'):raise Restricted('Giấy phép không đọc được: '+rel)
                continue
            if any(k.casefold()==rel.casefold() for k in docs):raise ValueError('Thư mục trùng đường dẫn')
            docs[rel]=b
    return docs,None

def select_docs(item,docs,verified_license=None):
    licenses=[p for p in docs if '/' not in p and p.lower() in ('license','license.txt','license.md','copying')]
    if len(licenses)!=1:raise Restricted('Cần đúng một giấy phép gốc rõ ràng')
    lic=docs[licenses[0]];spdx=license_id(lic) or verified_license
    if spdx not in old.LICENSES:raise Restricted('Chưa xác minh được giấy phép cho phép sử dụng nguyên văn')
    # Nested license may override root: never assume its scope is covered.
    nested={p.rsplit('/',1)[0] for p in docs if '/' in p and PurePosixPath(p).name.lower() in ('license','license.md','license.txt','copying')}
    if 'NOTICE' in docs:notice=docs['NOTICE']
    else:notice=next((docs[p] for p in ('NOTICE.txt','NOTICE.md','notice','notice.txt','notice.md') if p in docs),None)
    result={'LICENSE.txt':lic};total=len(lic)
    if notice:result['NOTICE.txt']=notice;total+=len(notice)
    # Storage is deliberately independent from retrieval. Keep all eligible text,
    # including unlinked documents, rather than a BFS limited to 32 files.
    missing=[]
    for p,b in sorted(docs.items()):
        if p in licenses or not p.lower().endswith('.md'):continue
        if not safe_path(p) or any(p.startswith(x+'/') for x in nested):missing.append(p);continue
        if not b or len(b)>MAX_DOC:missing.append(p);continue
        if total+len(b)>MAX_TOTAL:raise ValueError('Kho tài liệu vượt giới hạn an toàn; không ghi đè cache cũ')
        result[p]=b;total+=len(b)
    if not any(p.lower().endswith('.md') for p in result):raise ValueError('Không có Skill Markdown phù hợp')
    return spdx,result,missing

def load_version(cache,repo,manual=False):
    p=parent(cache,repo);pointer=p/('manual.txt' if manual else 'current.txt')
    try:
        key=pointer.read_text(encoding='ascii').strip()
        if not (re.fullmatch(r'local-[0-9a-f]{64}',key) if manual else COMMIT.fullmatch(key)):return None,{}
        root=p/key
        if root.is_symlink() or p.resolve() not in root.resolve().parents:return None,{}
        meta=read(root/'SOURCE.json',{});expected='USER_SUPPLIED' if manual else 'ORIGINAL_FETCHED'
        if meta.get('repo')!=repo or meta.get('license') not in old.LICENSES or (not manual and meta.get('commit')!=key) or (manual and (meta.get('status')!=expected or meta.get('local_id')!=key)):return None,{}
        files={};total=0
        for name,h in meta['files'].items():
            if not safe_path(name) or not name.lower().endswith(('.md','.txt')):return None,{}
            f=root/name
            if not f.is_file() or f.is_symlink() or root.resolve() not in f.resolve().parents or f.stat().st_size>MAX_DOC:return None,{}
            b=f.read_bytes();total+=len(b)
            if sha(b)!=h or total>MAX_TOTAL:return None,{}
            b.decode('utf-8');files[name]=b
        if 'LICENSE.txt' not in files or not any(n.lower().endswith('.md') for n in files):return None,{}
        return dict(meta,status=expected),files
    except (OSError,ValueError,TypeError,KeyError):return None,{}

def install(cache,item,docs,commit,method,verified_license=None,archive_sha=None,manual=False):
    spdx,selected,missing=select_docs(item,docs,verified_license);repo=item['repo'];p=parent(cache,repo);p.mkdir(parents=True,exist_ok=True)
    hashes={n:sha(b) for n,b in selected.items()};local_id='local-'+sha(json.dumps(hashes,sort_keys=True).encode())
    key=local_id if manual else commit
    if not manual and not COMMIT.fullmatch(commit or ''):raise ValueError('Không xác minh được commit')
    root=p/key
    if root.is_symlink():raise ValueError('Cache symlink bị từ chối')
    meta={'repo':repo,'source_url':item['url'],'commit':None if manual else commit,'claimed_commit':commit if manual else None,'local_id':local_id if manual else None,'license':spdx,'files':hashes,'status':'USER_SUPPLIED' if manual else 'ORIGINAL_FETCHED','retrieved_at':stamp(),'method':method,'archive_sha256':archive_sha,'missing_paths':missing,'roles':item['roles'],'library_schema':LIBRARY_SCHEMA,'eligible_markdown':sum(n.lower().endswith('.md') for n in selected)}
    # An existing original version remains usable until atomic pointer replacement.
    # For same commit, merge only previously verified bytes (immutable commit).
    current,prior=load_version(cache,repo)
    if not manual and current and current.get('commit')==commit:
        for n,b in prior.items():
            if n in selected and selected[n]!=b:raise ValueError('Nội dung cùng commit khác cache; giữ bản cũ')
            if n not in selected and n not in missing:
                if sum(map(len,selected.values()))+len(b)>MAX_TOTAL:raise ValueError('Merge vượt giới hạn; giữ cache cũ')
                selected[n]=b
        meta['files']={n:sha(b) for n,b in selected.items()}
    for n,b in selected.items():
        target=root/n
        if target.is_symlink() or root.resolve() not in target.resolve().parents:raise ValueError('Cache path không an toàn')
        if not target.is_file() or target.read_bytes()!=b:old.atomic_bytes(target,b)
    from .skill_intelligence import index_document
    for n,b in selected.items():
        if n.lower().endswith('.md'):index_document(cache,b)
    meta['eligible_markdown']=sum(n.lower().endswith('.md') for n in selected)
    write(root/'SOURCE.json',meta);old.atomic_bytes(p/('manual.txt' if manual else 'current.txt'),key.encode('ascii'))
    return meta

def import_local(cache,repo,path):
    cache=Path(cache);cache.mkdir(parents=True,exist_ok=True);item=item_for(cache,repo);p=Path(path)
    with FileLock(str(cache/'library.lock'),timeout=0):
        if p.is_dir():docs,claim=folder_docs(p);digest=None
        else:
            docs,claim=archive_docs(p);h=hashlib.sha256()
            with p.open('rb') as f:
                for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
            digest=h.hexdigest()
        existing,previous=load_version(cache,item['repo']);verified=None
        if existing and previous.get('LICENSE.txt') in [b for n,b in docs.items() if '/' not in n and n.lower() in ('license','license.txt','license.md','copying')]:verified=existing['license']
        meta=install(cache,item,docs,claim,'LOCAL_FOLDER' if p.is_dir() else 'LOCAL_ZIP',verified_license=verified,archive_sha=digest,manual=True)
        write(parent(cache,item['repo'])/'last_import.json',meta);return meta

def active_version(cache,repo):
    original,docs=load_version(cache,repo)
    manual,local_docs=load_version(cache,repo,manual=True)
    if manual and (not original or (manual.get('library_schema')==LIBRARY_SCHEMA and len(local_docs)>len(docs))):
        return manual,local_docs,bool(original),True
    return original,docs,bool(original),bool(manual)

def cache_data(cache,include_text=True):
    result={};rows=[]
    for item in items(cache):
        repo=item['repo'];p=parent(cache,repo);meta,files,original_available,manual_available=active_version(cache,repo)
        last=read(p/'last_sync.json',{});row=meta or {'repo':repo,'source_url':item['url'],'status':last.get('status','LINK_ONLY'),'reason':last.get('reason','')}
        row=dict(row,manual_available=manual_available,original_available=original_available,roles=item['roles'],last_sync_status=last.get('status'),last_sync_reason=last.get('reason'),retry_at=last.get('retry_at'),last_checked=last.get('checked_at'))
        rows.append(row)
        if include_text:
            for n,b in files.items():result['github_skills/'+repo.replace('/','__')+'/'+n]=b
    result['context/github_sources.json']=rows;return result

def retry_at(response):
    headers=response.headers;delay=headers.get('Retry-After');reset=headers.get('X-RateLimit-Reset');t=now();dates=[]
    if delay:
        try:dates.append(t+max(60,int(delay)))
        except ValueError:
            from email.utils import parsedate_to_datetime
            try:dates.append(max(t+60,parsedate_to_datetime(delay).timestamp()))
            except (ValueError,TypeError,OverflowError):pass
    try:dates.append(max(t+60,float(reset)))
    except (ValueError,TypeError):pass
    return max(dates)+5 if dates else t+900

def get(session,url,*,api=False,limit=MAX_ARCHIVE,token=None):
    # Fixed HTTPS host, no redirects; never send token to archive/raw domains.
    headers={'User-Agent':'HungPV-Movie-Studio-P325','Accept':'application/vnd.github+json' if api else '*/*'}
    if api and token:headers['Authorization']='Bearer '+token
    with session.get(url,timeout=(8,20),stream=True,allow_redirects=False,headers=headers) as r:
        if r.status_code in (403,429):raise Deferred(retry_at(r),'GitHub rate limit; chờ reset')
        if r.status_code!=200:raise RemoteError(r.status_code)
        chunks=[];total=0;started=time.monotonic()
        for b in r.iter_content(65536):
            if time.monotonic()-started>90:raise requests.Timeout('archive transfer deadline')
            total+=len(b)
            if total>limit:raise ArchiveLimit('Phản hồi vượt giới hạn')
            chunks.append(b)
        return b''.join(chunks)

def resolve_head(session,repo,token=None):
    # Git smart HTTP metadata only; no clone, hooks, checkout or credential prompt.
    exe=shutil.which('git')
    if exe:
        try:
            with tempfile.TemporaryDirectory(prefix='skill_git_') as td:
                env={k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
                env.update(GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull,GIT_TERMINAL_PROMPT='0',GIT_ASKPASS='',GIT_CONFIG_COUNT='0')
                result=subprocess.run([exe,'-c','credential.helper=','-c','http.followRedirects=false','-c','protocol.file.allow=never','ls-remote','https://github.com/'+repo+'.git','HEAD'],cwd=td,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=20,check=True)
                commit=result.stdout.decode('ascii').split()[0]
                if COMMIT.fullmatch(commit):return commit
        except (OSError,ValueError,IndexError,subprocess.SubprocessError):pass
    return json.loads(get(session,'https://api.github.com/repos/'+repo+'/commits/HEAD',api=True,limit=2*1024*1024,token=token))['sha']

def selective_fetch(session,item,token=None,commit=None):
    from urllib.parse import quote
    repo=repo_name(item['repo']);api='https://api.github.com/repos/'+repo
    commit=commit or resolve_head(session,repo,token)
    if not COMMIT.fullmatch(commit or ''):raise ValueError('Commit không hợp lệ')
    tree=json.loads(get(session,api+'/git/trees/'+commit+'?recursive=1',api=True,limit=8*1024*1024,token=token))
    if tree.get('truncated') or not isinstance(tree.get('tree'),list) or len(tree['tree'])>MAX_FILES:raise ArchiveLimit('Cây repository quá lớn hoặc không đầy đủ; giữ cache cũ')
    nodes={};seen=set()
    license_names={'license','license.txt','license.md','copying','notice','notice.txt','notice.md'}
    for entry in tree['tree']:
        p=entry.get('path','')
        if not isinstance(p,str):raise ValueError('Tree path không hợp lệ')
        if not safe_path(p):
            if PurePosixPath(p).name.lower() in ('license','license.txt','license.md','copying'):raise Restricted('Đường dẫn giấy phép không an toàn')
            continue
        if p.casefold() in seen:raise ValueError('Tree trùng đường dẫn')
        seen.add(p.casefold())
        if entry.get('type')!='blob' or entry.get('mode') not in ('100644','100755'):continue
        if p.lower().endswith('.md') or PurePosixPath(p).name.lower() in license_names:nodes[p]=entry
    roots=[p for p in nodes if '/' not in p and p.lower() in ('license','license.txt','license.md','copying')]
    if len(roots)!=1:raise Restricted('Không có giấy phép gốc rõ ràng')
    def blob(p):
        entry=nodes[p];size=entry.get('size');digest=entry.get('sha')
        if type(size) is not int or not 0<size<=MAX_DOC or not COMMIT.fullmatch(digest or ''):raise ArchiveLimit('Tài liệu vượt giới hạn hoặc thiếu Git blob hash: '+p)
        raw=get(session,'https://raw.githubusercontent.com/'+repo+'/'+commit+'/'+quote(p,safe='/'),limit=MAX_DOC)
        if len(raw)!=size or hashlib.sha1(b'blob '+str(size).encode()+b'\x00'+raw).hexdigest()!=digest:raise ValueError('Git blob hash mismatch: '+p)
        raw.decode('utf-8');return raw
    docs={roots[0]:blob(roots[0])};lic=docs[roots[0]];spdx=license_id(lic)
    if not spdx:
        import base64
        try:data=json.loads(get(session,api+'/license?ref='+commit,api=True,limit=512000,token=token))
        except RemoteError as exc:
            if exc.status==404:raise Restricted('GitHub không xác nhận giấy phép') from None
            raise
        spdx=(data.get('license') or {}).get('spdx_id')
        if spdx not in old.LICENSES or base64.b64decode(data.get('content',''))!=lic:raise Restricted('Giấy phép API không khớp')
    total=len(lic)
    for p in sorted(nodes):
        if p in docs:continue
        size=nodes[p].get('size',0)
        if not size or size>MAX_DOC:
            # Never ignore a nested license just because it is too large.
            if PurePosixPath(p).name.lower() in license_names:raise Restricted('Giấy phép lồng không đọc được: '+p)
            continue
        if total+size>MAX_TOTAL:raise ArchiveLimit('Vượt ngân sách tải văn bản; giữ cache cũ')
        try:b=blob(p)
        except UnicodeError:
            if PurePosixPath(p).name.lower() in license_names:raise Restricted('Giấy phép lồng không đọc được: '+p)
            continue
        docs[p]=b;total+=len(b)
    return docs,commit,'GITHUB_SELECTIVE_BLOB_VERIFIED',spdx,None

def fetch(session,item,token=None):
    try:return _fetch_archive(session,item,token)
    except ArchiveLimit:return selective_fetch(session,item,token)

def _fetch_archive(session,item,token=None):
    repo=repo_name(item['repo']);archive='https://codeload.github.com/'+repo+'/zip/'
    api='https://api.github.com/repos/'+repo
    try:raw=get(session,archive+'HEAD');docs,commit=archive_docs(raw);method='GITHUB_ARCHIVE_HEAD'
    except RemoteError as exc:
        if exc.status not in (404,422):raise
        # Resolve exact commit with one API call. No per-document request storm.
        commit=resolve_head(session,repo,token)
        if not COMMIT.fullmatch(commit):raise ValueError('Commit không hợp lệ')
        raw=get(session,archive+commit);docs,claim=archive_docs(raw)
        if claim and claim!=commit:raise ValueError('Archive commit mismatch')
        method='GITHUB_ARCHIVE_PINNED'
    if not commit:
        # HEAD zip without immutable identity: resolve then download exact commit, never guess.
        commit=resolve_head(session,repo,token)
        if not COMMIT.fullmatch(commit):raise ValueError('Commit không hợp lệ')
        raw=get(session,archive+commit);docs,claim=archive_docs(raw)
        if claim and claim!=commit:raise ValueError('Archive commit mismatch')
        method='GITHUB_ARCHIVE_PINNED'
    license_paths=[p for p in docs if '/' not in p and p.lower() in ('license','license.txt','license.md','copying')]
    if len(license_paths)!=1:raise Restricted('Không có giấy phép gốc rõ ràng')
    lic=docs[license_paths[0]];spdx=license_id(lic)
    if not spdx:
        import base64
        try:data=json.loads(get(session,api+'/license?ref='+commit,api=True,limit=512000,token=token))
        except RemoteError as exc:
            if exc.status==404:raise Restricted('GitHub không xác nhận giấy phép') from None
            raise
        spdx=(data.get('license') or {}).get('spdx_id')
        if spdx not in old.LICENSES or base64.b64decode(data.get('content',''))!=lic:raise Restricted('Giấy phép API không khớp archive hoặc không được phép')
    return docs,commit,method,spdx,sha(raw)

def state(cache):return read(Path(cache)/'download_queue.json',{'enabled':False,'pending':[],'attempts':{},'due':0,'refresh':False})
def due(cache):
    s=state(cache);return bool(s.get('enabled') and s.get('pending') and now()>=s.get('due',0))
def start(cache,refresh=False,expand=False):
    cache=Path(cache);cache.mkdir(parents=True,exist_ok=True);s=state(cache)
    if s.get('pending') and not refresh:
        if not s.get('enabled') and s['pending'] and s.get('attempts',{}).get(s['pending'][0],0)>=MAX_TRIES:s['attempts'][s['pending'][0]]=0
        s['enabled']=True # respect global cooldown and original refresh intent
    else:
        s={'enabled':True,'pending':[x['repo'] for x in items(cache)],'attempts':{},'due':max(now(),s.get('due',0)),'refresh':bool(refresh),'expand':bool(expand)}
    write(cache/'download_queue.json',s);return s

def enqueue(cache,repo):
    """Add newly registered source without resetting an existing queue/cooldown."""
    cache=Path(cache);cache.mkdir(parents=True,exist_ok=True);repo=item_for(cache,repo)['repo']
    s=state(cache);pending=s.setdefault('pending',[])
    if repo not in pending:pending.append(repo)
    s['enabled']=True;s['expand']=True;s['due']=max(now(),s.get('due',0));s.setdefault('refresh',False)
    write(cache/'download_queue.json',s);return s

def pause(cache):
    s=state(cache);s['enabled']=False;write(Path(cache)/'download_queue.json',s)

def run(cache,progress=None,stop=None,session=None,token=None):
    cache=Path(cache);cache.mkdir(parents=True,exist_ok=True)
    with FileLock(str(cache/'library.lock'),timeout=0):
        s=state(cache);p=cache/'download_queue.json'
        if not due(cache):return s
        own=session is None;session=session or requests.Session();token=token or os.environ.get('HUNGPV_GITHUB_TOKEN') or None
        total=len(s['pending']);processed=0
        try:
            while s['pending']:
                if stop and stop():s['enabled']=False;break
                repo=s['pending'][0];item=item_for(cache,repo);meta,_=load_version(cache,repo)
                if progress:progress('Skill Library · '+repo,processed,total,'Kiểm tra cache / tải archive')
                row={'repo':repo,'checked_at':stamp()};advance=True
                if meta and not s['refresh'] and (not s.get('expand') or meta.get('library_schema')==LIBRARY_SCHEMA):row.update(status='CACHE_VALID',reason='Giữ nguyên cache đúng SHA-256')
                else:
                    try:
                        docs,commit,method,lic,digest=fetch(session,item,token)
                        row.update(install(cache,item,docs,commit,method,lic,digest))
                    except Deferred as exc:
                        attempt=s['attempts'].get(repo,0)+1;s['attempts'][repo]=attempt
                        row.update(status='RATE_LIMIT_WAIT',reason=str(exc),retry_at=exc.until);s['due']=exc.until;advance=False
                        if attempt>=MAX_TRIES:
                            row['status']='RATE_LIMIT_PAUSED';s['enabled']=False
                    except Restricted as exc:row.update(status='LICENSE_RESTRICTED',reason=str(exc))
                    except (requests.RequestException,RemoteError,ValueError,OSError,zipfile.BadZipFile,KeyError,TypeError) as exc:
                        # Do not log credentials, response bodies or exception URLs.
                        attempt=s['attempts'].get(repo,0)+1;s['attempts'][repo]=attempt
                        transient=isinstance(exc,requests.RequestException) or isinstance(exc,RemoteError) and exc.status>=500
                        reason=str(exc) if isinstance(exc,(RemoteError,ValueError)) and not isinstance(exc,requests.RequestException) else type(exc).__name__
                        if transient and attempt<MAX_TRIES:
                            s['pending'].append(s['pending'].pop(0));s['due']=now()+min(900,60*2**(attempt-1));advance=False;row.update(status='RETRY_WAIT',reason=reason[:200],retry_at=s['due'])
                        else:row.update(status='UNAVAILABLE',reason=reason[:200])
                write(parent(cache,repo)/'last_sync.json',row)
                if advance:s['pending'].pop(0);processed+=1
                write(p,s)
                if not advance:break
            if not s['pending']:s.update(enabled=False,due=0,refresh=False)
            if stop and stop():s['enabled']=False
            write(p,s);return s
        finally:
            if own:session.close()
