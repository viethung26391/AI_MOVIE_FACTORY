"""Offline contract tests. NOT a claim that the upstream browser driver works live."""
import base64
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.providers import MuseClient, ProviderError, _normalize_job, _local_base, verify_response_job
from app.storage import Store

class FakeResponse:
    def __init__(self, value, code=200, content_type='application/json'):
        self.value, self.status_code = value, code
        self.ok, self.is_redirect = 200 <= code < 300, 300 <= code < 400
        self.headers = {'Content-Type': content_type}
    def json(self):return self.value
    def __enter__(self):return self
    def __exit__(self, *a):pass
    def iter_content(self, n):yield b'\x89PNG\r\n' + b'x'*120


def test_base_local_restricts_remote_and_credentials():
    assert _local_base('http://127.0.0.1:18610/v1') == 'http://127.0.0.1:18610'
    for addr in ('https://api.example.com', 'http://192.168.1.1:18610',
                 'http://127.0.0.1:18610@evil.test:80', 'file:///etc/passwd',
                 'http://localhost:18610/bad'):
        with pytest.raises(ProviderError):_local_base(addr)


def test_submit_video_poll_and_id(monkeypatch):
    calls=[]
    def fake_req(self, method, url, **kwargs):
        calls.append((method,url,kwargs))
        if method=='POST':return FakeResponse({'id':'task_001','status':'queued'})
        return FakeResponse({'id':'task_001','status':'succeeded','result':{'url':'/v1/media/test.mp4'}})
    monkeypatch.setattr('requests.Session.request',fake_req)
    m=MuseClient('secret')
    initial=m.video('A quiet sunset',duration=5,size='9:16')
    assert verify_response_job(initial)=='task_001'
    assert initial['status']=='started'
    final=m.job('task_001','video')
    assert final['status']=='completed'
    assert final['result']['assets'][0]['assetId']=='/v1/media/test.mp4'
    assert calls[0][1]=='http://127.0.0.1:18610/v1/videos'
    assert calls[0][2]['json']=={'prompt':'A quiet sunset','duration':5,'size':'9:16'}
    assert calls[1][1]=='http://127.0.0.1:18610/v1/videos/task_001'


def test_image_ref_multipart_not_used(monkeypatch,tmp_path):
    from PIL import Image
    img=tmp_path/'ref.png';Image.new('RGB',(128,128),'red').save(img)
    calls=[]
    def fake_req(self,method,url,**kwargs):
        calls.append((method,url,kwargs))
        return FakeResponse({'id':'task_image','status':'processing'})
    monkeypatch.setattr('requests.Session.request',fake_req)
    result=MuseClient('key').image('Use the reference',references=[img],size='9:16')
    assert result['status']=='started'
    body=calls[0][2]['json']
    assert body['images'][0]['url'].startswith('data:image/png;base64,') and body['model']=='muse-image'
    assert calls[0][1].endswith('/v1/images/tasks')


def test_video_ref_requires_explicit_experimental_optin(monkeypatch,tmp_path):
    from PIL import Image
    img=tmp_path/'ref.png';Image.new('RGB',(128,128),'blue').save(img)
    c=MuseClient('key')
    with pytest.raises(ProviderError,match='xác nhận'):
        c.video('hello',references=[img])
    received=[]
    def req(self,method,url,**kwargs):
        received.append(kwargs['json'])
        return FakeResponse({'id':'task_1','status':'queued'})
    monkeypatch.setattr('requests.Session.request',req)
    c.video('hello',references=[img],allow_unverified_references=True)
    assert received[0]['images'][0]['url'].startswith('data:image/png;base64,')


def test_download_enforces_loopback_media_and_no_redirects(monkeypatch,tmp_path):
    c=MuseClient('key')
    for url in ('https://evil.test/a.mp4','http://127.0.0.1:9999/v1/media/a.mp4',
                'http://127.0.0.1:18610/admin/keys','//bad.test/a.mp4'):
        with pytest.raises(ProviderError):c.download(url,tmp_path/'out.mp4')
    def fake_get(self,url,**kw):
        assert url=='http://127.0.0.1:18610/v1/media/video.mp4'
        assert kw['allow_redirects'] is False
        return FakeResponse(None,content_type='video/mp4')
    monkeypatch.setattr('requests.Session.get',fake_get)
    path=c.download('/v1/media/video.mp4',tmp_path/'out.mp4')
    assert Path(path).is_file()
    assert Path(path).stat().st_size>64


def test_media_less_complete_is_not_marked_completed():
    x=_normalize_job({'id':'task_1','status':'completed'},'video')
    assert x['status']=='UNKNOWN'


def test_existing_non_muse2api_jobs_marked_for_review(tmp_path):
    db=Store(tmp_path/'old.db');p=db.create_project('T','Idea')
    with db.db:
        db.db.execute('INSERT INTO muse_jobs(id,project_id,shot_id,account_email,provider_jobid,kind,status,created_at,updated_at) '
                      'VALUES(?,?,?,?,?,?,?,?,?)',('J_OLD',p,'S01E01_SC001_SH001','old_account','old_abc','video','started','x','x'))
    db.close()
    db=Store(tmp_path/'old.db')
    assert db.one('SELECT status FROM muse_jobs WHERE id=?',('J_OLD',))['status']=='LEGACY_REVIEW'
    db.close()
