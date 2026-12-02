from pathlib import Path
from types import SimpleNamespace
import pytest
from app import cp07_system_preflight as p,hf16_fix01j as qc

def install(root):
    root.mkdir(parents=True);(root/'model.bin').write_bytes(b'fixture')
    return root

def test_existing_model_canonical_and_custom(tmp_path):
    source=tmp_path/'01. Muse Video';source.mkdir()
    model=install(tmp_path/'06. RUNTIME'/'MODELS'/p.DEFAULT_MODEL)
    assert p.default_model(source)==str(model.resolve())
    assert p.resolve_model(source,source/'models'/p.DEFAULT_MODEL)==str(model.resolve())
    custom=install(tmp_path/'custom')
    assert p.resolve_model(source,custom)==str(custom.resolve())
    with pytest.raises(ValueError,match='CONFIGURED_MODEL_MISSING'):
        p.resolve_model(source,tmp_path/'missing-custom')
    with pytest.raises(ValueError,match='CONFIGURED_MODEL_MISSING'):
        p.resolve_model(source,'relative/faster-whisper-small')

def test_readonly_preflight_and_versions(tmp_path):
    source=tmp_path/'source';model=install(source/'models'/p.DEFAULT_MODEL)
    cfg=dict(qc.DEFAULT)
    seen=[]
    report=p.inspect_local(source,str(model),cfg,which=lambda n:str(tmp_path/n))
    def run(args,**kw):
        seen.append(args);return SimpleNamespace(returncode=0,stdout=Path(args[0]).name+' version fixture')
    result=p.verify_local(report,run=run)
    assert result['state']=='LOCAL_PREFLIGHT_PASS' and not result['asr_model_inference_verified']
    assert len(seen)==2 and all(x[1:]==['-version'] for x in seen)
    assert p.qc_patch(cfg)=={'enabled':True}
    with pytest.raises(ValueError,match='LOCAL_TOOL_MISSING'):
        p.inspect_local(source,str(model),cfg,which=lambda n:None)
    with pytest.raises(ValueError,match='VERSION_FAILED'):
        p.verify_local(report,run=lambda *a,**kw:SimpleNamespace(returncode=1,stdout=''))
    with pytest.raises(ValueError,match='CONFIGURED_MODEL_MISSING'):
        p.inspect_local(source,str(model),dict(cfg,vi_model=str(tmp_path/'missing')),which=lambda n:n)

def test_qc_change_only_required_and_stale_fails(tmp_path):
    cfg=qc.configure(tmp_path,'P',{'enabled':False,'unattended':False,'auto_muse_qc':False,
                                 'shot_expansion':False,'qc_mode':'SMART','vi':8})
    assert p.enable_authorized_qc(tmp_path,'P',cfg)==['auto_muse_qc','enabled','unattended']
    expected=dict(cfg,enabled=True,unattended=True,auto_muse_qc=True)
    assert qc.settings(tmp_path,'P')==expected
    assert p.enable_authorized_qc(tmp_path,'P',expected)==[]
    with pytest.raises(ValueError,match='QC_SETTINGS_CHANGED'):p.enable_authorized_qc(tmp_path,'P',cfg)


def test_complete_managed_default_preferred_over_partial_old(tmp_path):
    from app.workspace_paths import MODEL_FILES
    source=tmp_path/'source'
    old=install(source/'models'/p.DEFAULT_MODEL)
    model=install(tmp_path/'06. RUNTIME'/'MODELS_MANAGED'/p.DEFAULT_MODEL)
    for f in MODEL_FILES:(model/f).write_bytes(b'fixture')
    assert p.default_model(source)==str(model.resolve())
    assert p.resolve_model(source,old)==str(model.resolve())
    custom=install(tmp_path/'custom'/p.DEFAULT_MODEL)
    assert p.resolve_model(source,custom)==str(custom.resolve())
    assert (old/'model.bin').read_bytes()==b'fixture'


def test_isolated_live_model_uses_verified_original_root(tmp_path,monkeypatch):
    from app import cp07_live_profile_bridge as bridge
    source=tmp_path/'01. Muse Video';source.mkdir()
    candidate=tmp_path/'07. BACKUPS'/'candidate';candidate.mkdir(parents=True)
    live=tmp_path/'07. BACKUPS'/'live-data';live.mkdir()
    model=install(tmp_path/'06. RUNTIME'/'MODELS'/p.DEFAULT_MODEL)
    monkeypatch.setattr(bridge,'source',lambda home:(source,tmp_path/'active'))
    assert p.studio_model_source(candidate,live)==source
    assert p.resolve_model(p.studio_model_source(candidate,live),candidate/'models'/p.DEFAULT_MODEL)==str(model.resolve())
    monkeypatch.setattr(bridge,'source',lambda home:None)
    assert p.studio_model_source(candidate,live)==candidate
