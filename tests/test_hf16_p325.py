import io,json,zipfile,hashlib
from pathlib import Path
import pytest
from app import skill_downloader as lib,skill_intelligence as intel,hf16_skill_pro as skill,hf16_p323 as core
from test_hf16_p324 import MIT,REPO,COMMIT,archive,Session,Response

@pytest.fixture
def one(monkeypatch):
    item=lib.item_for(Path('/nonexistent'),REPO)
    monkeypatch.setattr(lib.old,'registry',lambda pro=False:[item]);return item

def install(home,item,docs,manual=False):
    return lib.install(home/'github_skills',item,{'LICENSE':MIT,**docs},None if manual else COMMIT,'TEST',manual=manual)

def test_full_library_and_budget(tmp_path,one):
    docs={f'unlinked/technique{i}.md':f'Unique dramatic screenplay conflict dialogue technique number {i}.'.encode() for i in range(82)}
    m=install(tmp_path,one,docs);assert m['eligible_markdown']==82 and m['library_schema']==2
    cache=tmp_path/'github_skills';assert len(lib.load_version(cache,REPO)[1])==83
    assert len(list((cache/'_intelligence').rglob('*.json')))==82
    cap=skill.capsule('SCREENPLAY',tmp_path,context={'idea':'conflict dialogue'})
    assert cap['retrieval']['indexed_documents']==82 and cap['retrieval']['selected_sections']>0
    assert cap['text_bytes']<=68000 and all(core.sha(r['text'].encode())==r['text_sha256'] for r in cap['references'])
    assert len(lib.load_version(cache,REPO)[1])==83

def test_new_repo_content_routing(tmp_path,one):
    cache=tmp_path/'github_skills';new=lib.add_repo(cache,'new/unknown',['screenplay'])
    item=lib.item_for(cache,new);install(tmp_path,item,{'unknown.md':b'Camera cinematography lens focus tracking dolly aperture framing eyeline.','another.md':b'Foley music audio sound voice mixing silence score.'})
    a=skill.capsule('SHOT_DIRECTION',tmp_path);b=skill.capsule('MUSIC_SPOTTING',tmp_path)
    assert any(x.get('path')=='unknown.md' and x.get('source')==new for x in a['references'])
    assert any(x.get('path')=='another.md' and x.get('source')==new for x in b['references'])

def test_context_ranking_and_exact_sections(tmp_path,one):
    content=('## A\n\n'+('Dialogue subtext suspense detective interrogation witness.\n\n'*250)+'## B\n\n'+('Dialogue comedy banter playful punchline.\n\n'*250)).encode()
    install(tmp_path,one,{'SKILL.md':content,'extra.md':b'Dialogue comedy banter playful punchline.'})
    cache=tmp_path/'github_skills';roles={'dialogue','screenplay'}
    a,_,_=intel.rank(cache,'SCREENPLAY',roles,{'idea':'detective interrogation witness suspense'});b,_,_=intel.rank(cache,'SCREENPLAY',roles,{'idea':'comedy banter playful punchline'})
    assert a and b and 'detective' in a[0]['text'] and 'comedy' in b[0]['text']
    for x in a:
        if x['info']['path']=='SKILL.md':
            start,end=x['info']['char_range'];assert content.decode()[start:end]==x['text'];assert len(x['text'].encode())<=intel.MAX_SECTION

def test_multilevel_links(tmp_path,one):
    install(tmp_path,one,{'SKILL.md':b'Screenplay [a](ref/a.md)','ref/a.md':b'Dialogue [b](../deep/b.md)','deep/b.md':b'Dialogue dramatic conflict'})
    rows,_,_=intel.rank(tmp_path/'github_skills','SCREENPLAY',{'screenplay','dialogue'})
    a=next(x for x in rows if x['info']['path']=='ref/a.md');assert a['info']['linked_documents']==['deep/b.md']
    assert any(x['info']['path']=='deep/b.md' for x in rows)

def test_duplicate_content_not_injected_twice(tmp_path,one):
    raw=b'Dialogue conflict and dramatic story beats.';install(tmp_path,one,{'a.md':raw,'b.md':raw})
    c=skill.capsule('SCREENPLAY',tmp_path);assert sum(x['text']==raw.decode() for x in c['references'])==1;assert c['retrieval']['omitted_counts']['DUPLICATE_SECTION']==1

