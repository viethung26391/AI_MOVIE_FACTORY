import io,json,zipfile,stat,hashlib,os
from pathlib import Path
import pytest
from app import skill_downloader as lib, hf16_skill_pro as skill, hf16_p323 as core

MIT=b'''MIT License
Copyright (c) 2026 Synthetic test fixture
Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:
The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.
THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
'''
REPO='zenstory-ai/drama-skills'; COMMIT='a'*40

def archive(commit=COMMIT,extra=None,license=MIT):
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w') as z:
        if commit:z.comment=commit.encode()
        docs={'root/LICENSE':license,'root/SKILL.md':b'Synthetic craft fixture only. [ref](references/a.md)','root/references/a.md':b'Fixture dramatic reaction technique.','root/skill.py':b'raise Exception("never execute")'}
        docs.update(extra or {})
        for p,raw in docs.items():z.writestr(p,raw)
    return b.getvalue()

class Response:
    def __init__(self,b=b'',status=200,headers=None):self.b=b;self.status_code=status;self.headers=headers or {}
    def __enter__(self):return self
    def __exit__(self,*a):pass
    def iter_content(self,n):yield self.b
class Session:
    def __init__(self,res):self.res=list(res);self.calls=[]
    def get(self,url,**kw):self.calls.append((url,kw));return self.res.pop(0)
    def close(self):pass

@pytest.fixture
def single(monkeypatch):
    item=lib.item_for(Path('/nonexistent'),REPO);monkeypatch.setattr(lib.old,'registry',lambda pro=False:[item]);return item

def test_archive_first_and_capsule(tmp_path,single):
    cache=tmp_path/'github_skills';session=Session([Response(archive())]);lib.start(cache);out=lib.run(cache,session=session,token='SECRET_FIXTURE');assert not out['pending'];assert len(session.calls)==1;url,args=session.calls[0];assert url.endswith('/zip/HEAD');assert 'Authorization' not in args['headers'];assert args['allow_redirects'] is False
    meta,docs=lib.load_version(cache,REPO);assert meta['commit']==COMMIT and meta['status']=='ORIGINAL_FETCHED';assert 'references/a.md' in docs and 'skill.py' not in docs
    c=skill.capsule('SCREENPLAY',tmp_path);assert any(x['text']==docs['references/a.md'].decode() for x in c['references']);receipt=core.skill_receipt(c,json.dumps(c,sort_keys=True,ensure_ascii=False,separators=(',',':')));assert any(r['status']=='ORIGINAL_INJECTED' for r in receipt['references']);assert b'SECRET_FIXTURE' not in (cache/'download_queue.json').read_bytes()
    lib.start(cache);s=Session([]);lib.run(cache,session=s);assert not s.calls and lib.load_version(cache,REPO)[0]['commit']==COMMIT

def test_legacy_cache_preserved(tmp_path,single):
    p=lib.parent(tmp_path,REPO);root=p/COMMIT;root.mkdir(parents=True);(p/'current.txt').write_text(COMMIT);docs={'LICENSE.txt':MIT,**{f'SKILL{i}.md':b'Original synthetic fixture' for i in range(23)}}
    for n,b in docs.items():(root/n).write_bytes(b)
    meta={'repo':REPO,'commit':COMMIT,'license':'MIT','files':{n:lib.sha(b) for n,b in docs.items()},'status':'ORIGINAL_FETCHED'};lib.write(root/'SOURCE.json',meta);before={p:p.read_bytes() for p in root.iterdir()};lib.start(tmp_path);lib.run(tmp_path,session=Session([]));assert before=={p:p.read_bytes() for p in root.iterdir()};assert len(lib.load_version(tmp_path,REPO)[1])==24

def test_rate_limit_stops_and_resumes(tmp_path,single,monkeypatch):
    extra=dict(single,repo='other/repo',url='https://github.com/other/repo');monkeypatch.setattr(lib.old,'registry',lambda pro=False:[single,extra]);clock=[1000.];monkeypatch.setattr(lib,'now',lambda:clock[0]);lib.start(tmp_path);s=Session([Response(status=403,headers={'X-RateLimit-Remaining':'0','X-RateLimit-Reset':'4600'})]);out=lib.run(tmp_path,session=s);assert len(s.calls)==1 and out['pending']==[REPO,'other/repo'];assert out['due']==4605;assert not lib.due(tmp_path);lib.start(tmp_path);assert not lib.due(tmp_path);clock[0]=4606;assert lib.due(tmp_path);lib.run(tmp_path,session=Session([Response(archive()),Response(archive())]));assert not lib.state(tmp_path)['pending']

