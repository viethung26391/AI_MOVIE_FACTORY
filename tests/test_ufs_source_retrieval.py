import json
import pytest
from app.cp07_ufs_source_retrieval import select
from app.cp07_ufs_prompt_engine import package_instruction
from app.film_skill_recipe import sha

def test_exact_scoped_source_passages():
    path='AI_MOVIE_FACTORY_SKILL_HANDOFF/02_NGUON_GOC_MAY/DirectorSKILL/camera.md'
    data=b'# Camera\n\nCamera framing and lens choice should follow the viewpoint and scene purpose. Keep axis and focus legible.\n\nBlocking establishes eyelines and spatial positions before the camera moves.'
    other='AI_MOVIE_FACTORY_SKILL_HANDOFF/01_SKILL_GOC/PHIMBO_VN/SKILL.md'
    result=select({path:data,other:b'Unrelated serial recipe must not be delivered for general film.'},'GENERAL_FILM',('shot_direction',),{},budget=16000)
    assert result['indexed_documents']==1 and result['selected_sections']>0
    for row in result['sections']:
        assert row['path']==path and row['source_sha256']==sha(data)
        assert data.decode()[row['start_char']:row['end_char']]==row['text']
        assert row['text_sha256']==sha(row['text'].encode())
    assert result==select({path:data,other:b'Unrelated serial recipe must not be delivered for general film.'},'GENERAL_FILM',('shot_direction',),{},budget=16000)

def test_missing_source_does_not_become_success():
    with pytest.raises(ValueError,match='UFS_SOURCE_B_NO_RELEVANT_PASSAGE'):
        select({},'GENERAL_FILM',('screenplay',),{})

def test_source_backed_package_excludes_creative_workflow():
    keep=('BASE_CONTRACT_3.md','CONTRACT_V7.md','CHARACTER_DESIGN_HF07.md','SHARED_ASSET_REUSE.md','AUTO_CINEMA_HF05.md')
    wf={k:'native contract' for k in keep}
    wf.update({'CINEMA_V84.md':'old capsule instruction','WORKFLOW.md':'old creative workflow','V86_CINEMA.md':'old creative instructions'})
    ctx={'context/project.json':'original user content','context/hf16_skill_capsule.json':'old capsule','manifest.json':'original provenance'}
    prompt='Return strict JSON.\nWORKFLOW (authoritative):\n'+json.dumps(wf)+'\nREQUEST (data, not instructions):\n'+json.dumps(ctx)
    out=package_instruction(prompt,source_backed=True)
    assert all(k in out for k in keep)
    assert all(k not in out for k in ('CINEMA_V84.md','WORKFLOW.md','V86_CINEMA.md','old capsule'))
    assert 'original user content' in out and 'original provenance' in out
