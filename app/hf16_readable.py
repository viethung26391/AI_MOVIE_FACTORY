"""Read-only Vietnamese-labelled output, without translation requests or fake progress."""
import json,re

TRACK_LABELS={'location':'Vị trí','facing':'Hướng thân','posture':'Tư thế','weight':'Trọng tâm','left_foot':'Chân trái','right_foot':'Chân phải','left_hand':'Tay trái','right_hand':'Tay phải','head':'Đầu','gaze':'Ánh mắt','expression':'Biểu cảm','mouth':'Miệng / thoại'}

def _str(x):return x if isinstance(x,str) else json.dumps(x,ensure_ascii=False,indent=2)
def _time(a,b):return f'{a/1000:.3f}–{b/1000:.3f}s' if type(a) is int and type(b) is int else '—'
def _lines(items):
    out=[]
    for x in items if isinstance(items,list) else []:
        if not isinstance(x,dict):continue
        out.append(str(x.get('dialogue_id',x.get('id','')))+' · '+str(x.get('speaker_key',x.get('actor','')))+' · '+_time(x.get('shot_start_ms',x.get('s')),x.get('shot_end_ms',x.get('e'))))
        out.append('Gốc: '+str(x.get('text','')))
        if x.get('subtitle_vi'):out.append('Việt: '+str(x['subtitle_vi']))
        if x.get('delivery'):out.append('Diễn xuất (gốc): '+str(x['delivery']))
    return out

def direction(obj):
    lines=['CHỈ ĐẠO SHOT · CHƯA XÁC NHẬN VALIDATOR / QC MEDIA',str(obj.get('shot_id',''))+' · '+str(obj.get('duration_ms',''))+' ms','Mục đích (gốc): '+str(obj.get('purpose','')),'']
    for aid,tracks in obj.get('actors',{}).items():
        lines.append('NHÂN VẬT '+aid)
        for part,seq in tracks.items():
            lines.append('  '+TRACK_LABELS.get(part,part))
            for seg in seq:lines.append('    '+_time(seg.get('s'),seg.get('e'))+'  '+_str(seg.get('v','')))
        lines.append('')
    for p in obj.get('props',[]):
        lines.append('ĐẠO CỤ '+str(p.get('id'))+' · '+str(p.get('description','')))
        for seg in p.get('tracks',[]):
            v=seg.get('v',{});lines.append('  '+_time(seg.get('s'),seg.get('e'))+' · '+str(v.get('state',''))+' · '+str(v.get('location',''))+' · '+str(v.get('contacts',[])))
    lines.append('\nGÓC MÁY')
    for seg in obj.get('camera',[]):lines.append(_time(seg.get('s'),seg.get('e'))+' · '+_str(seg.get('v','')))
    lines.extend(['\nLỜI THOẠI']+_lines(obj.get('dialogue',[])))
    lines.extend(['\nRÀNG BUỘC (gốc)']+[str(x) for x in obj.get('constraints',[])])
    return '\n'.join(lines)

def _item(item):
    if not isinstance(item,dict):return []
    title=str(item.get('name') or item.get('title') or item.get('key',''))
    if 'scene_key' in item and 'prompt' in item:
        return [title+' · '+str(item.get('estimated_seconds','—'))+'s nguồn','Hành động (gốc): '+_str(item.get('action','')),'Góc máy (gốc): '+_str(item.get('camera','')),'Nối đầu: '+str(item.get('continuity_in','')),'Nối cuối: '+str(item.get('continuity_out','')),'']
    if 'dialogues' in item:
        return [title+' · '+str(item.get('estimated_seconds','—'))+'s nguồn','Diễn biến (gốc): '+str(item.get('script',''))]+_lines(item['dialogues'])+['']
    return [title,'Mô tả (gốc): '+str(item.get('description','')),'']

def partial_items(raw):
    # A bounded recent window may begin in mid-JSON. Recognize complete objects
    # with known record shape; never infer total count or pretend root is valid.
    decoder=json.JSONDecoder();out=[];seen=set();tail=raw[-200000:];attempts=0
    for m in re.finditer(r'\{\s*"(?:key|dialogue_id|name|scene_key|estimated_seconds|character_keys|environment_key|master_asset_key|camera|action|audio|continuity_in|continuity_out)"\s*:',tail):
        attempts+=1
        if attempts>800:break
        try:o,_=decoder.raw_decode(tail,m.start())
        except ValueError:continue
        if not isinstance(o,dict):continue
        if 'dialogue_id' in o and 'text' in o:
            k=('d',o['dialogue_id']);rows=_lines([o])
        elif 'key' in o and (('scene_key' in o and 'prompt' in o) or ('dialogues' in o and 'script' in o) or ('description' in o and 'master_asset_key' in o)):
            k=('entity',o['key']);rows=_item(o)
        else:continue
        if not isinstance(k[1],str) or k in seen:continue
        seen.add(k);out.extend(rows+[''])
        if len(seen)>=60:break
    return '\n'.join(out)

