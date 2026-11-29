"""Read-only renderer; never invent a stage or display reasoning."""
import json

def readable_output(raw):
    if not raw:return 'Chưa nhận nội dung phản hồi. Không có tiến độ ước đoán.'
    # During streaming, only show a bounded raw tail until a valid object exists.
    try:obj=json.loads(raw)
    except (ValueError,TypeError):return 'ĐANG NHẬN PHẢN HỒI — cấu trúc chưa hoàn chỉnh\n\n'+str(raw)[-24000:]
    if not isinstance(obj,dict):return str(raw)[-24000:]
    files=obj.get('files')
    if not isinstance(files,dict):return json.dumps(obj,ensure_ascii=False,indent=2)
    result=files.get('result.json') or {}
    if not isinstance(result,dict):return json.dumps(obj,ensure_ascii=False,indent=2)
    lines=['KỊCH BẢN ĐÃ NHẬN — CHƯA ĐƯỢC VALIDATOR XÁC NHẬN','']
    for key,title in [('characters','NHÂN VẬT'),('environments','BỐI CẢNH'),('scenes','CẢNH PHIM'),('shots','SHOT')]:
        items=result.get(key,[])
        if not isinstance(items,list):continue
        lines.extend([title+'  •  '+str(len(items)),'—'*36])
        for item in items:
            if not isinstance(item,dict):continue
            lines.append(str(item.get('name') or item.get('title') or item.get('key') or ''))
            for k,l in [('description','Mô tả'),('script','Diễn biến'),('estimated_seconds','Giây nguồn'),('action','Hành động'),('camera','Góc máy'),('voice_profile','Giọng nói'),('dialogues','Lời thoại'),('prompt','Prompt')]:
                if item.get(k) is not None:
                    val=item[k];lines.append(l+': '+(val if isinstance(val,str) else json.dumps(val,ensure_ascii=False,indent=2)))
            lines.append('')
    for name in ('script/screenplay.md','script/story_bible.md','script/continuity.md','script/audio_plan.md','skills/skill_report.json'):
        if name in files:
            data=files[name];lines.extend([name.upper(),'—'*36,data if isinstance(data,str) else json.dumps(data,ensure_ascii=False,indent=2),''])
    return '\n'.join(lines)[:600000]
