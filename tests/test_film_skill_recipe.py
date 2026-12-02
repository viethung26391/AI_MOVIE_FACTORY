"""Data-only recipe intake; synthetic archives, never execute or call a provider."""
import io
import json
import stat
import zipfile
from copy import deepcopy
import pytest
from app import film_skill_recipe as r


def packed(files):
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            # ZipInfo normalizes Windows separators during construction; explicitly
            # retain the raw member name so the unsafe-name test works on Windows.
            info = zipfile.ZipInfo(name)
            info.filename = name
            z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    return b.getvalue()


def j(value):
    return json.dumps(value, ensure_ascii=False).encode('utf-8')


def manifest(files):
    return dict(files, **{'SHA256SUMS.txt': ''.join(r.sha(b)+'  '+n+'\n' for n,b in files.items()).encode()})


DEPS = {'concept': [], 'bible': ['concept'], 'screenplay': ['bible'],
    'script_review': ['screenplay'], 'masters': ['script_review'],
    'shot_direction': ['masters', 'script_review'], 'keyframe': ['shot_direction'],
    'video': ['keyframe', 'shot_direction'], 'qc': ['video'], 'edit': ['qc'],
    'publishing': ['edit'], 'continuity': ['edit']}


def descriptor():
    recipes = []
    for recipe in sorted(r.A_IDS):
        stages = [{'id': s, 'loai': 'text' if s not in ('masters','keyframe','video','qc','edit','publishing','continuity') else
                   {'masters':'image','keyframe':'image','video':'video','qc':'review','edit':'local','publishing':'mixed','continuity':'local'}[s],
                   'can': deps, 'muc_dich': 'fixture', 'logical_output': s,
                   'binding_status': r.UNBOUND, 'ai_policy': 'EXISTING_ROUTER_WITH_ZA01_ZA08_NO_NEW_AUTHORITY',
                   'prompt': '03_PROMPT_CONTRACTS.md#'+s, 'scope':'episode_or_dependency_scoped',
                   'routing_family_advisory':'fixture'} for s,deps in DEPS.items()]
        recipes.append({'id': recipe, 'phan_loai': ['A'], 'phien_ban':'draft-2-5ai',
            'trang_thai':'RESEARCH_ONLY_NOT_INSTALLABLE',
            'o_nhap':[{'id':'so_tap','nhan':'Episodes','kieu':'integer','lua_chon':[],
                        'mac_dinh':12,'bat_buoc':False,'de_trong_thi':'ai_tu_chon','nhom':'co_ban'}],
            'thong_so':{'duration_policy':'USER_FIXED_OR_SMART_BUFFER','dialogue_policy':'AI_DECIDES_NO_FORCED_SPEAKER_COUNT','ratio_default':'9:16'},
            'skill_di_kem':['GOCMAY','KIEMDUYET_FB'], 'cac_buoc':stages})
    win = [f'WIN_{i:02d}' for i in range(1,13)]
    return {'schema':'FILM_RECIPE_RESEARCH_DESCRIPTOR_DRAFT_2','not_runtime_schema':True,
        'recipes':recipes,'shared_modules':[{'id':k,'type':v} for k,v in [('GOCMAY','B'),('CONGCHIEU','C'),('KIEMDUYET_FB','D')]],
        'routing_policy_reference':{'dispatch_authorized':False,'flow_is_separate_authorized_image_extension':True,'preserve_existing_modes':True},
        'library_data':{'hh3d_win':[[w,w] for w in win], 'hh3d_concept_map':{c:win[3*i:3*i+3] for i,c in enumerate('ABCD')},
                        'latmat_motifs':{c:c for c in 'ABCDEFGHIJKL'},'phimbo_drama_engines':[str(i) for i in range(12)]}}


def bundle_bytes(change=None, *, bad_catalog=False, bad_manifest=False, source_files=None):
    desc = descriptor()
    if change:
        change(desc)
    src = {'SOURCE/SKILL.md': b'# fixture source\n'} if source_files is None else source_files
    original = packed(src)
    cat = {'archive':r.SOURCE.rsplit('/',1)[1],'archive_sha256':r.sha(original),
           'files':[{'path':n,'bytes':len(b),'sha256':r.sha(b)} for n,b in src.items()]}
    if bad_catalog:
        cat['files'][0]['sha256']='0'*64
    v2 = packed(manifest({'00_BAN_GIAO_TRIEN_KHAI.md':b'# fixture','01_RECIPE_DRAFTS.json':j(desc),
        '02_SOURCE_CATALOG.json':j(cat),'03_PROMPT_CONTRACTS.md':''.join('## '+k+'\ncontract\n' for k in DEPS).encode(),
        '04_5AI_ROUTING_ADDENDUM.md':b'# fixture'}))
    out = manifest({**{name:b'# fixture' for name in r.BUNDLE_FILES if name.endswith('.md')},r.SOURCE:original,r.V2:v2})
    if bad_manifest:
        out['00_DOC_TRUOC_VA_LENH_TRIEN_KHAI.md']=b'changed'
    return packed(out)