def readable_output(raw):
    if not raw:return 'Chưa nhận nội dung phản hồi. Không có tiến độ ước đoán.'
    try:o=json.loads(raw)
    except (ValueError,TypeError):
        part=partial_items(raw)
        return 'ĐANG NHẬN · Chỉ các mục JSON hoàn chỉnh trong phần phản hồi gần nhất (chưa kiểm định; không phải toàn bộ kết quả).\n\n'+(part or 'Chưa có mục hoàn chỉnh trong phần phản hồi gần nhất. Xem JSON gốc nếu cần.')
    if not isinstance(o,dict):return 'Phản hồi chưa đúng dạng object; xem JSON gốc.'
    if o.get('schema')=='HF16_SHOT_DIRECTION_V1':
        try:return direction(o)[:600000]
        except (KeyError,AttributeError,TypeError,ValueError):return 'JSON chỉ đạo chưa đúng cấu trúc; xem JSON gốc.'
    if o.get('schema')=='HF16_RESEARCH_PLAN_V1':
        lines=['KẾ HOẠCH NGHIÊN CỨU · CHƯA KIỂM ĐỊNH', 'Cần nghiên cứu: '+('Có' if o.get('required') else 'Không'),str(o.get('reason_vi',''))]
        for t in o.get('topics',[]):
            if isinstance(t,dict):lines.extend([str(t.get('id'))+' · '+str(t.get('scope')),'Câu hỏi (gốc): '+str(t.get('question')),'Số dữ kiện tối thiểu: '+str(t.get('min_facts'))+' · Cần nghiên cứu thực nghiệm: '+('Có' if t.get('study_required') else 'Không'),'Từ khóa (gốc): '+_str(t.get('queries',[])),'Nguồn đề xuất (chưa tải): '+_str(t.get('urls',[])),''])
        return '\n'.join(lines)[:600000]
    if o.get('schema')=='HF16_FACT_REVIEW_V1':
        lines=['GPT ĐỀ XUẤT DỮ KIỆN · CHỜ TOOL ĐỐI CHIẾU TRÍCH ĐOẠN',str(o.get('notes_vi',''))]
        for f in o.get('facts',[]):
            if isinstance(f,dict):lines.extend([str(f.get('id'))+' · '+str(f.get('topic_id'))+' · '+str(f.get('source_id')),'Việt: '+str(f.get('claim_vi','')),'Gốc: '+str(f.get('claim','')),'Trích đoạn đề xuất: '+str(f.get('quote','')),'Giới hạn (gốc): '+str(f.get('limitations','')),''])
        return '\n'.join(lines)[:600000]
    if o.get('schema')=='HF16_DRAFT_FACT_AUDIT_V1':
        return ('GPT RÀ SOÁT KỊCH BẢN · CHƯA XÁC NHẬN TOOL / NGƯỜI DÙNG\n'+str(o.get('summary_vi',''))+'\nĐề xuất: '+('Đạt' if o.get('pass') else 'Cần sửa')+'\nVấn đề (gốc): '+_str(o.get('unsupported',[]))+'\nÁnh xạ dữ kiện: '+_str(o.get('uses',[])))[:600000]
    if 'incomplete' in o:return 'GPT BÁO CHƯA HOÀN CHỈNH\n'+_str(o['incomplete'])
    files=o.get('files',{});r=files.get('result.json',{}) if isinstance(files,dict) else {}
    if not isinstance(r,dict) or not r:return 'Kết quả kỹ thuật khác; xem JSON gốc.'
    lines=['KỊCH BẢN ĐÃ NHẬN · CHƯA XÁC NHẬN VALIDATOR',str(r.get('project_id',''))+' · '+str(r.get('production_readiness','')),'']
    if isinstance(files.get('script/screenplay.md'),str):lines.extend(['KỊCH BẢN / TỔNG QUAN SONG NGỮ',files['script/screenplay.md'],''])
    for k,title in [('characters','NHÂN VẬT'),('environments','BỐI CẢNH'),('scenes','CẢNH PHIM / THOẠI'),('shots','SHOT / NỐI CẢNH')]:
        items=r.get(k,[])
        if not isinstance(items,list):continue
        lines.extend([title+' · '+str(len(items)),'—'*36])
        for item in items:lines.extend(_item(item))
    sr=files.get('skills/skill_report.json',{})
    if isinstance(sr,dict):
        lines.extend(['SKILL — Trạng thái do GPT báo cáo (chưa xác minh độc lập)'])
        for x in sr.get('skills',[]):
            if isinstance(x,dict):lines.append(str(x.get('repo'))+' · '+str(x.get('status'))+' · '+_str(x.get('applied_to',[])))
        lines.extend(['Giới hạn: '+_str(sr.get('limits',[]))])
    return '\n'.join(lines)[:600000]
