import json,zipfile
from pathlib import Path
from app import native,github_docs
from app.storage import Store
from app.bridge import import_result
from examples.create_demo_r7_package import demo_r7
from examples.create_demo_native_package import write_package
from hf09_registry_fixture import EXPECTED_PRODUCTION, EXPECTED_DEVELOPMENT, assert_registry_rows

ROOT=Path(__file__).resolve().parents[1]/'workflows'/'V7'

def test_v71_request_embeds_exact_current_docs_and_imports(tmp_path):
    db=Store(tmp_path/'studio.db');pid=db.create_project('V7.1','Test',language='none')
    req=tmp_path/'req.zip';native.export_request(db,pid,req,workflow='V7')
    with zipfile.ZipFile(req) as z:
        task=json.loads(z.read('task.json'));m=json.loads(z.read('manifest.json'))
        assert task['workflow_version']=='7.0' and m['schema_version']=='3.0'
        for f in ROOT.iterdir():
            if f.suffix in ('.md','.json'):
                assert z.read(f.name if f.name=='START_HERE.md' else 'workflow/'+f.name)==f.read_bytes()
    p,docs=demo_r7(task);prop=import_result(db,write_package(tmp_path/'res.zip',p,docs));db.apply_proposal(pid,prop)
    assert db.shots(pid);db.close()

def test_consolidated_single_sections_and_router():
    docs={p.name:p.read_text(encoding='utf-8') for p in ROOT.glob('*.md')}
    assert all('## CANVAS 3.0 HOTFIX01' not in x and '## R7 Canvas — kiểm tra trước khi bàn giao' not in x for x in docs.values())
    assert 'master_asset_id' in docs['SHARED_ASSET_REUSE.md'] and 'master_sha256' in docs['SHARED_ASSET_REUSE.md']
    assert 'trừ trường hợp split' not in docs['BASE_CONTRACT_3.md']
    router=json.loads((ROOT/'SKILL_ROUTER.json').read_text(encoding='utf-8'))
    assert_registry_rows(router['sources'],EXPECTED_PRODUCTION)
    assert_registry_rows(router['development_references'],EXPECTED_DEVELOPMENT)
    assert_registry_rows(github_docs.registry(),EXPECTED_PRODUCTION)
    assert all(x['status']=='LINK_ONLY' and 'tts' not in x['roles'] for x in github_docs.registry())
    assert {x['repo'] for x in router['sources']}.isdisjoint({x['repo'] for x in router['development_references']})