def test_old_cache_expands_without_loss(tmp_path,one):
    cache=tmp_path/'github_skills';lib.start(cache);lib.run(cache,session=Session([Response(archive())]));m,d=lib.load_version(cache,REPO);m.pop('library_schema');lib.write(lib.parent(cache,REPO)/COMMIT/'SOURCE.json',m)
    lib.start(cache,expand=True);lib.run(cache,session=Session([Response(archive(extra={'root/unlinked.md':b'New dialogue craft'}))]));m2,d2=lib.load_version(cache,REPO);assert m2['library_schema']==2 and all(d2[k]==v for k,v in d.items()) and 'unlinked.md' in d2

def test_full_manual_preferred_over_partial_original(tmp_path,one):
    install(tmp_path,one,{'SKILL.md':b'Dialogue story'});install(tmp_path,one,{'SKILL.md':b'Dialogue story','new.md':b'Camera lens shot framing'},manual=True)
    cache=tmp_path/'github_skills';m,_,orig,manual=lib.active_version(cache,REPO);assert m['status']=='USER_SUPPLIED' and orig and manual
    cap=skill.capsule('SHOT_DIRECTION',tmp_path);assert any(x.get('path')=='new.md' and x.get('status')=='USER_SUPPLIED_TEXT' for x in cap['references'])

def tree_entry(path,b):return {'path':path,'type':'blob','mode':'100644','size':len(b),'sha':hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()}

def test_selective_download_after_archive_limit(tmp_path,one,monkeypatch):
    monkeypatch.setattr(lib,'resolve_head',lambda *a:COMMIT)
    docs={'LICENSE':MIT,'SKILL.md':b'Screenplay dialogue','references/writer.md':b'Dramatic conflict'}
    tree={'tree':[tree_entry(p,b) for p,b in docs.items()]+[tree_entry('big.mp4',b'video')],'truncated':False}
    # force remote archive limit, then tree + verified text; no actual media transfer
    original=lib.get
    def get(session,url,**kw):
        if 'codeload' in url:raise lib.ArchiveLimit('too large')
        return original(session,url,**kw)
    monkeypatch.setattr(lib,'get',get)
    s=Session([Response(json.dumps(tree).encode()),Response(MIT),Response(docs['SKILL.md']),Response(docs['references/writer.md'])]);result=lib.fetch(s,one,token='FAKE_TOKEN');assert result[0]==docs and result[2]=='GITHUB_SELECTIVE_BLOB_VERIFIED';assert all('big.mp4' not in u for u,_ in s.calls);assert all('Authorization' not in kw['headers'] for u,kw in s.calls if 'raw.githubusercontent' in u)

def test_selective_blob_mismatch_rejected(one,monkeypatch):
    monkeypatch.setattr(lib,'resolve_head',lambda *a:COMMIT);tree={'tree':[tree_entry('LICENSE',MIT),tree_entry('SKILL.md',b'hello')]}
    with pytest.raises(ValueError,match='Git blob hash'):lib.selective_fetch(Session([Response(json.dumps(tree).encode()),Response(MIT),Response(b'wrong')]),one)

def test_license_override_not_imported(tmp_path,one):
    m=install(tmp_path,one,{'SKILL.md':b'Dialogue','nested/LICENSE':b'All rights reserved','nested/secret.md':b'Do not use'})
    assert 'nested/secret.md' in m['missing_paths'] and 'nested/secret.md' not in m['files']

def test_manual_big_archive_text_only(tmp_path,one,monkeypatch):
    # simulates remote compressed cap, but local ZIP is opened on disk and only text is read.
    monkeypatch.setattr(lib,'MAX_ARCHIVE',128);path=tmp_path/'repo.zip';path.write_bytes(archive(extra={'root/media.mp4':b'x'*1000}));m=lib.import_local(tmp_path/'github_skills',REPO,path);assert m['eligible_markdown']==2 and not any(x.endswith('.mp4') for x in m['files'])

