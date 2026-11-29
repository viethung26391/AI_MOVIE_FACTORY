"""P3.2.2: immutable screenplay snapshot for advisory review, never a production mutation."""
from pathlib import Path
import hashlib,json,io,zipfile
from html import escape
from . import gpt_gateway_link as link,hf14_policy as policy


def snapshot(store,pid,proposal):
    row=store.one('SELECT * FROM proposals WHERE project_id=? AND id=?',(pid,proposal))
    link.require(row and row['status'] in ('STAGED','APPLIED'),'Chọn kịch bản đã nhập hoặc bản nháp STAGED hợp lệ.')
    project=store.project(pid);link.require(project,'PROJECT_MISSING')
    plan=json.loads(row['data']);link.require(plan.get('project_id')==pid and plan.get('request_id')==row['request_id'] and plan.get('base_revision')==row['base_revision'],'PROPOSAL_IDENTITY_MISMATCH')
    script,doc_sha,state=policy.screenplay(store,pid,proposal)
    # Review the applied proposal itself, not a potentially stale GPT checkpoint.
    plan={k:v for k,v in plan.items() if not k.startswith('_')}
    link.require(isinstance(plan.get('scenes'),list) and isinstance(plan.get('shots'),list),'SCREENPLAY_STRUCTURE_MISSING')
    return {'identity':{'project_id':pid,'request_id':row['request_id'],'base_revision':row['base_revision'],'proposal_id':proposal,'current_revision':project['revision'],'proposal_state':state,'scope':'IMPORTED_PROPOSAL_SNAPSHOT_NOT_MEDIA'},'script_sha256':doc_sha,'plan':plan,'screenplay':script}


def draft_snapshot(rec,pid,revision):
    link.require(rec and rec.get('state')=='DRAFT_READY' and rec.get('project_id')==pid and rec.get('base_revision')==revision,'Chưa có bản nháp đã kiểm định hoặc kịch bản đã nhập.')
    raw=Path(rec['result_path']).read_bytes();link.require(link.sha(raw)==rec['result_sha256'],'DRAFT_CHANGED');m=link.inspect(raw,'PRODUCTION_PACKAGE')
    link.require(all(m[k]==rec[k] for k in ('project_id','request_id','base_revision')),'DRAFT_REQUEST_MISMATCH')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:plan=json.loads(z.read('result.json'));script=z.read('script/screenplay.md').decode()
    return {'identity':{k:m[k] for k in ('project_id','request_id','base_revision')}|{'current_revision':revision,'proposal_state':'DRAFT_READY','scope':'VALIDATED_UNIMPORTED_DRAFT','package_sha256':link.sha(raw)},'script_sha256':link.sha(script.encode()),'plan':plan,'screenplay':script}


