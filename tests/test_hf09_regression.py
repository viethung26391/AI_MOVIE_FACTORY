"""Windows UAT regression tests; use only isolated data, no GPT/Muse requests."""
from contextlib import closing
import json,zipfile
import pytest
from app import native,cinema_policy,character_design
from app.storage import Store
from app.bridge import import_result
from app.production import package_zip
from examples.create_demo_r7_package import demo_r7
from examples.create_demo_native_package import write_package
from test_r7_dialogue import setup

@pytest.mark.parametrize('defect', ['missing_sheet','wrong_role','bad_sheet_ratio','missing_f0','bad_f0','bad_f0_range'])
def test_required_metadata_rejected_without_staging(tmp_path, defect):
    db,pid,task,p,docs=setup(tmp_path)
    with closing(db):
        c=p['characters'][0]
        if defect=='missing_sheet':c.pop('professional_master_prompts')
        elif defect=='wrong_role':c['professional_master_prompts']['unexpected_role']={'prompt':'bad'}
        elif defect=='bad_sheet_ratio':c['professional_master_prompts']['pro_character_expression']['aspect_ratio']='invalid'
        elif defect=='missing_f0':c['voice_profile'].pop('f0_target_hz')
        elif defect=='bad_f0':c['voice_profile']['f0_target_hz']=0
        else:c['voice_profile']['f0_range_hz']=[300,100]
        rev=db.project(pid)['revision']
        expected={'missing_sheet':'Thiếu/sai GPT Master prompts','wrong_role':'Thiếu/sai GPT Master prompts','bad_sheet_ratio':'Sai tỷ lệ Master','missing_f0':'Thiếu F0 mục tiêu','bad_f0':'F0 mục tiêu ngoài giới hạn','bad_f0_range':'Khoảng F0 mục tiêu không hợp lệ'}[defect]
        with pytest.raises(ValueError,match=expected):import_result(db,write_package(tmp_path/'invalid.zip',p,docs))
        assert not db.proposals(pid) and not db.scenes(pid)
        assert db.project(pid)['revision']==rev

@pytest.mark.parametrize('lang', ['vi-VN','en-US','none'])
def test_negotiated_example_import(tmp_path,lang):
    db,pid,task,p,docs=setup(tmp_path,lang)
    with closing(db):
        cinema_policy.validate_sheets(p,required=True)
        character_design.validate_voice_targets(p,required=True)
        db.apply_proposal(pid,import_result(db,write_package(tmp_path/'good.zip',p,docs)))
        assert len(db.shots(pid))==1
        # The contract's original identity and revision were not rewritten.
        assert p['project_id']==pid and p['request_id']==task['request_id'] and p['base_revision']==task['base_revision']


def test_voice_preference_and_temp_store_cleanup(tmp_path):
    path=tmp_path/'studio.db'
    with closing(Store(path)) as db:
        pid=db.create_project('HF09 offline','fixture',language='vi-VN')
        character_design.save(tmp_path,pid,[{'name':'Mai','wardrobe':'Brown work jacket','f0_hz':180,'accent':'Miền Nam','timbre':'warm'}])
        req=tmp_path/'req.zip';native.export_request(db,pid,req,workflow='V7')
        with zipfile.ZipFile(req) as z:task=json.loads(z.read('task.json'))
        p,docs=demo_r7(task)
        assert p['characters'][0]['voice_profile']['f0_target_hz']==180
        p['characters'][0]['voice_profile']['f0_target_hz']=181
        with pytest.raises(ValueError,match='F0 khác mục tiêu người dùng'):
            import_result(db,write_package(tmp_path/'wrong_hz.zip',p,docs))
        assert not db.proposals(pid)
        p['characters'][0]['voice_profile']['f0_target_hz']=180
        db.apply_proposal(pid,import_result(db,write_package(tmp_path/'ok.zip',p,docs)))
    # Windows must allow deletion once Store is closed.
    path.unlink()


def test_legacy_request_fixture_no_new_policy(tmp_path):
    # Construct a synthetic historical REQUEST with a valid manifest, not a real user REQUEST.
    # Never modify any user's original REQUEST; this lives only in tmp_path.
    with closing(Store(tmp_path/'studio.db')) as db:
        pid=db.create_project('HF09 legacy fixture','fixture',language='vi-VN')
        req=tmp_path/'req.zip';native.export_request(db,pid,req,workflow='V7')
        with zipfile.ZipFile(req) as z:
            m=json.loads(z.read('manifest.json'))
            files={n:z.read(n) for n in z.namelist() if n!='manifest.json'}
        task=json.loads(files['task.json'])
        for key in ('professional_master_policy','character_design_policy','character_design_preferences'):
            task.pop(key,None)
        files['task.json']=task
        meta={k:m[k] for k in ('project_id','request_id','base_revision','task_type','package_type','schema_version')}
        package_zip(req,meta,files)
        p,docs=demo_r7(task)
        assert all('professional_master_prompts' not in x for x in p['characters']+p['environments'])
        assert 'f0_target_hz' not in p['characters'][0]['voice_profile']
        db.apply_proposal(pid,import_result(db,write_package(tmp_path/'legacy.zip',p,docs)))
        assert db.shots(pid)