def test_feedback_requires_receipt_and_independent_jobs(tmp_path,one):
    install(tmp_path,one,{'SKILL.md':b'Dialogue natural subtext conflict'});c=skill.capsule('SCREENPLAY',tmp_path);ref=next(x for x in c['references'] if x.get('path')=='SKILL.md');receipt=core.skill_receipt(c,json.dumps(c,sort_keys=True,ensure_ascii=False,separators=(',',':')))
    job={'skill_capsule':c,'skill_delivery':receipt,'result':{'id':'a'*32,'project':'P','state':'COMPLETED'}};cache=tmp_path/'github_skills'
    for _ in range(2):intel.record_feedback(cache,job,ref['id'],'HELPFUL','Human review')
    assert not intel.feedback_scores(cache,'SCREENPLAY')
    job['result']['id']='b'*32;intel.record_feedback(cache,job,ref['id'],'HELPFUL','Another human review');assert intel.feedback_scores(cache,'SCREENPLAY')[ref['text_sha256']]>0
    with pytest.raises(ValueError):intel.record_feedback(cache,job,'fake','HELPFUL','Invalid')
    assert not intel.feedback_scores(cache,'SHOT_DIRECTION')

def test_index_tamper_does_not_deliver_modified_source(tmp_path,one):
    install(tmp_path,one,{'SKILL.md':b'Dialogue original'});(lib.parent(tmp_path/'github_skills',REPO)/COMMIT/'SKILL.md').write_bytes(b'Dialogue altered')
    c=skill.capsule('SCREENPLAY',tmp_path);assert not any(x.get('source')==REPO for x in c['references'])

def test_provider_integration_not_selected(tmp_path,one):
    install(tmp_path,one,{'SKILL.md':b'Camera composition framing','tool-matrix.md':b'Camera Seedance API parameter commands'})
    c=skill.capsule('SHOT_DIRECTION',tmp_path);assert not any(x.get('path')=='tool-matrix.md' for x in c['references'])

def test_enqueue_new_source_keeps_pending_and_cooldown(tmp_path,one,monkeypatch):
    monkeypatch.setattr(lib,'now',lambda:1000.0);lib.start(tmp_path);s=lib.state(tmp_path);s['due']=2000;lib.write(tmp_path/'download_queue.json',s)
    repo=lib.add_repo(tmp_path,'new/repo',sorted(lib.ROLES));s=lib.enqueue(tmp_path,repo);assert s['pending']==[REPO,'new/repo'] and s['due']==2000 and not lib.due(tmp_path)

def test_outbound_gpt_transport_has_exact_adaptive_capsule(tmp_path,one):
    from app.hf15_auto import GPTTransport
    raw=b'Film dialogue, natural banter and character conflict.';install(tmp_path,one,{'SKILL.md':raw})
    class Client:
        def catalog(self):return {'api_submissions':True,'paused':False,'gateway_id':'g'},[{'id':'a','connected':True,'models':[['m','M']]}],[]
        def call(self,path,body=None):
            if path=='/health':return {'gateway_id':'g'}
            if path=='/jobs':self.body=body;return {'job_id':'a'*32}
            return {'id':'a'*32,'account':'a','model':'m','project':'P','kind':'TEXT','state':'COMPLETED','answer':'{}'}
    c=Client();g=GPTTransport(c,'a','m','high','P',tmp_path/'hf16'/'P'/'gpt');g.run('SCRIPT_DOCTOR',{'scene':'natural banter conflict'},'Review dialogue')
    record=json.loads(next(g.folder.glob('hf15_*.json')).read_text(encoding='utf-8'));cap=record['skill_capsule'];assert raw.decode() in c.body['prompt'];assert record['skill_delivery']['present_in_outbound_prompt'];assert cap['retrieval']['indexed_documents']==1
    assert cap['task']=='SCRIPT_DOCTOR' and cap['text_bytes']<=68000

def test_v86_gateway_request_prompt_accepts_new_capsule(tmp_path,one,monkeypatch):
    import sys
    from pathlib import Path
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'gateway_gpt2api'))
    from gateway_core import workflow,request_prompt,read_zip
    from test_gateway_hf10 import req,package
    raw=b'Film screenplay character dialogue tension.';install(tmp_path,one,{'SKILL.md':raw});cap=skill.capsule('SCREENPLAY',tmp_path)
    r,m,t=req();f=read_zip(r);f.pop('manifest.json');f['context/research_evidence.json']={'schema':'HF16_RESEARCH_V1','project_id':'P1','request_id':'R1','base_revision':2,'status':'NOT_REQUIRED','plan':{'required':False},'facts':[],'sources':[]};f['context/hf16_skill_capsule.json']=cap
    wf=workflow((Path(__file__).resolve().parents[1]/'workflows'/'GPT2API_V86.zip').read_bytes());prompt=request_prompt(package(m,f),wf)[2];assert raw.decode() in prompt
