import base64,hashlib,json,shutil,subprocess
from pathlib import Path
from types import SimpleNamespace
import pytest
from app import hf15_auto as a,hf15_render as f,hf12_director as d
from app.media import file_sha256

class FakeMuse:
    def __init__(self):
        self.posts=[];self.jobs={};self.base='http://127.0.0.1:18610';self.session=self
    def get(self,*args,**kwargs):return self
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def raise_for_status(self):pass
    def iter_content(self,*args):yield b'{}'
    def _request(self,method,path,**kw):
        if path.endswith('capabilities'):return {'protocol':a.VERSION,'collector':'FIX02'}
        if method=='POST':
            req=kw['json'];raw=base64.b64decode(req['data_b64']);assert hashlib.sha256(raw).hexdigest()==req['sha256'];self.posts.append(raw);self.jobs[req['id']]={'id':req['id'],'input_sha256':req['sha256'],'mode':req['mode'],'state':'COMPLETED','text':'{}','artifacts':[{'name':'report.json','bytes':2,'sha256':hashlib.sha256(b'{}').hexdigest(),'mime':'application/json'}]};return self.jobs[req['id']]
        return self.jobs[path.rsplit('/',1)[1]]

def test_real_bytes_and_receipt_recovery(tmp_path):
    path=tmp_path/'a.mp4';path.write_bytes(b'fake mp4 bytes');c=FakeMuse();m=a.MuseTransport(c,'P/E');m.check();assert m.run(path,'analyze','ANALYSIS',tmp_path/'jobs')[0]=='{}';assert m.run(path,'analyze','ANALYSIS',tmp_path/'jobs')[0]=='{}';assert c.posts==[path.read_bytes()]
    path.write_bytes(b'changed');m.run(path,'analyze','ANALYSIS',tmp_path/'jobs');assert len(c.posts)==2

def test_report_wrong_hash_and_timecode():
    sh={'shot_id':'S','sha256':'a'*64,'duration_ms':1000};r={'shot_id':'S','sha256':'a'*64,'visual_status':'PASS','speech_status':'VERIFIED','observations':[{'start_ms':0,'end_ms':1000,'observation':'wallet','confidence':'high'}]}
    assert a.validate_shot(sh,r)[0]['sha256']==sh['sha256']
    with pytest.raises(ValueError):a.validate_shot(sh,dict(r,sha256='b'*64))
    r['observations'][0]['end_ms']=1001
    with pytest.raises(ValueError):a.validate_shot(sh,r)

def test_json_strict():
    assert a.parse_json('```json\n{"a":1}\n```')=={'a':1}
    for v in ('{"a":1,"a":2}','{"a":NaN}','[]','text {}'):
        with pytest.raises(ValueError):a.parse_json(v)

@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),reason='FFmpeg required')
def test_frame_sample_render_variable_duration(tmp_path):
    rows=[]
    for i in range(2):
        p=tmp_path/f'{i}.mp4';subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','testsrc2=size=96x128:rate=24','-f','lavfi','-i',f'sine=frequency={440+i*220}:sample_rate=48000','-t','2','-c:v','libx264','-threads','2','-c:a','aac',str(p)],check=True,timeout=30)
        rows.append({'shot_id':str(i),'scene_id':'SC','sha256':file_sha256(p),'path':str(p),'duration_ms':2000,'locked_dialogue':[],'aligned_dialogue':[],'uncertain_audio':False})
    inv=dict(schema='HF12_EDIT_V1',project_id='P',episode='E',revision=1,target_ms=4000,aspect='9:16',subtitles='NONE',shots=rows);plan=d.director_request(inv)['example'];plan['clips'][0].update(in_ms=125,out_ms=1750);plan['clips'][1].update(in_ms=250,out_ms=1875)
    rec=f.render(SimpleNamespace(path=tmp_path/'studio.db'),inv,plan);assert rec['frame_qc']['actual_frames']==78;assert rec['frame_qc']['audio_samples_before_encoding']==156000;assert rec['accepted_duration_ms']==3250;assert all(file_sha256(s['path'])==s['sha256'] for s in rows)
    with pytest.raises(ValueError):f.prepare(inv,plan,'STRICT')

def test_gpt_text_transport_reuses_job(tmp_path):
    class Client:
        def __init__(self):self.posts=0;self.jid='a'*32;self.body=None
        def catalog(self):return {'api_submissions':True,'paused':False,'gateway_id':'g'},[{'id':'a','connected':True,'models':[['gpt-6-astra','Astra']]}],[]
        def call(self,path,body=None):
            if path=='/health':return {'gateway_id':'g'}
            if path=='/jobs':self.posts+=1;self.body=body;return {'job_id':self.jid}
            if '/by-idem/' in path:return {'id':self.jid}
            return {'id':self.jid,'account':'a','model':'gpt-6-astra','project':'P','kind':'TEXT','state':'COMPLETED','answer':'{"decision":"EDIT"}'}
    c=Client();g=a.GPTTransport(c,'a','gpt-6-astra','high','P',tmp_path);assert g.run('REVIEW',{'x':1},'Review')=={'decision':'EDIT'};assert g.run('REVIEW',{'x':1},'Review')=={'decision':'EDIT'};assert c.posts==1 and c.body['effort']=='high'


def test_numeric_confidence_preserves_original():
    sh={'shot_id':'S','sha256':'a'*64,'duration_ms':1000}
    r={'shot_id':'S','sha256':'a'*64,'visual_status':'REPAIR','speech_status':'UNCERTAIN','observations':[{'start_ms':0,'end_ms':1000,'observation':'wallet','confidence':.99}]}
    assert a.validate_shot(sh,r)[0]['confidence']=='high'
    assert r['observations'][0]['confidence']==.99

def test_diag_excludes_secret_and_content(tmp_path):
    import zipfile
    p=tmp_path/('a'*64+'.json');p.write_text(json.dumps({'id':'a'*64,'state':'UNKNOWN','error':'TIMEOUT','text':'secret text','cookie':'secret cookie','prompt':'secret prompt','account_id':'abc','input_sha256':'b'*64}))
    out=tmp_path/'diag.zip';a.safe_diagnostic(tmp_path,out)
    with zipfile.ZipFile(out) as z:data=z.read('HF15_TASKS.json').decode()
    assert 'secret' not in data and 'TIMEOUT' in data
