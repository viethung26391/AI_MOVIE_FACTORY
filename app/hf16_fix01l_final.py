"""Size-bounded final review using the existing Muse transport and HF12 proxy.
Proxy reviews never claim full-film independent verification, and never overwrite source.
"""
from pathlib import Path
import uuid
from . import hf12_director as d,hf15_auto as a
from .gpt_gateway_link import load,save
from .media import file_sha256
from .providers import ProviderError


def validate_report(att,obj):
    if not isinstance(obj,dict) or obj.get('sha256')!=att['sha256'] or obj.get('status') not in ('PASS','REPAIR','UNCERTAIN') or not isinstance(obj.get('issues'),list):raise ValueError('Invalid final Muse review')
    for x in obj['issues']:
        if not isinstance(x,dict) or type(x.get('start_ms')) is not int or type(x.get('end_ms')) is not int or not 0<=x['start_ms']<x['end_ms']<=att['duration_ms'] or not isinstance(x.get('observation'),str):raise ValueError('Invalid final issue')
    return obj


def proxy_set(att,folder):
    root=Path(folder)/('final_proxy_'+att['sha256']);ref=root/'proxy.json'
    if not root.exists():
        temp=root.with_name(root.name+'_building_'+uuid.uuid4().hex)
        try:d.proxy(att['path'],temp,max_bytes=30_000_000,chunk_seconds=60,overlap=5);temp.replace(root)
        finally:
            if temp.exists():
                import shutil
                shutil.rmtree(temp)
    data=load(ref);last=0
    if data['source_sha256']!=att['sha256'] or data['source_duration_ms']!=att['duration_ms']:raise ValueError('Proxy source mismatch')
    for x in data['chunks']:
        if Path(x['file']).name!=x['file'] or not 0<=x['start_ms']<=last<x['end_ms']<=att['duration_ms']:raise ValueError('Proxy coverage mismatch')
        path=root/x['file']
        if path.stat().st_size>40*1024*1024 or file_sha256(path)!=x['sha256']:raise ValueError('Proxy asset mismatch')
        last=x['end_ms']
    if last!=att['duration_ms']:raise ValueError('Proxy incomplete coverage')
    return root,data


def segmented_review(att,muse,folder,notify=lambda _:None):
    root,data=proxy_set(att,folder);issues=[];reports=[]
    for i,c in enumerate(data['chunks']):
        if getattr(muse,'stop',None) is not None and muse.stop.is_set():raise ValueError('Safe stop before final segment')
        context={'attachment_sha256':c['sha256'],'duration_ms':c['actual_duration_ms'],'source_sha256':att['sha256'],'source_start_ms':c['start_ms'],'source_end_ms':c['end_ms'],'segment':i+1,'total':len(data['chunks'])}
        prompt=('FIX01K_CONTEXT_V1\nReview this actual compressed final-film segment independently for cut seams, audio, audiovisual synchronization, pacing and local continuity. Do not claim to have seen the entire movie or verified script without a script. Use segment-local millisecond offsets. Return JSON sha256, status PASS|REPAIR|UNCERTAIN, issues [{start_ms,end_ms,observation}]. No guessing.\n'+a.canonical(context))
        notify('Muse Final QC · phân đoạn '+str(i+1)+'/'+str(len(data['chunks'])))
        try:
            raw,_=muse.run(root/c['file'],prompt,'ANALYSIS',root)
            result=validate_report({'sha256':c['sha256'],'duration_ms':c['actual_duration_ms']},a.parse_json(raw))
        except (ValueError,ProviderError) as ex:
            if getattr(muse,'stop',None) is not None and muse.stop.is_set():raise
            # Invalid/foreign report is never accepted as evidence. No fresh retry here.
            result={'sha256':c['sha256'],'status':'UNCERTAIN','issues':[],'origin':'REPORT_UNAVAILABLE_OR_REJECTED','reason':str(ex)[:200]}
        reports.append({'segment':i+1,'source_start_ms':c['start_ms'],'source_end_ms':c['end_ms'],'report':result})
        for issue in result['issues']:
            start=c['start_ms']+issue['start_ms'];end=min(c['end_ms'],c['start_ms']+issue['end_ms'])
            if start<end:issues.append(dict(issue,start_ms=start,end_ms=end,segment=i+1))
    if file_sha256(att['path'])!=att['sha256']:raise ValueError('Source changed during final QC')
    obj={'sha256':att['sha256'],'status':'REPAIR' if any(x['report']['status']=='REPAIR' for x in reports) else 'UNCERTAIN','issues':issues,'origin':'SEGMENTED_PROXY_REVIEW_NOT_FULL_FILM','segments':reports,'note':'Segment observations only; global continuity, original resolution, and script fidelity not independently verified.'}
    save(root/'review.json',obj);return obj
