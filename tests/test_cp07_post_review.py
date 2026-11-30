"""Postproduction review policy with real local MP4 and fake providers."""
import json
import pytest
from app import hf15_auto as post,gpt_gateway_link as link
from app.cp07_unified_router import TextEndpoint,RouteError
from app.cp07_postproduction_bridge import PostEndpoint
from app.media import file_sha256
from test_cp07_postproduction_bridge import picture

class Muse:
    def __init__(self,status='PASS',fail=False):
        self.status=status;self.fail=fail;self.calls=[]
    def check(self):pass
    def run(self,path,prompt,mode,folder):
        self.calls.append((path,prompt,mode))
        if self.fail:raise TimeoutError()
        return json.dumps({'sha256':file_sha256(path),'status':self.status,
              'issues':[] if self.status=='PASS' else [{'start_ms':100,'end_ms':200,'observation':'Synthetic uncertain speech'}]}),[]

def client(home,calls,provider='GPT',edl=False):
    def invoke(task,ctx,instruction):
        calls.append((task,ctx,instruction))
        out={'decision':'PASS','reason':'Synthetic advice','notes':[{'start_ms':100,'end_ms':200,'observation':'Review speech'}]}
        if edl:out['edit_plan']={'clips':[]}
        return out
    return PostEndpoint(home,'P',{provider:TextEndpoint(provider,'T1','fake',lambda:True,invoke)},
                        mode='MUSE ONLY' if provider=='MUSE' else provider+' + MUSE')

def folder(home,rec,kind='PICTURE_REVIEW'):
    return home/'hf16'/'P'/'post_review_pilot'/kind/rec['sha256']

def test_pass_skips_second_check(tmp_path,picture):
    rec,_=picture;calls=[];m=Muse();c=client(tmp_path,calls);root=folder(tmp_path,rec)
    a,b=post.review_video(m,c,rec['picture'],{},root,'PICTURE_REVIEW')
    assert a['status']==b['decision']=='PASS' and b['second_check']=='SKIPPED_PASS'
    assert calls==[] and len(m.calls)==1
    assert post.review_video(m,c,rec['picture'],{},root,'PICTURE_REVIEW')==(a,b)
    assert len(m.calls)==1 and link.load(root/'review.json')['approval']=='NOT_GRANTED'

@pytest.mark.parametrize('status',['REPAIR','UNCERTAIN'])
@pytest.mark.parametrize('provider',['GPT','CLAUDE','GEMINI','MUSE'])
def test_advisory_cannot_override_media(tmp_path,picture,status,provider):
    rec,_=picture;calls=[];m=Muse(status);c=client(tmp_path,calls,provider);root=folder(tmp_path,rec,'FINAL_REVIEW')
    a,b=post.review_video(m,c,rec['picture'],{},root,'FINAL_REVIEW')
    assert b['decision']==status and b['provider']==provider
    assert len(calls)==len(m.calls)==1
    assert calls[0][0]=='FINAL_REVIEW' and 'muse_report' in calls[0][1]
    assert rec['picture'] not in json.dumps(calls)
    saved=link.load(root/'review.json')
    assert saved['status']=='PASS_WITH_NOTE' and saved['editorial_authority']=='MUSE_SCRIPT_FIRST_ONLY'
    assert saved['notes'][0]['start_ms']==100 and file_sha256(rec['picture'])==rec['sha256']
    assert post.review_video(m,c,rec['picture'],{},root,'FINAL_REVIEW')==(a,b)
    assert len(calls)==len(m.calls)==1

def test_reject_text_edl(tmp_path,picture):
    rec,_=picture;calls=[];m=Muse('REPAIR');c=client(tmp_path,calls,edl=True);root=folder(tmp_path,rec)
    for _ in range(2):
        with pytest.raises(RouteError,match='NO_EDL'):
            post.review_video(m,c,rec['picture'],{},root,'PICTURE_REVIEW')
    assert len(calls)==len(m.calls)==1 and not (root/'review.json').exists()

def test_unknown_media_never_resends(tmp_path,picture):
    rec,_=picture;calls=[];m=Muse(fail=True);c=client(tmp_path,calls);root=folder(tmp_path,rec)
    with pytest.raises(TimeoutError):post.review_video(m,c,rec['picture'],{},root,'PICTURE_REVIEW')
    with pytest.raises(RouteError,match='NO_RESEND'):post.review_video(m,c,rec['picture'],{},root,'PICTURE_REVIEW')
    with pytest.raises(RouteError,match='NO_LEGACY_SEND'):post.review_video(m,object(),rec['picture'],{},root,'PICTURE_REVIEW')
    assert len(m.calls)==1 and not calls

def test_legacy_auto_edit_cutover_forbidden(tmp_path):
    c=client(tmp_path,[])
    with pytest.raises(ValueError,match='LEGACY_EDL_AUTHORITY_NOT_ALLOWED'):
        post.auto_postproduction(None,'P','E',None,c,1,lambda _:None,'',None,False)


def test_pass_with_issues_is_not_clean_pass(tmp_path,picture):
    rec,_=picture;calls=[];m=Muse();c=client(tmp_path,calls)
    def response(path,prompt,mode,folder):
        m.calls.append(path)
        return json.dumps({'sha256':file_sha256(path),'status':'PASS',
                           'issues':[{'start_ms':100,'end_ms':200,'observation':'Conflicting voice evidence'}]}),[]
    m.run=response
    root=folder(tmp_path,rec)
    observed,advice=post.review_video(m,c,rec['picture'],{},root,'PICTURE_REVIEW')
    assert observed['status']=='PASS' and advice['decision']=='UNCERTAIN'
    assert advice['second_check']=='ADVISORY_COMPLETED' and len(calls)==len(m.calls)==1
    assert link.load(root/'review.json')['status']=='PASS_WITH_NOTE'
