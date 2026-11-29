"""P325 local, content-based retrieval. Source text is data, never executable.
Index is disposable and keyed by SHA-256; ranking uses explicit multilingual
concept expansion + lexical evidence, not an embedding model or LLM training.
"""
import hashlib,json,math,re,unicodedata,posixpath,heapq
from collections import Counter, defaultdict
from pathlib import Path
from filelock import FileLock
from . import skill_downloader as lib

VERSION=2
MAX_SECTION=12000
MAX_CANDIDATES=2400
MAX_SELECTED=48
# English, Vietnamese and Chinese craft vocabulary, deliberately independent of repository names.
CONCEPTS={
 'screenplay':'screenplay script story plot narrative protagonist antagonist beat premise conflict twist character arc screenplay biên kịch kịch bản cốt truyện xung đột cao trào 编剧 剧本 叙事 故事 情节 冲突 反转',
 'dialogue':'dialogue utterance conversation subtext banter speaker speech line delivery response dialogue đối thoại lời thoại nhân vật 台词 对话 说话 潜台词',
 'hook':'hook opening suspense audience tension attention reveal retention curiosity 开场 钩子 悬念 观众 吸引',
 'crew':'crew collaboration workflow preproduction production pipeline roles film crew 剧组 工作流 分工 制片',
 'directing':'director directing blocking performance acting emotion gesture staging eyeline microaction diễn xuất đạo diễn 导演 表演 调度 动作 情绪 视线',
 'camera':'camera cinematography lens focal tracking framing dolly pan tilt focus aperture composition shot reverse angle góc máy máy quay 摄影 镜头 运镜 景别 构图 焦距',
 'continuity':'continuity eyeline match action seam transition consistent identity screen direction raccord liền mạch nhất quán 连贯 连续 一致性 转场 衔接',
 'prompt':'prompt reference conditioning image video generation prompt template storyboard guidance 提示词 参考图 生成 视频',
 'character':'character design identity wardrobe appearance expression pose turnaround silhouette nhân vật biểu cảm 角色 人物 服装 表情 造型',
 'environment':'environment location set architecture lighting palette art direction world bối cảnh ánh sáng 场景 美术 光线 环境 色彩',
 'storyboard':'storyboard shot list scene breakdown keyframe composition animatic phân cảnh 分镜 分镜头 故事板',
 'scene':'scene setting beat sequence location scene 场景 场次 段落',
 'production':'quality qc inspection defect verify artifact lipsync render retry evaluation evidence kiểm định chất lượng 质量 检查 验收 缺陷 口型',
 'editing':'editing edit montage pacing rhythm cut trim handle timeline timing reaction cut dựng phim nhịp dựng 剪辑 节奏 蒙太奇 时间线 切点',
 'audio':'audio music sound design voice foley silence score mixing dialogue sync âm thanh nhạc nền 声音 音效 配乐 音乐 混音 人声',
 'animation':'animation animated cartoon animated acting squash stretch animation hoạt hình 动画 卡通',
 'reels':'reels shortform vertical short video retention short-form 短视频 竖屏 短片',
 'movie':'film cinema cinematic feature movie 电影 影视',
 'long':'series episode serial longform season continuity 连续剧 长片 系列',
 'research':'research fact evidence citation study source provenance scientific accuracy nghiên cứu nguồn 研究 证据 引用 科学',
}
# Phrase matches use normalized text, word boundaries for Latin tokens; CJK substring.
def norm(s):return ''.join(c for c in unicodedata.normalize('NFKD',s.casefold()) if not unicodedata.combining(c))
def tokens(s):return re.findall(r'[a-z0-9_]{2,}|[\u3400-\u9fff]{1,}',norm(s))
WORDS={k:set(tokens(v)) for k,v in CONCEPTS.items()}
LATIN={k:{v for v in vs if v.isascii()} for k,vs in WORDS.items()}
CJK={k:{v for v in vs if not v.isascii()} for k,vs in WORDS.items()}
STOP=set('the and for with from this that are was have has can should will into one use using not all each your you their they then when where what which how more only json task schema id data project context user output return scene shot'.split())
ROLE_HINTS={'writer':{'screenplay','dialogue','hook'},'director':{'directing','camera','continuity','storyboard'},'dp':{'camera','directing','continuity'},'art-director':{'character','environment'},'sound-designer':{'audio','editing'},'editor':{'editing','continuity'},'vfx':{'production','continuity'}}
GENERIC={'crew','reels','movie','long','animation','scene'}
PROVIDER=re.compile(r'(?:seedance|kling|runway|veo\s*[23]|suno|hailuo|volcano.engine|火山引擎)',re.I)


