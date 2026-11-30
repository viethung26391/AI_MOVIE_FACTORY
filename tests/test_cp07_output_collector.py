"""All output projections are local, immutable and not approval."""
import copy
import pytest
from app import cp07_output_collector as collector,gpt_gateway_link as link
from app.cp07_unified_router import UnifiedTextRouter,TextEndpoint,RouteError
from app.hf16_ai_router import MuseRefused
from test_hf16_p326 import DRAFT

def router(home,provider,answer,calls):
    def run(*a):
        calls.append(provider)
        if isinstance(answer,Exception):raise answer
        return answer
    return UnifiedTextRouter(home,'P',{provider:TextEndpoint(provider,'C1','fixture',lambda:True,run)})

@pytest.mark.parametrize('provider,mode',[('MUSE','MUSE ONLY'),('GPT','GPT + MUSE'),('CLAUDE','CLAUDE + MUSE'),('GEMINI','GEMINI + MUSE')])
def test_provider_neutral_json_and_draft_md(tmp_path,provider,mode):
    calls=[];r=router(tmp_path,provider,copy.deepcopy(DRAFT),calls)
    out=r.run('T1','SCREENPLAY',{},'draft',mode=mode)
    d=r.root.parent/'output_artifacts_v1'/'T1';m=link.load(d/'manifest.json')
    assert link.load(d/'result.json')==out and m['provider']==provider
    assert not m['production_approved'] and m['validation_state']=='DRAFT_SCHEMA_VALID_NOT_APPROVED'
    assert out['scenes'][0]['script'] in (d/'screenplay_draft.md').read_text(encoding='utf-8')
    for name,info in m['files'].items():
        assert link.sha((d/name).read_bytes())==info['sha256']
    assert r.run('T1','SCREENPLAY',{},'draft',mode=mode)==out and calls==[provider]

def test_package_fixed_md_paths_and_not_approved(tmp_path):
    calls=[];data={'files':{'script/screenplay.md':'# Actual script\n','../../evil.md':'unsafe'}}
    r=router(tmp_path,'MUSE',data,calls)
    r.run('T1','SCREENPLAY_PACKAGE',{},'package',mode='MUSE ONLY')
    d=r.root.parent/'output_artifacts_v1'/'T1'
    assert (d/'screenplay.md').read_bytes()==b'# Actual script\n'
    assert set(x.name for x in d.iterdir())=={'screenplay.md','result.json','manifest.json'}
    assert link.load(d/'manifest.json')['validation_state']=='PACKAGE_PREVIEW_NOT_VALIDATED'

def test_invalid_draft_stays_json_without_fake_md(tmp_path):
    r=router(tmp_path,'MUSE',{'unexpected':'result'},[])
    r.run('T1','SCREENPLAY',{},'draft',mode='MUSE ONLY')
    d=r.root.parent/'output_artifacts_v1'/'T1'
    assert not (d/'screenplay_draft.md').exists()
    assert link.load(d/'manifest.json')['validation_state']=='DRAFT_SCHEMA_REVIEW_REQUIRED'

def test_refusal_never_exported_as_success(tmp_path):
    calls=[];r=router(tmp_path,'MUSE',MuseRefused('a'*64,'declined'),calls)
    with pytest.raises(MuseRefused):r.run('T1','SCREENPLAY',{},'draft',mode='MUSE ONLY')
    assert not (r.root.parent/'output_artifacts_v1'/'T1').exists()
    result=collector.recover_project(tmp_path,'P')
    assert result['skipped_not_completed']==1 and result['collected']==0 and calls==['MUSE']

def test_export_failure_does_not_change_completed_or_resend(tmp_path,monkeypatch):
    calls=[];r=router(tmp_path,'MUSE',{'ok':True},calls)
    original=collector.publish
    def fail(*a,**kw):raise OSError('private path')
    monkeypatch.setattr(collector,'publish',fail)
    assert r.run('T1','TEXT',{},'task',mode='MUSE ONLY')=={'ok':True}
    assert link.load(r.root/'T1.json')['state']=='COMPLETED'
    monkeypatch.setattr(collector,'publish',original)
    assert collector.recover_project(tmp_path,'P')['collected']==1
    assert calls==['MUSE']

def test_tampered_export_never_overwritten(tmp_path):
    calls=[];r=router(tmp_path,'MUSE',{'ok':True},calls)
    r.run('T1','TEXT',{},'task',mode='MUSE ONLY')
    d=r.root.parent/'output_artifacts_v1'/'T1';p=d/'result.json'
    p.write_bytes(b'changed')
    assert collector.recover_project(tmp_path,'P')['collection_errors']==1
    assert p.read_bytes()==b'changed' and calls==['MUSE']
    assert r.run('T1','TEXT',{},'task',mode='MUSE ONLY')=={'ok':True} and calls==['MUSE']
