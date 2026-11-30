"""Read-only local P2 status. Never calls a provider, retries, or modifies receipts."""
import argparse,json,re
from pathlib import Path
from .cp07_native_monitor import load
from .cp07_unified_router import digest,require_id,RouteError
from .cp07_package_pro import validate_plan
from .cp07_package_direction import task_id,TASKS,VERSION
from . import gpt_gateway_link as link
HEX=re.compile(r'[a-f0-9]{64}\Z')

def require(ok,code):
    if not ok:raise RouteError(code)

def inspect_plan(home,pid,sha):
    home=Path(home).resolve();pid=require_id(pid)
    require(isinstance(sha,str) and HEX.fullmatch(sha),'P2_STATUS_PLAN_ID')
    folder=home/'diagnostics'/'cp07_package_pro'/pid/sha
    plan=load(folder/'PLAN.json',4*1024*1024);validate_plan(plan)
    require(plan['sha256']==sha and plan['identity']['project_id']==pid,'P2_STATUS_PLAN_SCOPE')
    from .cp07_studio_candidate import verified_checkpoint
    owner,rec=verified_checkpoint(home,pid)
    ident=plan['identity']
    require(all(rec[k]==ident[k] for k in ('project_id','request_id','base_revision','request_sha256'))
            and owner['sha256']==ident['owner_sha256'] and rec.get('terminal_refusal')==ident['refusal'],
            'P2_STATUS_CHECKPOINT_CHANGED')
    binding=load(folder/'P2'/'BINDING.json')
    require(binding.get('schema')==VERSION and binding.get('plan_sha256')==sha
            and binding.get('original_refusal')==ident['refusal']
            and isinstance(binding.get('resources_sha256'),str) and HEX.fullmatch(binding['resources_sha256']),
            'P2_STATUS_BINDING')
    return plan

def status(home,pid,sha):
    from .hf16_ai_router import outcome
    from .hf15_auto import hash_obj
    home=Path(home).resolve();plan=inspect_plan(home,pid,sha)
    router=home/'hf16'/pid/'unified_text_v1'
    transport=home/'hf16'/pid/'runtime_studio'/'muse'
    rows=[];evidence={};terminal=False
    for i,s in enumerate(plan['stages']):
        tid=task_id(plan,i);task=TASKS[s['kind']];p=router/(tid+'.json')
        row={'stage_id':s['stage_id'],'task':task,'task_id':tid,'state':'NOT_STARTED'}
        if p.exists():
            r=load(p)
            require(r.get('schema')=='CP07_UNIFIED_TEXT_V1' and r.get('task_id')==tid
                    and r.get('plan',{}).get('task')==task and r['plan'].get('mode')=='MUSE ONLY',
                    'P2_STATUS_ROUTER_SCOPE')
            row['state']=r.get('state','UNKNOWN')
            if row['state']=='COMPLETED':
                value=load(router/(tid+'.result.json'),4*1024*1024)
                require(digest(value)==r.get('result_sha256'),'P2_STATUS_RESULT_HASH')
                row['result_sha256']=r['result_sha256']
            elif row['state']=='REFUSED':
                terminal=True
                jid=r.get('refusal_job_id')
                require(isinstance(jid,str) and HEX.fullmatch(jid) and r.get('provider')=='MUSE','P2_STATUS_JOB_ID')
                t=load(transport/(jid+'.json'),4*1024*1024)
                prompt=t.get('outbound_prompt');response=t.get('text')
                require(isinstance(prompt,str) and isinstance(response,str) and t.get('id')==jid
                        and t.get('provider')=='MUSE' and t.get('task')==task
                        and t.get('state')=='COMPLETED' and t.get('cleanup_pending') is not True
                        and t.get('safe_retry') is False and outcome(t)=='REFUSED'
                        and link.sha(prompt.encode())==t.get('prompt_sha256')
                        and link.sha(response.encode())==t.get('output_sha256')==r.get('refusal_output_sha256')
                        and hash_obj({'project':pid,'task':task,'prompt_sha256':t['prompt_sha256'],
                                      'account':None,'protocol':'HF16_TEXT_V1'})==jid,
                        'P2_STATUS_REFUSAL_INTEGRITY')
                row.update(job_id=jid,prompt_bytes=len(prompt.encode()),prompt_sha256=t['prompt_sha256'],
                           output_sha256=t['output_sha256'],attempt=t.get('attempt'),
                           send_boundary=t.get('send_boundary'),safe_retry=False,
                           response=response,reason='NOT_PROVIDED_BY_PROVIDER')
                evidence[tid]={'prompt':prompt,'response':response}
            else:terminal=True
        rows.append(row)
    return {'project_id':pid,'plan_sha256':sha,'stages':rows,
            'status':'TERMINAL_REVIEW_REQUIRED_NO_RESEND' if terminal else 'LOCAL_STATUS_ONLY',
            'original_refusal_preserved':True,'jobs_submitted':0,'gateway_requests':0,
            'production_authorized':False},evidence

def collect(home,pid,add,missing):
    root=Path(home).resolve()/'diagnostics'/'cp07_package_pro'/require_id(pid)
    if not root.is_dir():return
    for folder in sorted(root.iterdir())[:20]:
        if folder.is_symlink() or not folder.is_dir() or not HEX.fullmatch(folder.name):continue
        if not (folder/'P2'/'BINDING.json').is_file():continue
        try:
            report,evidence=status(home,pid,folder.name)
            prefix='cp07/package_pro/'+folder.name+'/'
            add(prefix+'status.json',report)
            for tid,ev in evidence.items():
                add(prefix+tid+'/prompt.txt',ev['prompt'].encode())
                add(prefix+tid+'/response.txt',ev['response'].encode())
        except (OSError,ValueError,KeyError,TypeError,AttributeError,OverflowError):
            missing.append('cp07/package_pro/'+folder.name+' — unverified local evidence')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--home',required=True,type=Path);p.add_argument('--project',required=True)
    p.add_argument('--plan-sha256',required=True)
    a=p.parse_args()
    report,_=status(a.home,a.project,a.plan_sha256)
    print(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=='__main__':main()
