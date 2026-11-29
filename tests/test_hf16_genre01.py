import json,sqlite3,zipfile
import pytest
from app import hf16_genres as genre, hf16_skill_pro as skill, skill_intelligence as intel, skill_downloader as lib
from test_hf16_p324 import MIT,COMMIT

@pytest.mark.parametrize('idea,expected',[
 ('Cô gái xuyên không vào cổ trang','PERIOD_FANTASY'),('Một cuộc tình cảm gia đình','DRAMA'),('Thám tử điều tra bí ẩn','MYSTERY'),('Phim hài hước châm biếm','COMEDY'),('Hành động và phiêu lưu','ACTION'),('Kinh dị siêu nhiên','HORROR'),('Khoa học viễn tưởng cyberpunk','SCIFI'),('Phim giáo dục y khoa','EDUCATIONAL'),('TVC quảng cáo sản phẩm','ADVERTISING'),('Music video','MUSIC'),('Một chiếc lá','GENERAL')])
def test_genres(idea,expected):
    p=genre.profile({'idea':idea});assert p['primary']==expected
    assert 'never communicate' in p['policy'];assert p['preferred_sources']

def test_mixed_axes():
    p=genre.profile({'idea':'trinh thám noir hài hước, khoa học y khoa nhiều tập','style':'3D Animation','mode':'VERTICAL_MINI_SERIES'})
    assert p['primary'] in ('MYSTERY','COMEDY','EDUCATIONAL');assert set([p['primary']]+p['secondary'])=={'MYSTERY','COMEDY','EDUCATIONAL'}
    assert all(p['format'].values());assert genre.ANIM in p['preferred_sources']

def test_explicit_preserve_idea_and_formats():
    text='Phim hài hước';assert genre.annotate(text,'AUTO')==text
    p=genre.profile({'idea':genre.annotate(text,'MYSTERY')});assert p['selection']=='USER_SELECTED' and p['primary']=='MYSTERY' and p['secondary']==['COMEDY']
    assert not p['format']['animation']

def test_readonly_project(tmp_path):
    path=tmp_path/'studio.db'
    with sqlite3.connect(path) as c:
        c.execute('CREATE TABLE projects(id,title,idea,style,mode)');c.execute('INSERT INTO projects VALUES(?,?,?,?,?)',('P','Movie',genre.annotate('idea','HORROR'),'3D Animation','TV_SERIES'))
    before=path.read_bytes();p=genre.profile({'instruction':'comedy'},tmp_path,'P');assert p['primary']=='HORROR' and p['format']['animation'];assert path.read_bytes()==before
    assert genre.profile({'project':{'idea':'trinh thám'}},tmp_path,'P')['primary']=='MYSTERY'

@pytest.mark.parametrize('task',['FACT_AUDIT','FACT_REPAIR','FACT_CHECK','RESEARCH_PLAN'])
def test_fact_no_genre(task,tmp_path):
    cap=skill.capsule(task,tmp_path,context={'idea':'khoa học y khoa'});assert 'genre_profile' not in cap and not cap['references']

def test_real_rank_boost(tmp_path,monkeypatch):
    a={'repo':genre.DRAMA,'url':'https://github.com/'+genre.DRAMA,'roles':['screenplay'],'entrypoints':['SKILL.md']};b={'repo':'test/other','url':'https://github.com/test/other','roles':['screenplay'],'entrypoints':['SKILL.md']}
    monkeypatch.setattr(lib.old,'registry',lambda pro=False:[a,b]);cache=tmp_path/'github_skills'
    for item in (a,b):lib.install(cache,item,{'LICENSE':MIT,'SKILL.md':('Screenplay character conflict dialogue subtext relationship. '+item['repo']).encode()},COMMIT,'TEST')
    p=genre.profile({'idea':'drama'});rows,_,_=intel.rank(cache,'SCREENPLAY',{'screenplay'},genre=p);assert rows[0]['info']['source']==genre.DRAMA
    cap=skill.capsule('SCREENPLAY',tmp_path,context={'idea':'drama'});assert cap['genre_profile']['primary']=='DRAMA';assert cap['text_bytes']<=68000;assert all(x.get('text_sha256') for x in cap['references'])
    assert genre.DRAMA not in genre.preferred_for_task('MUSIC_SPOTTING',p)

def test_actual_request_capsule(tmp_path):
    from app.storage import Store
    from app import native
    db=Store(tmp_path/'studio.db');pid=db.create_project('Film',genre.annotate('Mystery','HORROR'));path=tmp_path/'req.zip'
    native.export_request(db,pid,path,workflow='V7',skill_v8=True)
    with zipfile.ZipFile(path) as z:
        c=json.loads(z.read('context/hf16_skill_capsule.json'));assert c['genre_profile']['primary']=='HORROR'
    db.close()

def test_muse_actual_outbound_genre(tmp_path):
    from app.hf16_collaboration import consult
    from test_hf16_p326 import GPT,Muse
    g=GPT();m=Muse();ctx={'project':{'idea':'Phim xuyên không cổ trang','style':'3D Animation'}}
    result=consult('CINEMA MAX',g,m,tmp_path,tmp_path/'receipts',ctx)
    rec=json.loads(next((tmp_path/'receipts').glob('MUSE_*.json')).read_text(encoding='utf-8'))
    assert rec['skill_capsule']['genre_profile']['primary']=='PERIOD_FANTASY'
    assert 'PERIOD_FANTASY' in m.calls[0][2]['json']['messages'][0]['content']
    assert rec['skill_delivery']['present_in_outbound_prompt'] and result['muse_proposal']
    assert len(g.calls)==len(m.calls)==1

def test_gpt_transport_uses_db_genre(tmp_path):
    from app.hf15_auto import GPTTransport
    from app.storage import Store
    db=Store(tmp_path/'studio.db');pid=db.create_project('Title',genre.annotate('A story','ACTION'))
    class Client:
        def catalog(self):return {'api_submissions':True,'paused':False,'gateway_id':'g'},[{'id':'a','connected':True,'models':[['m','M']]}],[]
        def call(self,path,body=None):
            if path=='/health':return {'gateway_id':'g'}
            if path=='/jobs':self.body=body;return {'job_id':'a'*32}
            return {'id':'a'*32,'account':'a','model':'m','project':pid,'kind':'TEXT','state':'COMPLETED','answer':'{}'}
    c=Client();t=GPTTransport(c,'a','m','high',pid,tmp_path/'hf16'/pid/'gpt');t.run('SHOT_DIRECTION',{'shot':'x'},'Direct shot')
    r=json.loads(next(t.folder.glob('hf15_*.json')).read_text(encoding='utf-8'));assert r['skill_capsule']['genre_profile']['primary']=='ACTION';assert 'HF16_GENRE_PROFILE_V1' in c.body['prompt'];db.close()
