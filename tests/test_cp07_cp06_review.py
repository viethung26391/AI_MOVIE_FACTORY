"""Real CP06 render path, frame-derived NOTE mapping; fake remote AI only."""
import json
from types import SimpleNamespace
import pytest
from app import hf16_fix01j as j,hf12_director as d,dialogue_r7 as dr,hf16_fix01k_p1 as p
from app.cp07_cp06_review import frame_ranges,map_notes,review_existing
from app.cp07_postproduction_bridge import PostEndpoint
from app.cp07_unified_router import TextEndpoint,RouteError
from app.media import file_sha256
from test_cp07_postproduction_bridge import picture

def fixture_inventory(rec):
    return {'schema':'HF12_EDIT_V1','project_id':'P','episode':'E','revision':1,'target_ms':4000,'aspect':'9:16','subtitles':'NONE',
            'shots':[{'shot_id':sid,'scene_id':'C','sha256':rec['sha256'],'path':rec['picture'],'duration_ms':2000,
                      'locked_dialogue':[],'aligned_dialogue':[],'uncertain_audio':False} for sid in ('S1','S2')]}

def endpoint(home,calls,fail=False,edl=False):
    def run(task,ctx,instruction):
        calls.append((task,ctx,instruction))
        if fail:raise TimeoutError()
        out={'decision':'PASS','reason':'Synthetic text advice','notes':[{'start_ms':1900,'end_ms':2100,'observation':'Check seam'}]}
        if edl:out['edit_plan']={}
        return out
    return PostEndpoint(home,'P',{'GPT':TextEndpoint('GPT','G1','test',lambda:True,run)},mode='GPT + MUSE')

class Muse:
    def __init__(self,status):self.calls=[];self.status=status
    def check(self):pass
    def run(self,path,prompt,mode,folder):
        self.calls.append((path,prompt,mode))
        return json.dumps({'sha256':file_sha256(path),'status':self.status,
            'issues':[] if self.status=='PASS' else [{'start_ms':1900,'end_ms':2100,'observation':'Synthetic seam'}]}),[]

@pytest.mark.parametrize('status',['PASS','UNCERTAIN'])
def test_actual_cp06_render_reuses_muse_evidence(tmp_path,picture,monkeypatch,status):
    source,_=picture;inv=fixture_inventory(source);calls=[]
    store=SimpleNamespace(path=tmp_path/'studio.db',shot=lambda pid,sid:{'id':sid})
    monkeypatch.setattr(d,'inventory',lambda *a,**kw:dict(inv))
    monkeypatch.setattr(dr,'report_for',lambda *a:{})
    monkeypatch.setattr(p,'current_notes',lambda *a:[])
    j.configure(tmp_path,'P',{'enabled':True,'unattended':True,'burn_subtitles':False})
    muse=Muse(status)
    result=j.auto_edit(store,'P','E',muse,unified=True,post_endpoint=endpoint(tmp_path,calls))
    assert len(muse.calls)==1 and result['editorial_engine']=='SCRIPT_FIRST_FINAL_EDITOR_V1'
    assert result['muse_review']['status']==status and result['duration_ms']>=3990
    q=result['cp07_post_review']
    assert q['approval']=='NOT_GRANTED' and file_sha256(result['picture'])==result['sha256']
    if status=='PASS':
        assert not calls and q['second_check']=='SKIPPED_PASS'
    else:
        assert len(calls)==1 and q['second_check']=='ADVISORY_COMPLETED'
        assert [x['shot_id'] for x in q['notes']]==['S1','S2','S1','S2']
        assert q['notes'][0]['source_start_ms']==1900 and q['notes'][1]['source_end_ms']==100
        assert result['completion']=='COMPLETE_WITH_NOTES'
        assert review_existing(endpoint(tmp_path,calls),result,result['muse_review'],inv)==q
        assert len(calls)==1

@pytest.mark.parametrize('edl,fail',[(True,False),(False,True)])
def test_advisory_failure_keeps_render(tmp_path,picture,monkeypatch,edl,fail):
    source,_=picture;inv=fixture_inventory(source);calls=[]
    store=SimpleNamespace(path=tmp_path/'studio.db',shot=lambda pid,sid:{'id':sid})
    monkeypatch.setattr(d,'inventory',lambda *a,**kw:dict(inv))
    monkeypatch.setattr(dr,'report_for',lambda *a:{})
    monkeypatch.setattr(p,'current_notes',lambda *a:[])
    j.configure(tmp_path,'P',{'enabled':True,'unattended':True,'burn_subtitles':False})
    result=j.auto_edit(store,'P','E',Muse('REPAIR'),unified=True,post_endpoint=endpoint(tmp_path,calls,edl=edl,fail=fail))
    assert result['completion']=='COMPLETE_WITH_NOTES'
    assert result['cp07_post_review']['second_check']=='ADVISORY_UNAVAILABLE'
    assert file_sha256(result['picture'])==result['sha256']
    again=review_existing(endpoint(tmp_path,calls),result,result['muse_review'],inv)
    assert again['second_check']=='ADVISORY_UNAVAILABLE' and len(calls)==1

def test_frame_mapping_split_and_unmapped_tail():
    ranges=[{'shot_id':'A','source_sha256':'a','film_start_ms':0,'film_end_ms':1000,'source_start_ms':200,'source_end_ms':1200},
            {'shot_id':'B','source_sha256':'b','film_start_ms':1000,'film_end_ms':2000,'source_start_ms':500,'source_end_ms':1500}]
    rows=map_notes([{'start_ms':900,'end_ms':2020,'observation':'Seam'}],ranges,2020,'MUSE')
    assert [x['shot_id'] for x in rows]==['A','B',None]
    assert rows[0]['source_start_ms']==1100 and rows[1]['source_end_ms']==1500

def test_non_script_first_rejected(tmp_path):
    with pytest.raises(ValueError,match='REQUIRES_SCRIPT_FIRST'):
        j.auto_edit(SimpleNamespace(path=tmp_path/'db'),'P','E',None,post_endpoint=endpoint(tmp_path,[]))


def test_cp06_pass_with_issue_triggers_advice(tmp_path,picture,monkeypatch):
    source,_=picture;inv=fixture_inventory(source);calls=[]
    store=SimpleNamespace(path=tmp_path/'studio.db',shot=lambda pid,sid:{'id':sid})
    monkeypatch.setattr(d,'inventory',lambda *a,**kw:dict(inv))
    monkeypatch.setattr(dr,'report_for',lambda *a:{})
    monkeypatch.setattr(p,'current_notes',lambda *a:[])
    j.configure(tmp_path,'P',{'enabled':True,'unattended':True,'burn_subtitles':False})
    muse=Muse('PASS')
    def response(path,prompt,mode,folder):
        muse.calls.append(path)
        return json.dumps({'sha256':file_sha256(path),'status':'PASS',
                          'issues':[{'start_ms':1900,'end_ms':2100,'observation':'Seam to review'}]}),[]
    muse.run=response
    out=j.auto_edit(store,'P','E',muse,unified=True,post_endpoint=endpoint(tmp_path,calls))
    q=out['cp07_post_review']
    assert len(muse.calls)==len(calls)==1 and q['second_check']=='ADVISORY_COMPLETED'
    assert q['status']=='PASS_WITH_NOTE' and q['advisory']['decision']=='UNCERTAIN'
    assert q['notes'][0]['shot_id']=='S1' and q['notes'][1]['shot_id']=='S2'
    assert out['completion']=='COMPLETE_WITH_NOTES'