def test_rate_retry_bounded(tmp_path,single,monkeypatch):
    clock=[1000.];monkeypatch.setattr(lib,'now',lambda:clock[0]);lib.start(tmp_path)
    for i in range(lib.MAX_TRIES):
        out=lib.run(tmp_path,session=Session([Response(status=429,headers={'Retry-After':'60'})]));clock[0]=out['due']+1
    assert not out['enabled'] and out['pending']==[REPO];lib.start(tmp_path);assert lib.due(tmp_path)

def test_manual_import_separate_provenance(tmp_path,single):
    cache=tmp_path/'github_skills';path=tmp_path/'repo.zip';path.write_bytes(archive());m=lib.import_local(cache,REPO,path);assert m['commit'] is None and m['claimed_commit']==COMMIT and m['status']=='USER_SUPPLIED'
    c=skill.capsule('SCREENPLAY',tmp_path);refs=[x for x in c['references'] if x.get('source')==REPO];assert refs and all(x['status']=='USER_SUPPLIED_TEXT' for x in refs);assert all(x['commit'] is None for x in refs)
    p=lib.parent(cache,REPO);assert not (p/'current.txt').exists();lib.start(cache);lib.run(cache,session=Session([Response(archive())]));assert lib.load_version(cache,REPO)[0]['status']=='ORIGINAL_FETCHED';assert (p/'manual.txt').is_file()

def test_folder_custom_registry(tmp_path,single):
    cache=tmp_path/'github_skills';repo=lib.add_repo(cache,'https://github.com/example/custom',['screenplay']);folder=tmp_path/'source';folder.mkdir();(folder/'LICENSE').write_bytes(MIT);(folder/'SKILL.md').write_bytes(b'Synthetic folder document');(folder/'script.py').write_bytes(b'no execution');m=lib.import_local(cache,repo,folder);assert m['method']=='LOCAL_FOLDER';assert any(x.get('source')==repo and x.get('text')=='Synthetic folder document' for x in skill.capsule('SCREENPLAY',tmp_path)['references']);assert not any(x.get('source')==repo for x in skill.capsule('SHOT_DIRECTION',tmp_path)['references'])

def raw_unsafe_archive(bad):
    # Write a valid placeholder, then replace the equal-length name bytes in
    # BOTH local and central headers. ZipInfo.writestr normalizes backslashes
    # on Windows and truncates NUL, so passing bad directly is not a fixture.
    safe = b'root/evil.md'
    if bad in ('root\\evil.md', 'root/evil\x00md'):
        raw = archive(extra={safe.decode(): b'bad'})
        encoded = bad.encode('ascii')
        assert len(encoded) == len(safe) and raw.count(safe) == 2
        raw = raw.replace(safe, encoded)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            assert any(f.orig_filename == bad for f in z.infolist())
        return raw
    return archive(extra={bad:b'bad'})

@pytest.mark.parametrize('bad',['../outside.md','root/../../outside.md','/absolute.md','root\\evil.md','root/skill.md','root/C:/evil.md','root/evil\x00md'])
def test_archive_unsafe_path(bad):
    with pytest.raises(ValueError):lib.archive_docs(raw_unsafe_archive(bad))


def test_windows_normalized_archive_path_rejected(monkeypatch):
    # Explicit Windows-style reader simulation, including orig_filename
    # retained by CPython. On Windows itself the real reader also normalizes.
    raw=raw_unsafe_archive('root\\evil.md')
    valid=archive()
    original_init=zipfile.ZipInfo.__init__
    def windows_init(self,*args,**kwargs):
        original_init(self,*args,**kwargs)
        self.filename=self.filename.replace('\\','/')
    monkeypatch.setattr(zipfile.ZipInfo,'__init__',windows_init)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        info=next(f for f in z.infolist() if f.orig_filename=='root\\evil.md')
        assert info.filename=='root/evil.md'
    with pytest.raises(ValueError,match='Archive path'):
        lib.archive_docs(raw)
    docs,commit=lib.archive_docs(valid)
    assert 'SKILL.md' in docs and commit==COMMIT

def test_symlink_rejected():
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w') as z:
        i=zipfile.ZipInfo('root/SKILL.md');i.create_system=3;i.external_attr=(stat.S_IFLNK|0o777)<<16;z.writestr(i,'../secret')
    with pytest.raises(ValueError):lib.archive_docs(b.getvalue())

def test_license_restricted(tmp_path,single):
    path=tmp_path/'bad.zip';path.write_bytes(archive(license=b'MIT but all rights reserved'));with_raised=False
    with pytest.raises(lib.Restricted):lib.import_local(tmp_path,REPO,path)
    assert not lib.load_version(tmp_path,REPO,manual=True)[0]

