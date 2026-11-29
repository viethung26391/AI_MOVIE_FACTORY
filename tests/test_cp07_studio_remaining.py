"""Candidate evidence/revision preview and editor music admission, no real API."""
import copy
from pathlib import Path
import pytest
from app import hf16_screenplay_review as review,hf16_revision as rev,gpt_gateway_link as link,hf16_fix01j as j
from app.cp07_studio_remaining import evidence_paths,mix_current,revision_preview
from app.cp07_unified_router import RouteError
from app.cp07_revision_bridge import RevisionEndpoint
from app.cp07_unified_router import TextEndpoint
from test_cp07_studio_production import candidate,apply,approve
from test_cp07_postproduction_bridge import picture

def test_candidate_evidence_and_revision_preview(tmp_path,candidate,monkeypatch):
    db,pid,rt,rec=candidate;prop=apply(db,pid,rec)
    snap=review.snapshot(db,pid,prop)
    evidence=review.evidence_context(tmp_path,snap)
    assert evidence['status']=='NOT_REQUIRED' and evidence['pack_sha256']==rec['evidence_sha256']
    old=rev.original_docs(db,pid,prop)
    sc=snap['plan']['scenes'][0];sh=snap['plan']['shots'][0];calls=[]
    response={'schema':rev.SCHEMA,'parent_sha256':review.digest(snap),'changes':{'scenes':{sc['key']:{'script':sc['script']+' New reaction.'}},'shots':{sh['key']:{'prompt':sh['prompt']+' A reaction.','continuity_in':'CUT_IN_MS=0','continuity_out':'CUT_OUT_MS='+str(sh['estimated_seconds']*1000)}},'voices':{},'documents':{'script/screenplay.md':old['script/screenplay.md']+'\nNew reaction.'}}}
    report={'snapshot_sha256':review.digest(snap),'identity':snap['identity'],'review':{'schema':'HF16_SCRIPT_DOCTOR_V1','summary_vi':'Test','findings':[{'scene_key':sc['key'],'shot_key':sh['key'],'severity':'NOTE','reason_vi':'Test','suggestion_en':'Reaction'}]}}
    client=RevisionEndpoint(tmp_path,pid,{'MUSE':TextEndpoint('MUSE','M1','test',lambda:True,lambda *a:calls.append(a) or response)},mode='MUSE ONLY')
    monkeypatch.setattr(rt,'revision',lambda:client)
    path,out=revision_preview(db,pid,rt,snap,report,[0],'fixture')
    assert out['audit']['state']=='NOT_REQUIRED' and len(calls)==1
    assert revision_preview(db,pid,rt,snap,report,[0],'fixture')==(path,out) and len(calls)==1
    with pytest.raises(ValueError,match='RUNTIME_SESSION_REQUIRED'):rev.apply(db,path)
    assert db.project(pid)['revision']==snap['identity']['current_revision']
    new=rev.apply(db,path,runtime=rt)
    from app.cp07_revision_chain import verify_chain
    from app.cp07_studio_candidate import authorize_production
    assert verify_chain(db,pid)==new
    original_bytes=path.read_bytes()
    path.write_bytes(original_bytes+b' ')
    with pytest.raises(RouteError,match='CHAIN_MISMATCH'):verify_chain(db,pid)
    path.write_bytes(original_bytes)
    assert db.project(pid)['revision']==snap['identity']['current_revision']+1
    rolled=rev.rollback(db,pid,new,runtime=rt)
    assert verify_chain(db,pid)==rolled
    assert rev.original_docs(db,pid,rolled)==old
    approve(db,pid,rolled)
    assert authorize_production(db,pid,rt,'master') is rt

def test_wrong_evidence_request_rejected(tmp_path,candidate):
    db,pid,rt,rec=candidate
    with pytest.raises(RouteError,match='EVIDENCE_REQUEST_MISMATCH'):evidence_paths(tmp_path,pid,'REQ_WRONG')

def test_music_current_draft_and_permission(tmp_path,candidate,picture,monkeypatch):
    db,pid,rt,rec=candidate;prop=apply(db,pid,rec);approve(db,pid,prop)
    j.configure(tmp_path,pid,{'enabled':True,'auto_muse_qc':True,'unattended':True})
    source,_=picture;ep='S01E01';revnum=db.project(pid)['revision']
    source.update(project_id=pid,episode=ep,revision=revnum,editorial_engine='SCRIPT_FIRST_FINAL_EDITOR_V1',cp07_post_review={'picture_sha256':source['sha256']})
    path=j.root(tmp_path,pid)/'edit'/ep/str(revnum)/'draft_ref.json'
    link.save(path,source)
    with pytest.raises(RouteError,match='PERMISSION'):mix_current(db,pid,ep,rt,source)
    with pytest.raises(RouteError,match='SCRIPT_FIRST_DRAFT'):mix_current(db,pid,ep,rt,dict(source,revision=-1),permission=True)
    from types import SimpleNamespace
    from app import hf15_auto
    calls=[]
    monkeypatch.setattr(rt.muse_transport.client,'fork',lambda:SimpleNamespace(session=SimpleNamespace(close=lambda:None)),raising=False)
    monkeypatch.setattr(hf15_auto,'MuseTransport',lambda client,scope:SimpleNamespace(client=client))
    def mix(rec,media,gpt,root,notify):
        calls.append((rec,gpt,root));return {'path':'fixture'},{}
    monkeypatch.setattr(hf15_auto,'mix_auto',mix)
    assert mix_current(db,pid,ep,rt,source,permission=True)==({'path':'fixture'},{})
    assert len(calls)==1 and calls[0][1].internal_preview and calls[0][1].policy['mode']=='MUSE ONLY'
    assert calls[0][2]==tmp_path/'hf16'/pid/'post_pilot'/source['sha256']
