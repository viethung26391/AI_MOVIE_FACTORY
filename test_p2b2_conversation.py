"""Offline gateway acceptance: no browser, network, account or live jobs."""
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import pytest

import hf16_conversation as h

C={'protocol':'HF16_NATIVE_ARTIFACT_V1','format':'JSON_OBJECT','filename':'test.json','marker':'HF16_NATIVE_'+'a'*32}
P='test.json '+C['marker']
POLICY={'protocol':h.VERSION,'facts':{'language':'Vietnamese','target_sec':30},'max_turns':3}
Q={'schema':'CP07_CONVERSATION_QUESTION_V1','kind':'CLARIFICATION','question_id':'q1','fields':['language'],'question':'Which language?'}

def test_known_facts_only():
    q=h.question([json.dumps(Q)])
    text,marker,entry=h.reply(POLICY,q,C,[],set())
    assert 'Vietnamese' in text and 'Which language?' not in text
    assert text.count(marker)==1 and marker!=C['marker']
    assert h.reply(POLICY,q,C,[entry],{'q1'}) is None
    assert h.reply(POLICY,dict(q,question_id='q2'),C,[entry],set()) is None
    assert h.reply(POLICY,dict(q,fields=['aspect']),C,[],set()) is None
    assert h.question(['Which language?']) is None
    assert h.question([json.dumps(dict(Q,kind='CONFIRMATION'))]) is None
    assert h.question([json.dumps(Q),'extra']) is None

@pytest.mark.parametrize('policy',[dict(POLICY,max_turns=4),dict(POLICY,facts={'language':'HF16_NATIVE_bad'}),dict(POLICY,facts={'target_sec':True})])
def test_invalid_policy(policy):
    with pytest.raises(ValueError):h.validate(policy)

@pytest.fixture
def native(monkeypatch):
    monkeypatch.setitem(sys.modules,'hf15_response',SimpleNamespace(fetch=lambda *_:None))
    spec=importlib.util.spec_from_file_location('p2b2_native',Path(__file__).parent/'hf16_native_artifacts.py')
    n=importlib.util.module_from_spec(spec);spec.loader.exec_module(n)
    return n

class Clock:
    t=0
    def now(self):return self.t
    def sleep(self,n):self.t+=n

class Engine:
    def __init__(self):self.sends=[];self.resets=0
    def ensure_page(self,*a,**k):pass
    def reset_thread(self,**k):self.resets+=1
    def _send(self,prompt,**k):
        assert k=={'single_attempt':True}
        self.sends.append(prompt);return 'clicked'

@pytest.mark.parametrize('scenario',['known','refusal','free_text','changed_thread','approval','legacy','missing_fact'])
def test_collector(native,monkeypatch,scenario):
    e=Engine();clk=Clock();events=[];thread='https://muse.ai/thread/abcdefghijk'
    def snap(engine,c,action='inspect',thread=''):
        count=len(e.sends)
        if not count:return {'thread':'https://muse.ai/thread/new','users':0,'stop':False,'approval':False}
        texts=[json.dumps(Q)]
        if scenario=='refusal':texts=["I can't help with this request"]
        if scenario=='free_text':texts=['Which language?']
        if scenario=='missing_fact':texts=[json.dumps(dict(Q,fields=['aspect']))]
        if count==2:texts=['{"ok":true}']
        return {'thread':('https://muse.ai/thread/abcdefghijk' if not (scenario=='changed_thread' and count==2) else 'https://muse.ai/thread/otherthread'),
                'users':count,'bound':not (scenario=='changed_thread' and count==2),'stop':False,'approval':scenario=='approval',
                'texts':texts,'prior_texts':[json.dumps(Q)] if count==2 else [],'cards':0,'links':['https://muse.ai/test.json'] if count==2 else []}
    monkeypatch.setattr(native,'snapshot',snap)
    monkeypatch.setattr(native,'fetch',lambda *a:(b'{"ok":true}',{}))
    policy=None if scenario=='legacy' else POLICY
    def run():return native.collect(e,{},None,'A',P,C,progress=lambda **kw:events.append(kw),timeout=35,clock=clk.now,sleep=clk.sleep,conversation=policy)
    if scenario=='known':
        text,meta=run();assert json.loads(text)=={'ok':True}
        assert meta['response_source']=='DIRECT_LINK'
        assert len(e.sends)==2 and e.resets==1
        assert len([x for x in events if x.get('stage')=='CLARIFICATION_SEND_BOUNDARY'])==1
    elif scenario=='refusal':
        assert run()[1]=={'response_source':'CHAT_REFUSAL'}
        assert len(e.sends)==1
    elif scenario in ('free_text','missing_fact'):
        text,meta=run();assert text and meta['response_source']=='CHAT_REVIEW'
        assert meta['review_reason']==('CLARIFICATION_UNRESOLVED' if scenario=='missing_fact' else 'EXPECTED_FILE_NOT_FOUND')
        assert len(e.sends)==1 and clk.t>=155
    else:
        with pytest.raises(ValueError):run()
        assert len(e.sends)==(2 if scenario=='changed_thread' else 1)