def digest(snap):return link.sha(json.dumps(snap,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode())


def report_path(home,snap):
    pid=snap['identity']['project_id'];link.require(link.ID.fullmatch(pid),'INVALID_PROJECT')
    return Path(home)/'hf16'/pid/'script_doctor'/('SCRIPT_DOCTOR_'+digest(snap)+'.json')


def evidence_context(home,snap):
    from . import hf16_research as research
    identity=snap['identity'];root=Path(home).resolve();matches=[]
    from .cp07_studio_remaining import evidence_paths
    for p in evidence_paths(home,identity['project_id'],identity['request_id']):
        if p.is_symlink() or root not in p.resolve().parents or p.stat().st_size>12_000_000:continue
        try:
            pack=link.load(p)
            if any(pack.get(k)!=identity[k] for k in ('project_id','request_id','base_revision')):continue
            research.validate_pack(pack,identity)
            raw=p.parent/'REQUEST.zip'
            if not raw.is_file() or link.sha(raw.read_bytes())!=pack['request_sha256']:continue
            h=research.hash_obj(pack);audits=[]
            for a in p.parent.glob('FACT_AUDIT_*.json'):
                if a.is_symlink() or a.stat().st_size>2_000_000:continue
                report=link.load(a)
                if report.get('evidence_sha256')==h:audits.append(report)
            ids={f['source_id'] for f in pack['facts']}
            sources=[s for s in pack['sources'] if s['id'] in ids]
            matches.append({'status':pack['status'],'pack_sha256':h,'source_count':len(pack['sources']),'facts':pack['facts'],'sources':sources,'audit_history':audits,'limitations':'Stored source evidence and prior AI review, not independent certification. Audit applies only to its recorded result hash.'})
        except (ValueError,KeyError,TypeError,OSError,link.LinkError):continue
    if not matches:return {'status':'NO_MATCHING_VERIFIED_PACK','limitations':'No source verification possible. Do not invent or claim factual errors solely from missing evidence.'}
    if len({m['pack_sha256'] for m in matches})!=1:return {'status':'AMBIGUOUS_PACK','limitations':'Multiple different matching packs; no automatic selection.'}
    return matches[0]


def v86_report_path(home,snap):
    p=report_path(home,snap);return p.with_name(p.stem+'_V86.json')


def doctor(snap,gpt,home,refresh=False):
    # All current-version legacy and unified reviewers share one snapshot lock.
    from filelock import FileLock
    path=report_path(home,snap)
    path.parent.mkdir(parents=True,exist_ok=True)
    with FileLock(str(path)+'.review.lock',timeout=0):
        return _doctor_locked(snap,gpt,home,refresh)

def _doctor_locked(snap,gpt,home,refresh=False):
    key=digest(snap);plan=snap['plan'];old=report_path(home,snap);new=v86_report_path(home,snap)
    path=new if refresh or new.is_file() or not old.is_file() else old
    if path.is_file():
        out=link.load(path);link.require(out.get('snapshot_sha256')==key and out.get('identity')==snap['identity'] and out.get('status')=='ADVISORY_NOT_APPROVAL','SCRIPT_DOCTOR_CACHE_MISMATCH');validate_review(out['review'],plan);return out
    from .cp07_script_doctor_bridge import ScriptDoctorEndpoint, claim_review
    claim_review(home,snap,gpt)
    from .hf16_rules import capabilities,capability_registry
    evidence=evidence_context(home,snap)
    review=gpt.run('SCRIPT_DOCTOR',dict(snap,snapshot_sha256=key,research_evidence=evidence,capability_snapshot=capabilities(home),muse_model_capability=capability_registry(home)),'''Act as independent screenplay critic. Review only the supplied screenplay snapshot, not rendered media. Do not modify any script or locked dialogue. Evaluate hook, causality, dramatic stakes, emotional beats, dialogue, visual storytelling, pacing, production feasibility for Muse, and actual supplied skill references. Distinguish creative suggestions from factual issues requiring independent evidence. Review only stored evidence delivered here; identify unverifiable issues. Evaluate alternating speakers, expressive silence and variable planned edit intervals, without asserting untested Muse capability. Return one JSON object {"schema":"HF16_SCRIPT_DOCTOR_V1","summary_vi":"...","findings":[{"scene_key":"...","shot_key":"... or empty","severity":"NOTE or MAJOR","reason_vi":"...","suggestion_en":"..."}],"skill_usage":[{"reference_id":"...","technique":"...","applied_to":"..."}]}. Use exact plan keys. No media QC or approval claims.''')
    validate_review(review,plan)
    out={'schema':'HF16_SCRIPT_DOCTOR_SNAPSHOT_V1','snapshot_sha256':key,'identity':snap['identity'],'status':'ADVISORY_NOT_APPROVAL','review':review,'evidence':evidence,'skill_delivery':getattr(gpt,'last_skill_delivery',{}),'skill_audit':getattr(gpt,'last_skill_audit',[])}
    if isinstance(gpt,ScriptDoctorEndpoint):
        out['review_provider']=gpt.last_provider
        out['routing']='CP07_FIX02_P4C1'
    link.save(path,out);return out


def validate_review(review,plan):
    link.require(isinstance(review,dict) and review.get('schema')=='HF16_SCRIPT_DOCTOR_V1' and isinstance(review.get('summary_vi'),str) and isinstance(review.get('findings'),list) and len(review['findings'])<=100,'SCRIPT_DOCTOR_INVALID')
    scenes={x['key'] for x in plan['scenes']};shots={x['key']:x['scene_key'] for x in plan['shots']}
    for f in review['findings']:
        link.require(isinstance(f,dict) and f.get('scene_key') in scenes and (not f.get('shot_key') or shots.get(f['shot_key'])==f['scene_key']) and f.get('severity') in ('NOTE','MAJOR') and all(isinstance(f.get(k),str) and f[k].strip() for k in ('reason_vi','suggestion_en')),'SCRIPT_DOCTOR_FINDING_INVALID')


def sections(plan):
    """Preserve shot order and exact words; no auto translation or synthetic dialogue."""
    shots=plan.get('shots',[]);out=[]
    for s in plan.get('scenes',[]):
        lines={d.get('dialogue_id'):d for d in s.get('dialogues',[])}
        group=[]
        for sh in shots:
            if sh.get('scene_key')!=s.get('key'):continue
            a=sh.get('audio') or {};ids=a.get('dialogue_ids',[]) if isinstance(a,dict) else []
            group.append((sh,[lines.get(i,{'dialogue_id':i,'missing':True}) for i in ids]))
        out.append((s,group))
    return out


def html_text(v):
    if isinstance(v,dict):return '<br>'.join('<b>'+html_text(k)+'</b>: '+html_text(x) for k,x in v.items())
    if isinstance(v,list):return '<br>'.join(html_text(x) for x in v)
    return escape(str(v if v is not None else '—')).replace('\n','<br>')


def shot_html(scene,shot,lines,names):
    h=lambda x:html_text(x)
    parts=[f'<h2 style="color:#ab98e9">{h(shot.get("key"))} · {h(shot.get("estimated_seconds","—"))}s nguồn</h2>',f'<p>{h(scene.get("title",scene.get("key")))} · {h(scene.get("episode_id"))}</p>','<h3>Lời thoại nguyên văn / bản dịch đã cung cấp</h3>']
    from .hf16_dynamic import interval
    try:
        cut=interval(shot);parts.append('<p>Giữ dự kiến: '+h(cut['keep_in_ms'])+'–'+h(cut['keep_out_ms'])+' ms · '+h(cut['keep_ms'])+' ms · chưa đo media</p>')
    except (ValueError,KeyError,TypeError):pass
    if not lines:parts.append('<p>Không có ID thoại được gán trong audio.dialogue_ids. Xem kịch bản gốc nếu cần.</p>')
    for d in lines:
        if d.get('missing'):parts.append('<p>Thiếu dữ liệu thoại: '+h(d.get('dialogue_id'))+'</p>');continue
        speaker=names.get(d.get('speaker_key'),d.get('speaker_key','—'))
        parts.extend([f'<p style="color:#bca9ed"><b>{h(speaker)} · {h(d.get("dialogue_id"))} · {h(d.get("shot_start_ms"))}–{h(d.get("shot_end_ms"))} ms</b></p>',f'<p style="font-size:15pt">{h(d.get("text"))}</p>',f'<p style="color:#aebbd0">{h(d.get("subtitle_vi") or "Chưa có bản dịch tiếng Việt")}</p>',f'<p><b>Chỉ đạo thoại:</b> {h(d.get("delivery"))}</p>'])
    for label,k in [('Hành động / diễn xuất','action'),('Camera','camera'),('Ánh sáng','lighting'),('Âm thanh','audio'),('Nối đầu','continuity_in'),('Nối cuối','continuity_out'),('Prompt Muse (bản kế hoạch)','prompt')]:
        if k in shot:parts.append(f'<h3 style="color:#ab98e9">{label}</h3><p>{h(shot[k])}</p>')
    return ''.join(parts)


def report_html(out):
    r=out['review'];h=html_text
    parts=['<h2>Script Doctor · Nhận xét, không phải phê duyệt</h2>',f'<p>{h(r["summary_vi"])}</p>']
    for f in r['findings']:parts.append(f'<h3>{h(f["severity"])} · {h(f["scene_key"])} / {h(f.get("shot_key") or "toàn cảnh")}</h3><p>{h(f["reason_vi"])}</p><p>{h(f["suggestion_en"])}</p>')
    if out.get('evidence'):
        e=out['evidence'];parts.append('<h3>Bằng chứng đã cung cấp</h3><p>'+h({k:e.get(k) for k in ('status','pack_sha256','source_count','limitations')})+'</p>')
    if out.get('skill_delivery'):parts.append('<h3>Skill delivery · kiểm tra payload</h3><p>'+h(out['skill_delivery'])+'</p><p>'+h(out.get('skill_audit',[]))+'</p>')
    parts.append('<h3>Skill GPT tự báo cáo (chưa xác minh độc lập)</h3><p>'+h(r.get('skill_usage',[]))+'</p>')
    return ''.join(parts)
