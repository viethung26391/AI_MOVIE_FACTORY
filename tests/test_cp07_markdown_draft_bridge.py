"""A3C2 technical source mapping; no provider requests."""
import pytest
from app import cp07_markdown_draft_bridge as b
from app.cp07_unified_router import RouteError,digest
from test_cp07_creative_markdown import fixture

def example():
    lines=['Story: Bird finds a home.','World: Quiet garden.','Characters: Bird.',
           'Environments: Tree.','Props: Twig.','Voices: No spoken dialogue.',
           'Sound: Wind.','Scene one: Bird lands.','Continuity: Starts above tree, ends on branch.','']
    raw=('\n'.join(lines)+'\n').encode()
    q,r,_=fixture(raw)
    m={'schema':b.VERSION,'source_sha256':r['native_artifact']['sha256'],
       'overview':{k:[[i+1,i+1]] for i,k in enumerate(b.FIELDS)},
       'scenes':[{'id':'SC_01','script':[[8,8]],'continuity':[[9,9]],'priority':True}],
       'unmapped':[[10,10]]}
    return q,r,m,lines

def test_source_context_exact_lines():
    q,r,m,lines=example()
    ctx=b.prepare_mapping_context(q,r)
    assert ctx['treatment']=='REFERENCE_DATA_ONLY'
    assert ''.join(x['text'] for x in ctx['source_lines'])==r['text']
    assert ctx['source_manifest']['artifact_sha256']==m['source_sha256']

def test_lossless_hf16_draft():
    q,r,m,lines=example()
    d,e=b.build_draft(q,r,m,scope_scenes=['SC_01'])
    assert d['schema']=='HF16_CINEMA_DRAFT_V1'
    assert d['scenes'][0]['script']==lines[7]+'\n'
    assert d['scenes'][0]['continuity']==lines[8]+'\n'
    assert e['draft_sha256']==digest(d) and e['covered_line_count']==10
    assert e['creative_equivalence']=='NOT_JUDGED_BY_TOOL'
    assert e['sha256']==digest({k:v for k,v in e.items() if k!='sha256'})

def test_source_hash_mismatch():
    q,r,m,_=example();m['source_sha256']='0'*64
    with pytest.raises(RouteError,match='SOURCE_IDENTITY'):b.build_draft(q,r,m)

def test_no_dropped_source():
    q,r,m,_=example();m['scenes'][0]['continuity']=[[8,8]]
    with pytest.raises(RouteError,match='INCOMPLETE_COVERAGE'):b.build_draft(q,r,m)

def test_no_nonempty_unmapped():
    q,r,m,_=example();m['unmapped']=[[9,10]]
    with pytest.raises(RouteError,match='NONEMPTY_UNMAPPED'):b.build_draft(q,r,m)

@pytest.mark.parametrize('ranges',[[[0,1]],[[8,11]],[[8,8],[8,8]],[[True,8]],[]])
def test_bad_range(ranges):
    q,r,m,_=example();m['scenes'][0]['script']=ranges
    with pytest.raises(RouteError,match='RANGE'):b.build_draft(q,r,m)

def test_scope_unchanged():
    q,r,m,_=example()
    with pytest.raises(RouteError,match='SCOPE_MISMATCH'):b.build_draft(q,r,m,scope_scenes=['SC_02'])

def test_no_creative_invention_by_tool():
    q,r,m,_=example();m['scenes'][0]['script']='Invented dialogue'
    with pytest.raises(RouteError,match='RANGES'):b.build_draft(q,r,m)

def test_refused_source_not_mapped():
    q,r,m,_=example();r['response_source']='CHAT_REFUSAL'
    with pytest.raises(RouteError,match='REFUSED'):b.build_draft(q,r,m)