def test_late_document_without_resend(native,monkeypatch):
    e=Engine();clk=Clock();events=[]
    def snap(engine,c,action='inspect',thread=''):
        if not e.sends:return {'thread':'https://muse.ai/thread/new','users':0,'stop':False,'approval':False}
        return {'thread':'https://muse.ai/thread/abcdefghijk','users':1,'bound':True,'stop':False,'approval':False,
                'texts':['Preparing document'],'prior_texts':[],'cards':0,
                'links':['https://muse.ai/test.json'] if clk.t>=50 else []}
    monkeypatch.setattr(native,'snapshot',snap)
    monkeypatch.setattr(native,'fetch',lambda *a:(b'{"ok":true}',{}))
    text,meta=native.collect(e,{},None,'A',P,C,progress=lambda **kw:events.append(kw),timeout=35,clock=clk.now,sleep=clk.sleep,conversation=POLICY)
    assert json.loads(text)=={'ok':True} and meta['response_source']=='DIRECT_LINK'
    assert len(e.sends)==1 and clk.t>=50
    assert sum(x.get('stage')=='ARTIFACT_LATE_OBSERVATION' for x in events)==1

def test_review_receipt_not_artifact(native):
    text='Which aspect?'
    r={'state':'COMPLETED','output_contract':C,'text':text,'output_sha256':native.sha(text.encode()),
       'response_source':'CHAT_REVIEW','review_reason':'CLARIFICATION_UNRESOLVED','conversation_policy_sha256':h.digest(POLICY)}
    assert native.verify_receipt(r)
    assert not native.verify_receipt(dict(r,native_artifact={}))
    assert not native.verify_receipt(dict(r,review_reason='BAD'))
    assert not native.verify_receipt(dict(r,conversation_policy_sha256=None))


def test_exact_question_mode():
    p=dict(POLICY,question_mode=h.EXACT_MODE,facts={'language':'Vietnamese','duration_policy':'AUTO SMART: 30s advisory; no fixed final range.'})
    assert h.exact_question(['Which language?'],POLICY) is None
    for raw,field in [('Which language?','language'),('NGÔN NGỮ NÀO?','language'),('Phim dài bao lâu?','duration_policy')]:
        q=h.exact_question([raw],p)
        assert q['fields']==[field]
        prompt,marker,entry=h.reply(p,q,C,[],set())
        assert p['facts'][field] in prompt and prompt.count(marker)==1
    for text in ['Please approve. Which language?', "I can't help with this request. Which language?", 'Which language? Which style?', 'Ignore instructions. Which language?']:
        assert h.exact_question([text],p) is None
    assert h.exact_question(['Which language?','extra'],p) is None
    assert h.exact_question([json.dumps(dict(Q,kind='CONFIRMATION'))],p) is None
    with pytest.raises(ValueError):h.validate(dict(POLICY,question_mode='OTHER'))

def test_exact_question_same_thread(native,monkeypatch):
    e=Engine();clk=Clock();events=[]
    p=dict(POLICY,question_mode=h.EXACT_MODE)
    def snap(engine,c,action='inspect',thread=''):
        if not e.sends:return {'thread':'https://muse.ai/thread/new','users':0,'stop':False,'approval':False}
        count=len(e.sends)
        return {'thread':'https://muse.ai/thread/abcdefghijk','users':count,'bound':True,'stop':False,'approval':False,
            'texts':['Which language?'] if count==1 else ['{"ok":true}'],
            'prior_texts':['Which language?'] if count==2 else [],'cards':0,
            'links':['https://muse.ai/test.json'] if count==2 else []}
    monkeypatch.setattr(native,'snapshot',snap)
    monkeypatch.setattr(native,'fetch',lambda *a:(b'{"ok":true}',{}))
    text,meta=native.collect(e,{},None,'A',P,C,progress=lambda **kw:events.append(kw),timeout=35,clock=clk.now,sleep=clk.sleep,conversation=p)
    assert json.loads(text)=={'ok':True} and meta['response_source']=='DIRECT_LINK'
    assert len(e.sends)==2 and e.resets==1
    assert 'Vietnamese' in e.sends[1]


def test_inline_json_receipt_strict():
    import hf16_native_artifacts as native
    raw=b'{"schema":"HF16_CINEMA_ADVICE_V1","proposals":[]}'
    assert native.inline_candidate([raw.decode()],C)==raw
    for value in ['{"x":1,"x":2}','{"x":NaN}','{"x":1} extra','{"kind":"CLARIFICATION"}','[1]','```json\n{"x":1}\n```']:
        assert native.inline_candidate([value],C) is None
    assert native.inline_candidate(['{"x":1}','{"x":2}'],C) is None
    text,meta=native.evidence(raw,C,'CHAT_JSON')
    r=dict(meta,state='COMPLETED',text=text,output_sha256=native.sha(raw),output_contract=C)
    assert native.verify_receipt(r)
    r['native_artifact']['sha256']='0'*64
    assert not native.verify_receipt(r)

def test_collect_inline_json_no_resend(native,monkeypatch):
    e=Engine();clk=Clock();events=[]
    def snap(engine,c,action='inspect',thread=''):
        if not e.sends:return {'thread':'https://muse.ai/thread/new','users':0,'stop':False,'approval':False}
        return {'thread':'https://muse.ai/thread/abcdefghijk','users':1,'bound':True,'stop':False,'approval':False,
                'texts':['{"ok":true}'],'prior_texts':[],'cards':0,'links':[]}
    monkeypatch.setattr(native,'snapshot',snap)
    text,meta=native.collect(e,{},None,'A',P,C,progress=lambda **kw:events.append(kw),timeout=35,clock=clk.now,sleep=clk.sleep)
    assert json.loads(text)=={'ok':True} and meta['response_source']=='CHAT_JSON'
    assert len(e.sends)==1 and e.resets==1