def audit(raw):
    return r.audit_bundle(raw,expected_sha256=r.sha(raw))


def test_valid_candidate_has_no_authority():
    a=audit(bundle_bytes())
    assert set(a['recipes'])==r.A_IDS
    assert a['report']['dispatch_authorized'] is False
    assert a['report']['production_activation'] is False
    assert a['report']['source_files']==1
    assert all(order.index('masters') < order.index('video') for order in a['report']['stage_order'].values())


@pytest.mark.parametrize('name', sorted(r.A_IDS))
def test_selection_preserves_explicit_inputs(name):
    a=audit(bundle_bytes());inputs={'episodes':80,'target_sec':60,'aspect':'16:9','advanced':{'custom':True},'language':'vi-VN','mode':'GPT + MUSE'}
    before=deepcopy(inputs)
    p=r.preview_selection(a,name,inputs,{'so_tap':80})
    assert p['existing_inputs']==before==inputs and p['existing_inputs'] is not inputs
    assert p['preset_suggestions']['ratio_default']=='9:16'
    assert p['recipe_inputs']=={'so_tap':80} and p['dispatch_authorized'] is False
    assert p['sha256']==r.digest({k:v for k,v in p.items() if k!='sha256'})


@pytest.mark.parametrize('bad',['cycle','missing_dep','duplicate_stage','execution','new_permission','missing_master','invalid_field','duplicate_a','bad_library','wrong_type'])
def test_invalid_draft_never_accepted(bad):
    def mutate(d):
        rec=d['recipes'][0];st=rec['cac_buoc']
        if bad=='cycle':st[0]['can']=['video']
        elif bad=='missing_dep':st[1]['can']=['not_a_stage']
        elif bad=='duplicate_stage':st.append(deepcopy(st[0]))
        elif bad=='execution':st[0]['chi_chay_khi']='exec("bad")'
        elif bad=='new_permission':d['routing_policy_reference']['dispatch_authorized']=True
        elif bad=='missing_master':st[5]['can']=['script_review']
        elif bad=='invalid_field':rec['o_nhap'][0]['kieu']='shell'
        elif bad=='duplicate_a':d['recipes'][1]['id']=rec['id']
        elif bad=='bad_library':d['library_data']['hh3d_concept_map']['A']=[]
        else:st[0]['loai']='shell'
    with pytest.raises(ValueError,match='RECIPE_'):
        audit(bundle_bytes(mutate))


@pytest.mark.parametrize('name',['../outside.md','C:/key.md','CON.md','source\\evil.md','source/run.py','source/x/../y.md'])
def test_archive_rejects_unsafe_member(name):
    with pytest.raises(ValueError,match='RECIPE_ARCHIVE_'):
        r.archive(packed({name:b'fixture'}),('.md',))


def test_symlink_rejected():
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w') as z:
        i=zipfile.ZipInfo('link.md');i.create_system=3;i.external_attr=(stat.S_IFLNK|0o777)<<16
        z.writestr(i,b'elsewhere')
    with pytest.raises(ValueError,match='RECIPE_ARCHIVE_ENTRY'):
        r.archive(b.getvalue(),('.md',))


@pytest.mark.parametrize('files',[{'a.md':b'a','A.md':b'b'},{'a.md':b'a','a.md/b.md':b'b'}])
def test_archive_collision(files):
    with pytest.raises(ValueError,match='COLLISION'):
        r.archive(packed(files),('.md',))


def test_manifest_hash_failure():
    with pytest.raises(ValueError,match='RECIPE_MANIFEST_HASH'):
        audit(bundle_bytes(bad_manifest=True))


def test_catalog_hash_failure():
    with pytest.raises(ValueError,match='RECIPE_CATALOG_CONTENT'):
        audit(bundle_bytes(bad_catalog=True))


def test_source_pin_failure():
    with pytest.raises(ValueError,match='RECIPE_BUNDLE_PIN'):
        r.audit_bundle(bundle_bytes())


@pytest.mark.parametrize('raw',[b'{"x":1,"x":2}',b'{"x":NaN}'])
def test_json_ambiguity_rejected(raw):
    with pytest.raises(ValueError,match='RECIPE_'):
        r.strict_json(raw)


def test_preview_rejects_multiple_a_and_tampered_content():
    a=audit(bundle_bytes())
    with pytest.raises(ValueError,match='EXACTLY_ONE'):
        r.preview_selection(a,['HH3D_US','LATMAT_VN'],{})
    a['recipes']['HH3D_US']['thong_so']['ratio_default']='changed'
    with pytest.raises(ValueError,match='PREVIEW_HASH'):
        r.preview_selection(a,'HH3D_US',{})