def test_api_fallback_pinned_and_token(tmp_path,single,monkeypatch):
    monkeypatch.setattr(lib.shutil,'which',lambda _:None);s=Session([Response(archive(commit=None)),Response(json.dumps({'sha':COMMIT}).encode()),Response(archive())]);lib.start(tmp_path);lib.run(tmp_path,session=s,token='FAKE');assert len(s.calls)==3;assert 'Authorization' not in s.calls[0][1]['headers'];assert s.calls[1][1]['headers']['Authorization']=='Bearer FAKE';assert 'Authorization' not in s.calls[2][1]['headers'];assert lib.load_version(tmp_path,REPO)[0]['method']=='GITHUB_ARCHIVE_PINNED'

def test_refresh_failure_keeps_cache(tmp_path,single):
    lib.start(tmp_path);lib.run(tmp_path,session=Session([Response(archive())]));first=lib.load_version(tmp_path,REPO);lib.start(tmp_path,True);lib.run(tmp_path,session=Session([Response(status=403)]));assert lib.load_version(tmp_path,REPO)==first

def test_tamper_invalidates_cache(tmp_path,single):
    lib.start(tmp_path);lib.run(tmp_path,session=Session([Response(archive())]));(lib.parent(tmp_path,REPO)/COMMIT/'SKILL.md').write_bytes(b'changed');assert not lib.load_version(tmp_path,REPO)[0]

def test_pause_reopen(tmp_path,single):
    lib.start(tmp_path);lib.run(tmp_path,session=Session([]),stop=lambda:True);assert not lib.due(tmp_path);assert lib.state(tmp_path)['pending']==[REPO];lib.start(tmp_path);assert lib.due(tmp_path)

def test_invalid_url(tmp_path):
    for bad in ['https://evil.invalid/a/b','https://github.com/a/b?x=1','../repo','owner/..','https://github.com/a/b/extra']:
        with pytest.raises(ValueError):lib.add_repo(tmp_path,bad,['screenplay'])

def test_gui_real_widgets_offscreen(tmp_path,monkeypatch):
    os.environ.setdefault('QT_QPA_PLATFORM','offscreen');pytest.importorskip('PySide6');from PySide6.QtWidgets import QApplication,QWidget
    from app.skill_library_ui import SkillLibrary
    app=QApplication.instance() or QApplication([])
    class Fake(QWidget):
        github_sync_busy=False
        def safe(self,fn):return fn()
        def skill_resume_tick(self):pass
    fake=Fake();panel=SkillLibrary(fake,tmp_path);assert panel.table.rowCount()==len(lib.items(tmp_path));panel.start(False);assert lib.state(tmp_path)['enabled'];panel.pause();assert not lib.state(tmp_path)['enabled'];panel.close();fake.close()

def test_network_retry_then_resume(tmp_path,single,monkeypatch):
    clock=[1000.];monkeypatch.setattr(lib,'now',lambda:clock[0]);lib.start(tmp_path)
    class Offline:
        def get(self,*a,**kw):raise lib.requests.ConnectionError('test secret should not appear')
    result=lib.run(tmp_path,session=Offline());assert result['due']==1060 and result['pending']==[REPO];last=lib.read(lib.parent(tmp_path,REPO)/'last_sync.json',{});assert last['status']=='RETRY_WAIT' and 'secret' not in last['reason'];clock[0]=1061;lib.run(tmp_path,session=Session([Response(archive())]));assert not lib.state(tmp_path)['pending']

def test_api_license_exact_match(tmp_path,single):
    import base64
    raw=b'Synthetic BSD fixture for mocked GitHub license receipt only.';info={'license':{'spdx_id':'BSD-3-Clause'},'content':base64.b64encode(raw).decode()};s=Session([Response(archive(license=raw)),Response(json.dumps(info).encode())]);lib.start(tmp_path);lib.run(tmp_path,session=s);assert lib.load_version(tmp_path,REPO)[0]['license']=='BSD-3-Clause';assert s.calls[1][0].endswith('/license?ref='+COMMIT)
    lib.start(tmp_path,True);info['content']=base64.b64encode(b'mismatch').decode();lib.run(tmp_path,session=Session([Response(archive(license=raw)),Response(json.dumps(info).encode())]));assert lib.load_version(tmp_path,REPO)[0]['license']=='BSD-3-Clause';assert lib.read(lib.parent(tmp_path,REPO)/'last_sync.json',{})['status']=='LICENSE_RESTRICTED'

def test_retry_headers_both_honored(monkeypatch):
    monkeypatch.setattr(lib,'now',lambda:1000.);assert lib.retry_at(Response(status=429,headers={'Retry-After':'60','X-RateLimit-Reset':'4600'}))==4605
