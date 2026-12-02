from pathlib import Path
import pytest
from app.hf16_ai_router import terminal_advisory,MuseAdvisoryUnavailable,MuseText
from app.hf16_muse_contract import build
from app.hf15_auto import hash_obj
from app import gpt_gateway_link as link

def failure():
    return dict(task='SCENE_CONSULTATION',state='UNKNOWN',stage='RESPONSE_RECEIVE',
                error='MuseGenerationError',send_boundary=True,safe_retry=False,cleanup_pending=False,
                id='job',prompt_sha256='hash',account_id='account')

@pytest.mark.parametrize('field,value',[('state','RUNNING'),('send_boundary',False),('safe_retry',True),('cleanup_pending',True),('text','partial'),('output_sha256','hash'),('error','OtherError'),('stage','SEND_BOUNDARY')])
def test_no_omission_without_exact_terminal_evidence(field,value):
    rec=failure();rec[field]=value
    assert terminal_advisory(rec) is None

def test_terminal_advisory_is_not_retry_grant():
    rec=failure();err=terminal_advisory(rec)
    assert isinstance(err,MuseAdvisoryUnavailable)
    assert err.job_id=='job' and rec['state']=='UNKNOWN' and rec['safe_retry'] is False

def test_ufs_scene_prompt_replaces_legacy_rules():
    ctx={'ufs_scene_reference':{'recipe_id':'GENERAL_FILM','screenplay':{'guidance_en':'Preserve cause and effect.'}},'scene':{'script':'Robot'}}
    prompt,meta=build('SCENE_CONSULTATION',ctx,'Native JSON contract')
    assert meta['contract']=='UFS_SCENE_TEXT_V1' and meta['rule_count']==0
    assert 'Preserve cause and effect.' in prompt and 'Native JSON contract' in prompt
    assert 'MUSE_TEXT_CONTRACT_FIX01D' not in prompt

def test_existing_consultation_recovery_only_get(tmp_path):
    ctx={'scene':{'id':'S1'}};task='SCENE_CONSULTATION';instruction='Advice'
    prompt,meta=build(task,ctx,instruction);sha=link.sha(prompt.encode())
    jid=hash_obj({'project':'P','task':task,'prompt_sha256':sha,'account':None,'protocol':'HF16_TEXT_V1'})
    rec=dict(failure(),id=jid,prompt_sha256=sha,provider='MUSE',outbound_prompt=prompt,**{k:v for k,v in meta.items() if k not in failure()})
    folder=tmp_path/'muse';folder.mkdir();link.save(folder/(jid+'.json'),rec)
    calls=[]
    class Client:
        def _request(self,method,path,**kw):
            calls.append((method,path));return dict(rec)
    t=MuseText(Client(),tmp_path,'P',folder)
    with pytest.raises(MuseAdvisoryUnavailable):t.recover_consultation('T',task,ctx,instruction)
    assert calls==[('GET','/v1/hf16/text/jobs/'+jid)]
    assert link.load(folder/(jid+'.json'))['state']=='UNKNOWN'

def test_profile_bridge_default_does_not_read_external_db(monkeypatch):
    from app.cp07_live_profile_bridge import rows
    monkeypatch.delenv('HUNGPV_TEST_PROFILE_SOURCE_ROOT',raising=False)
    class Store:
        path=Path('unused/studio.db')
        def login_profiles(self):return [{'id':'old'}]
    assert rows(Store())==[{'id':'old'}]


def test_live_profile_bridge_read_only_and_scope(tmp_path,monkeypatch):
    import sqlite3
    from app import d_storage,workspace_paths
    from app.cp07_live_profile_bridge import rows,monitor_scope,require_local,gateway_flags_path
    root=tmp_path/'source';root.mkdir()
    active=tmp_path/'02. DATA'/'LIVE_FILM';active.mkdir(parents=True)
    live=tmp_path/'07. BACKUPS'/'MAIN_UPDATES'/'test'/'live-data';live.mkdir(parents=True)
    muse=tmp_path/'original';muse.mkdir()
    db=active/'studio.db'
    with sqlite3.connect(db) as conn:
        conn.execute('CREATE TABLE muse_login_profiles(id TEXT,label TEXT,created_at TEXT)')
        conn.execute("INSERT INTO muse_login_profiles VALUES('MPL_0123456789AB','Muse 01','1')")
    before=db.read_bytes()
    (active/'gateway_auto_flags.json').write_text('{"gpt":true,"muse":false}')
    monkeypatch.setattr(d_storage,'read_policy',lambda root:dict(active_home=str(active),muse_home=str(muse)))
    monkeypatch.setattr(workspace_paths,'read_layout',lambda root:dict(muse_home=str(muse)))
    monkeypatch.setenv('HUNGPV_TEST_PROFILE_SOURCE_ROOT',str(root))
    monkeypatch.setenv('HUNGPV_EXPECTED_TEST_HOME',str(live))
    class Store:
        path=live/'studio.db'
        def login_profiles(self):raise AssertionError('must read source')
    assert rows(Store())[0]['label']=='Muse 01'
    assert monitor_scope(Store())==(active,root)
    assert gateway_flags_path(live)==active/'gateway_auto_flags.json'
    with pytest.raises(ValueError,match='Hồ sơ Muse'):require_local(Store())
    assert db.read_bytes()==before and not Store.path.exists()
    monkeypatch.setenv('HUNGPV_EXPECTED_TEST_HOME',str(active))
    with pytest.raises(ValueError,match='TEST_PROFILE_HOME_MISMATCH'):rows(Store())
