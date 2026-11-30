"""Native observation only: no continuation/send permission."""
import json
import pytest
from app import cp07_native_output as n,gpt_gateway_link as link
from app.cp07_unified_router import RouteError
from app.hf16_ai_router import MuseRefused
from test_cp07_native_output import Client,prompt

def run(a):
    return a.run('T','SCREENPLAY',{},'schema')

def event(a):
    folder=a.root/'T'
    state=link.load(folder/'status.json')
    obs=state['conversation_observation']
    rec=link.load(folder/('conversation_'+obs['event_sha256']+'.json'))
    assert not rec['send_authorized'] and not rec['approval_authorized']
    assert n.digest({k:v for k,v in rec.items() if k!='sha256'})==rec['sha256']
    return state,rec

def test_verified_native_question_is_not_result(tmp_path):
    q={'schema':'CP07_CONVERSATION_QUESTION_V1','kind':'CLARIFICATION','question_id':'Q1','fields':['language'],'question':'Which language?'}
    c=Client(json.dumps(q).encode());a=n.NativeMuseJSON(c,tmp_path,'P')
    for _ in range(2):
        with pytest.raises(RouteError,match='CLARIFICATION_REVIEW_REQUIRED'):run(a)
    s,e=event(a)
    assert s['semantic_state']=='RESPONSE_REVIEW_REQUIRED'
    assert e['observation']['kind']=='CLARIFICATION'
    assert sum(m=='POST' for m,p in c.calls)==1

def test_native_valid_result_and_event(tmp_path):
    c=Client();a=n.NativeMuseJSON(c,tmp_path,'P')
    assert run(a)=={'ok':True}
    s,e=event(a)
    assert s['semantic_state']=='JSON_RECEIVED'
    assert e['observation']['artifacts'][0]['sha256']==link.sha(c.raw)

def test_refusal_terminal_even_direct(tmp_path):
    c=Client(b"I can't help with this request",source='CHAT_REFUSAL');a=n.NativeMuseJSON(c,tmp_path,'P')
    with pytest.raises(MuseRefused):run(a)
    s,e=event(a)
    assert e['observation']['refusal_latched']
    before=list(c.calls)
    c.source='BROWSER_DOWNLOAD';c.raw=b'{"ok":true}'
    with pytest.raises(MuseRefused):run(a)
    assert c.calls==before

def test_invalid_artifact_remains_unverified(tmp_path):
    c=Client(b'Which language?',source='CHAT_TEXT');a=n.NativeMuseJSON(c,tmp_path,'P')
    with pytest.raises(RouteError):run(a)
    s,e=event(a)
    assert s['semantic_state']=='RESPONSE_REVIEW_REQUIRED'
    assert e['observation']['kind']=='UNVERIFIED_RESPONSE'
    assert e['observation']['artifacts']==[]