def sections(text):
    """Exact original text ranges, heading/paragraph based. No silent byte truncation."""
    if len(text.encode())<=MAX_SECTION:return [(0,len(text),'')]
    out=[];heading='';start=0;end=0
    for m in re.finditer(r'.*?(?:\n\s*\n|(?=\n#{1,6}\s)|\Z)',text,re.S):
        if m.end()==m.start():continue
        a,b=m.span();part=m.group();head=re.search(r'(?m)^#{1,6}\s+(.+)',part)
        if end>start and (head or len(text[start:b].encode())>MAX_SECTION):out.append((start,end,heading));start=a
        if head:heading=head.group(1)[:160]
        # Very long paragraph: bounded exact slices, with offsets disclosed.
        while len(text[start:b].encode())>MAX_SECTION:
            stop=min(b,start+MAX_SECTION//4);cut=text.rfind('\n',start,stop)
            if cut>start+200:stop=cut+1
            out.append((start,stop,heading));start=stop
        end=b
    if end>start:out.append((start,end,heading))
    return out


def concepts(text,counts):
    folded=norm(text)
    return {role:sum(min(3,counts.get(w,0)) for w in LATIN[role])+sum(min(3,folded.count(w)) for w in CJK[role]) for role in WORDS}


def index_document(cache,raw):
    digest=lib.sha(raw);p=Path(cache)/'_intelligence'/('v'+str(VERSION))/digest[:2]/(digest+'.json')
    text=raw.decode('utf-8');stored=lib.read(p,{})
    if stored.get('sha256')==digest and stored.get('version')==VERSION and isinstance(stored.get('sections'),list):
        # Never trust cached text; retrieval always slices verified original bytes.
        valid=all(isinstance(x,dict) and type(x.get('a')) is int and type(x.get('b')) is int and 0<=x['a']<x['b']<=len(text) and isinstance(x.get('concepts'),dict) and isinstance(x.get('terms'),dict) and all(type(v) is int and 0<=v for v in x['concepts'].values()) and all(type(v) is int and 0<=v for v in x['terms'].values()) for x in stored['sections'])
        if valid:return stored
    rows=[]
    for a,b,heading in sections(text):
        part=text[a:b];counts=Counter(t for t in tokens(part) if t not in STOP and len(t)<=60)
        rows.append({'a':a,'b':b,'heading':heading,'concepts':concepts(part,counts),'terms':dict(counts.most_common(300)),'provider_specific':bool(PROVIDER.search(part))})
    record={'version':VERSION,'sha256':digest,'sections':rows}
    try:lib.write(p,record)
    except OSError:pass # index is rebuildable, source is not modified
    return record


def context_terms(context):
    # Only content relevant to creative retrieval; never send context to another service.
    values=[];limit=24000
    def visit(x,depth=0):
        if depth>5 or len(values)>=150:return
        if isinstance(x,dict):
            for k,v in sorted(x.items()):
                if k.lower() in ('token','api_key','password','cookie','authorization','skill_capsule','research_pack','evidence','sources','raw','history','identity'):continue
                visit(v,depth+1)
        elif isinstance(x,(list,tuple)):
            for v in x[:32]:visit(v,depth+1)
        elif isinstance(x,str):values.append(x[:600])
    visit(context or {});text=' '.join(values)[:limit]
    c=Counter(t for t in tokens(text) if t not in STOP and len(t)<=45 and not t.isdigit())
    return dict(c.most_common(60))


def feedback_rows(cache):
    obj=lib.read(Path(cache)/'_intelligence'/'feedback.json',[])
    return obj if isinstance(obj,list) else []


def record_feedback(cache,job_record,ref_id,outcome,note):
    """Explicit human assessment of a delivered reference, not proof of causation.
    Accept only matching completed GPT job records with valid capsule/receipt.
    """
    from .hf16_p323 import digest
    cap=job_record.get('skill_capsule',{});receipt=job_record.get('skill_delivery',{});result=job_record.get('result',{})
    consumer='GPT';job=result.get('id','');project=result.get('project','');complete=result.get('state')=='COMPLETED' and bool(re.fullmatch('[0-9a-f]{32}',job))
    if cap.get('consumer')=='MUSE_TEXT_ADVISORY':
        consumer='MUSE_TEXT_ADVISORY';job=job_record.get('key','');project=job_record.get('project_id','');complete=job_record.get('state')=='COMPLETED' and bool(re.fullmatch('[0-9a-f]{64}',job)) and job_record.get('result_sha256')==digest(result)
    if not complete or not receipt.get('present_in_outbound_prompt') or receipt.get('capsule_sha256')!=digest(cap):raise ValueError('Cần Job COMPLETED và receipt khớp capsule')
    ref=next((x for x in cap.get('references',[]) if x.get('id')==ref_id),None)
    if not ref or not ref.get('source') or not isinstance(ref.get('text'),str) or lib.sha(ref['text'].encode())!=ref.get('text_sha256'):raise ValueError('Reference không hợp lệ')
    if not any(x.get('reference_id')==ref_id and x.get('sha256')==ref['text_sha256'] and x.get('status') in ('ORIGINAL_INJECTED','REFERENCE_INJECTED') for x in receipt.get('references',[])):raise ValueError('Reference chưa có bằng chứng gửi')
    if outcome not in ('HELPFUL','NOT_HELPFUL','UNCERTAIN') or not isinstance(note,str) or not note.strip() or len(note)>1000:raise ValueError('Cần nhận xét người dùng, tối đa 1000 ký tự')
    cache=Path(cache);p=cache/'_intelligence'/'feedback.json';p.parent.mkdir(parents=True,exist_ok=True)
    row={'job_id':job,'project_id':project,'reference_id':ref_id,'text_sha256':ref['text_sha256'],'task':cap['task'],'consumer':consumer,'outcome':outcome,'note':note.strip(),'receipt_sha256':receipt['capsule_sha256'],'kind':'USER_REVIEW_NOT_CAUSAL_QC','recorded_at':lib.stamp()}
    with FileLock(str(p)+'.lock',timeout=3):
        rows=feedback_rows(cache);rows=[x for x in rows if not (x.get('job_id')==job and x.get('text_sha256')==row['text_sha256'] and x.get('task')==row['task'])];rows.append(row);lib.write(p,rows)
    return row


def feedback_scores(cache,task,consumer='GPT'):
    votes=defaultdict(dict)
    for r in feedback_rows(cache):
        if not isinstance(r,dict) or r.get('task')!=task or r.get('consumer','GPT')!=consumer or r.get('kind')!='USER_REVIEW_NOT_CAUSAL_QC':continue
        if r.get('outcome') in ('HELPFUL','NOT_HELPFUL'):votes[r.get('text_sha256')][r.get('job_id')]=1 if r['outcome']=='HELPFUL' else -1
    # At least two independent job reviews; small bounded influence, not causal attribution.
    return {k:sum(v.values())/(len(v)+4)*2 for k,v in votes.items() if len(v)>=2}


def _dependencies(path,raw,available):
    out=set(lib.old.markdown_dependencies(path,raw))
    # Support root-relative and reference-style Markdown paths in addition to direct links.
    for match in re.finditer(r'(?m)\[[^\]\n]+\]:\s*([^\s#]+\.md)|`([A-Za-z0-9_./-]+\.md)`',raw.decode('utf-8')):
        target=match.group(1) or match.group(2)
        if '://' in target or target.startswith('/'):continue
        for p in (posixpath.normpath(posixpath.join(posixpath.dirname(path),target)),target):
            if lib.safe_path(p) and p in available:out.add(p)
    return sorted(out & available)


def rank(cache,task,roles,context=None,consumer='GPT',genre=None):
    """Content candidates across active verified/manual versions, bounded per-repo reads.
    Duplicate bytes/sections are deduped during capsule selection. No provider claims.
    """
    query=context_terms(context);genre_terms=set(tokens((genre or {}).get('retrieval_terms','')))-STOP
    from .hf16_genres import preferred_for_task
    preferred=preferred_for_task(task,genre) if genre else set()
    feedback=feedback_scores(cache,task,consumer);heap=[];statuses=[];df=Counter();repo_docs=0;total_candidates=0;seq=0
    for item in lib.items(cache):
        repo=item['repo'];meta,docs,_,_=lib.active_version(cache,repo)
        if not meta:
            last=lib.read(lib.parent(cache,repo)/'last_sync.json',{});statuses.append({'repo':repo,'status':last.get('status','LINK_ONLY'),'files':[],'reason':last.get('reason','No eligible cache')});continue
        statuses.append({'repo':repo,'status':meta['status'],'files':[],'reason':'No selected text for task or budget'})
        # Preserve original preferred version. Extra manual docs remain in library, not blended with incompatible commit.
        markdown={p:b for p,b in docs.items() if p.lower().endswith('.md')};available=set(markdown);repo_docs+=len(markdown)
        graph={p:_dependencies(p,b,available) for p,b in markdown.items()};linked=set();front={p for p in available if Path(p).name.lower() in ('skill.md','readme.md')}
        while front:
            p=front.pop()
            if p in linked:continue
            linked.add(p);front.update(q for q in graph.get(p,[]) if q not in linked)
        prefix='github_skills/'+repo.replace('/','__')+'/'
        prior=bool(set(item.get('roles',[]))&roles)
        lic=docs['LICENSE.txt'].decode();notice=docs.get('NOTICE.txt',b'').decode()
        for p,b in markdown.items():
            idx=index_document(cache,b);text=b.decode('utf-8')
            for sec in idx['sections']:
                rel=sum(min(9,max(0,sec['concepts'].get(k,0)))*(.25 if k in GENERIC else 1) for k in roles);terms=sec['terms'];hits={t for t in query if t in terms};df.update(hits)
                # Generic fallback allowed only for explicitly relevant legacy groups, not broad auto classification.
                if not rel and (not prior or len(item.get('roles',[]))>=len(lib.ROLES)-1):continue
                # Repository roles are fallback, never a hard gate for new content.
                excerpt=text[sec['a']:sec['b']];
                if not excerpt.strip() or (len(excerpt.strip())<80 and len(text)>MAX_SECTION):continue
                digest=lib.sha(excerpt.encode());whole=sec['a']==0 and sec['b']==len(text)
                info={'source':repo,'commit':meta.get('commit'),'license':meta['license'],'source_url':item['url'],'retrieved_at':meta.get('retrieved_at'),'path':p,'status':'ORIGINAL_TEXT_SUPPLIED' if meta['status']=='ORIGINAL_FETCHED' else 'USER_SUPPLIED_TEXT','method':meta.get('method'),'claimed_commit':meta.get('claimed_commit'),'local_id':meta.get('local_id'),'document_sha256':idx['sha256'],'char_range':[sec['a'],sec['b']],'heading':sec.get('heading',''),'provider_scope':'GENERAL_CINEMA_ONLY_IF_OTHER_PROVIDER_MENTIONED' if sec.get('provider_specific') else 'MUSE_CAPABILITY_NOT_ESTABLISHED','linked_documents':graph[p][:12]}
                # strong positive content, weaker curated role prior, modest reference graph/feedback influence.
                base=math.log1p(rel)*3+(.6 if prior else 0)+(.4 if p in linked else 0)+feedback.get(digest,0)
                path=Path(p);stem=path.stem.lower();hint=ROLE_HINTS.get(stem,set())
                # Integration/setup/other-provider parameter matrices are not cinema craft.
                if stem in ('audio-gen-routing','tool-matrix','volcano-engine-integration','model-compiler','install','installation','setup'):continue
                # Prefer concrete specialist guidance when the content supports it.
                if rel and hint & roles:base+=3.0
                # A bounded, content-gated genre preference; never excludes another source.
                if rel:
                    base+=min(1.5,.25*len(genre_terms & set(terms)))
                    if repo in preferred:base+=.8
                if hint and not hint & roles:base-=2.0
                if rel and (stem=='skill' or 'roles' in path.parts):base+=1.0
                if stem in ('readme','readme.en','constitution','index','_template'):base-=2.0
                if 'cases' in path.parts:base-=.9
                if rel<2 and not hits:base-=2
                if sec.get('provider_specific'):base-=.4
                # Avoid changelog/release docs displacing craft. They remain indexed and available.
                if Path(p).name.lower() in ('changelog.md','contributing.md','code_of_conduct.md'):base-=3
                rid=prefix+p+('' if whole else '#chars='+str(sec['a'])+'-'+str(sec['b']))
                if len(rid.encode())>260:rid=prefix+'ref-'+lib.sha(rid.encode())
                c={'id':rid,'text':excerpt,'info':info,'base':base,'hits':hits,'sha':digest,'prefix':prefix,'lic':lic,'notice':notice}
                total_candidates+=1;seq+=1
                preliminary=base+min(5,sum(min(2,query[t])*.6 for t in hits));entry=(preliminary,seq,c)
                if len(heap)<MAX_CANDIDATES:heapq.heappush(heap,entry)
                elif preliminary>heap[0][0]:heapq.heapreplace(heap,entry)
    candidates=[row[2] for row in heap];n=max(1,total_candidates)
    for c in candidates:
        context_score=sum(math.log(1+n/(1+df[t]))*min(2,query[t])*.12 for t in c['hits']);c['score']=round(c['base']+min(5,context_score),5)
    candidates.sort(key=lambda x:(-x['score'],x['id']))
    return candidates,statuses,{'engine':'LOCAL_CONCEPT_EXPANDED_LEXICAL_V2','indexed_documents':repo_docs,'candidate_sections':total_candidates,'ranked_sections':len(candidates),'pruned_sections':total_candidates-len(candidates),'context_terms_count':len(query),'feedback_kind':'USER_REVIEW_ONLY_NOT_CAUSAL','embedding_model':None,'limitations':'No learned embeddings; content relevance and bounded user feedback, not proven quality.'}


def retrieve(cache,task,roles,context,remaining,add,consumer='GPT',genre=None):
    ranked,statuses,stats=rank(cache,task,roles,context,consumer,genre);byrepo={s['repo']:s for s in statuses};used=set();counts=Counter();licensed=set();omitted=Counter();picked=[]
    # Round-based diversity: first give each high-ranked document/repo a chance, then fill remaining budget.
    while ranked and remaining()>0 and len(picked)<MAX_SELECTED:
        ranked.sort(key=lambda c:(-(c['score']-1.2*counts[c['info']['source']]-.8*counts[c['info']['document_sha256']]),c['id']))
        c=ranked.pop(0);info=c['info'];repo=info['source'];prefix=c['prefix'];cost=len(c['text'].encode())
        if remaining()<40:break
        if c['sha'] in used:omitted['DUPLICATE_SECTION']+=1;continue
        # Full license remains in verified local cache, provenance stays on selected excerpts.
        if cost>remaining():omitted['BUDGET']+=1;continue
        if add(c['id'],c['text'],dict(info,retrieval_score=c['score'])):
            used.add(c['sha']);counts[repo]+=1;counts[info['document_sha256']]+=1;picked.append(c['id']);s=byrepo[repo];s['files'].append(c['id']);s['status']=info['status'];s['reason']='Content-ranked licensed text'
    omitted['CANDIDATE_CAP']+=stats['pruned_sections'];omitted['REFERENCE_CAP' if len(picked)>=MAX_SELECTED else 'BUDGET']+=len(ranked);stats.update(selected_sections=len(picked),omitted_counts=dict(omitted))
    return statuses,stats
