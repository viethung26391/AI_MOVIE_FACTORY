import ast,json,subprocess,shutil
from pathlib import Path
from types import SimpleNamespace
import pytest
import test_native as t
n=t.n
ROOT=Path(__file__).resolve().parents[1]

def engine_class():
    tree=ast.parse((ROOT/'engine_patched.py').read_bytes())
    engine=next(x for x in tree.body if isinstance(x,ast.ClassDef) and x.name=='MuseEngine')
    names={'_SEND_BUTTON_JS','_SEND_DISABLED_JS','_CLICK_SEND_JS','_click_send_exact','_send'}
    body=[x for x in engine.body if (isinstance(x,ast.FunctionDef) and x.name in names) or (isinstance(x,ast.Assign) and any(isinstance(k,ast.Name) and k.id in names for k in x.targets))]
    engine.body=body
    ns={'json':json}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[engine],type_ignores=[])),'engine.py','exec'),ns)
    return ns['MuseEngine']

@pytest.mark.parametrize('case,expected,clicks',[('exact','clicked',1),('short','prompt-mismatch',0),('different','prompt-mismatch',0),('focus','prompt-mismatch',0),('disabled','disabled',0),('missing','no-button',0)])
def test_exact_js(case,expected,clicks):
    node=shutil.which('node')
    if not node:pytest.skip('Node not installed; browser JS tested separately in development')
    e=engine_class()();prompt='Việt Nam\nLine 2: "quoted" 💡'
    def evaluate(script):
        prefix='''let clicks=0; const expected=%s; const mode=%s;
const button={disabled:mode==='disabled',getClientRects:()=>[1],closest:()=>null,matches:()=>false,getAttribute:k=>k==='aria-label'?'Send':'',click:()=>{clicks++}};
const parent={querySelectorAll:()=>mode==='missing'?[]:[button],matches:()=>true};
const ta={value:mode==='short'?expected.slice(0,8):mode==='different'?expected+' ':expected,parentElement:parent,matches:s=>s==='textarea',getClientRects:()=>[1]};
const document={activeElement:mode==='focus'?null:ta,querySelector:()=>ta,body:{}};const getComputedStyle=()=>({visibility:'visible'});
'''%(json.dumps(prompt),json.dumps(case))
        code=prefix+'const result='+script+';console.log(JSON.stringify({result,clicks}));'
        out=json.loads(subprocess.check_output([node,'-e',code]));assert out['clicks']==clicks;return out['result']
    e.page=SimpleNamespace(js=evaluate)
    assert e._click_send_exact(prompt)==expected

def test_interim_text_then_document(monkeypatch):
    e=t.Engine();clock=t.Clock()
    def snap(*a,**kw):
        if clock.t==0:return t.snap(thread='https://muse.ai/thread/new',users=0,bound=False,cards=0,texts=[])
        return t.snap(cards=int(clock.t>=90),texts=['Preparing draft'] if clock.t<90 else ['Preparing draft','Document ready'])
    monkeypatch.setattr(n,'snapshot',snap);monkeypatch.setattr(n,'download',lambda *a:b'[1]')
    text,meta=n.collect(e,{},None,'A',t.PROMPT,t.C,timeout=150,clock=clock.now,sleep=clock.sleep)
    assert json.loads(text)==[1] and clock.t>=90 and e.calls.count('send')==1

def test_refusal_still_terminal(monkeypatch):
    e,invoke=t.run(monkeypatch,t.snap(texts=["I can't help with this request",'Document card'],cards=1))
    monkeypatch.setattr(n,'download',lambda *a:pytest.fail('refusal is terminal'))
    assert invoke()[1]=={'response_source':'CHAT_REFUSAL'}
    assert e.calls.count('send')==1

def test_prompt_mismatch_never_receives(monkeypatch):
    e=t.Engine();e._send=lambda *a,**k:'prompt-mismatch'
    monkeypatch.setattr(n,'snapshot',lambda *a,**k:t.snap(thread='https://muse.ai/thread/new',users=0,bound=False,cards=0,texts=[]))
    with pytest.raises(ValueError,match='ARTIFACT_PROMPT_MISMATCH'):n.collect(e,{},None,'A',t.PROMPT,t.C)
