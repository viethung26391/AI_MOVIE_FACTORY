"""Deterministic production document selection; never mark a document as read by GPT."""
CORE={'crew','screenplay','prompt','dialogue','character','storyboard','environment','continuity','camera','directing','audio','editing','scene','production'}

def route(registry,cached,project,budget=500000):
    # Preserve source inventory; original documents are supplied only if verified cache has them.
    # Budget is UTF-8 bytes, not a token estimate. Mandatory workflow stays outside this budget.
    source_key='context/github_sources.json';status_by={x['repo']:x for x in cached.get(source_key,[])}
    mode=str(project.get('mode','')).upper();style=str(project.get('style','')).casefold()
    selected_roles=set(CORE)
    if 'REELS' in mode or 'VERTICAL' in mode:selected_roles.update(('reels','hook'))
    if 'ANIMAT' in mode or any(x in style for x in ('anime','hoạt hình','3d')):selected_roles.add('animation')
    if mode in ('FULL_MOVIE','TV_SERIES'):selected_roles.update(('long','movie'))
    if 'AFF' in mode:selected_roles.add('affiliate')
    remaining=budget;out={};report=[]
    for item in registry:
        repo=item['repo'];roles=set(item.get('roles',[]));meta=status_by.get(repo,{'repo':repo,'status':'LINK_ONLY'});prefix='github_skills/'+repo.replace('/','__')+'/'
        parts={k:v for k,v in cached.items() if k.startswith(prefix) and isinstance(v,bytes)}
        picked=bool(roles&selected_roles);size=sum(len(v) for v in parts.values())
        state='LINK_ONLY';reason='Không có nội dung gốc đã xác minh'
        if not picked:reason='Không thuộc vai trò ưu tiên của nhiệm vụ'
        elif parts and size<=remaining:
            out.update(parts);remaining-=size;state='ORIGINAL_TEXT_PARTIAL';reason='Tài liệu cache đã qua kiểm hash; GPT chưa xác nhận áp dụng'
        elif parts:reason='Vượt ngân sách context tài liệu'
        record=dict(meta) if state=='ORIGINAL_TEXT_PARTIAL' else {'repo':repo,'url':item.get('url',''),'status':'LINK_ONLY'}
        record.update(status=state,selected=picked,roles=sorted(roles),provided_files=len(parts) if state!='LINK_ONLY' else 0,reason=reason)
        report.append(record)
    out[source_key]=report
    return out
