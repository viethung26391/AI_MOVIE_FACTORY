"""Local Muse TEXT evidence for the project-scoped media monitor.
Do not equate delivery with creative success or receipt age with live health.
"""
from .hf16_ai_router import text_receipt_rows
from .cp07_gateway_live import profile_labels
from .cp07_live_snapshot import safe_id
from .cp07_native_monitor import rows as native_rows

def text_monitor_rows(home,pid,profiles):
    names=profile_labels(profiles);rows=[]
    counts={'pending':0,'json':0,'markdown':0,'refused':0,'error':0,'unknown':0}
    combined={}
    for item in text_receipt_rows(home,pid)+native_rows(home,pid):
        jid=item['id']
        if jid in combined:
            combined[jid]=dict(combined[jid],state='UNKNOWN',semantic_state='RECEIPT_CONFLICT',account_id=None,router_task_id=None,router_state=None)
        else:combined[jid]=item
    def updated(r):
        try:return float(r.get('updated_at') or 0)
        except (ValueError,TypeError):return 0
    for r in sorted(combined.values(),key=updated,reverse=True)[:100]:
        state=r.get('state');semantic=r.get('semantic_state')
        aid=safe_id(r.get('account_id'))
        label=names.get(aid,'Gateway ID '+aid) if aid!='—' else 'Chưa xác minh'
        if state in ('SUBMIT_PENDING','QUEUED','RUNNING'):key='pending'
        elif state=='COMPLETED' and semantic=='JSON_RECEIVED':key='json'
        elif state=='COMPLETED' and semantic=='MARKDOWN_RECEIVED':key='markdown'
        elif state=='COMPLETED' and semantic=='REFUSED':key='refused'
        elif state=='FAILED' or semantic in ('INVALID_JSON','INTEGRITY_ERROR'):key='error'
        else:key='unknown'
        counts[key]+=1
        status=' · '.join(str(x) for x in (state,semantic if semantic!=state else None, r.get('stage') if r.get('native') and r.get('stage') not in (None,'—') else None) if x)
        followups=r.get('conversation_followup_claims');max_turns=r.get('conversation_max_turns')
        if type(followups) is int and type(max_turns) is int and 0<=followups<max_turns<=3:
            status+=f' · Lượt bổ sung đã ghi nhận {followups}/{max_turns-1} (claim)'
        if r.get('conversation_state')=='REVIEW_REQUIRED':status+=' · Cần xử lý phản hồi'
        if state=='UNKNOWN' and r.get('recovery_action')=='CHECK_EXISTING_RESULT_OR_GATEWAY_RECEIVER':
            status+=' · Không tìm thấy file kết quả · Đã qua ranh giới gửi; không gửi lại'
        if state=='UNKNOWN' and r.get('recovery_action')=='REVIEW_PRESERVED_RESPONSE_NO_RESEND':
            status+=' · Đã bảo toàn phản hồi để xem xét · Không gửi lại'
        # No raw creative content, gateway error body or keys in summary rows.
        rows.append({'id':r['id'],'shot_id':r['task'],'kind':'MUSE TEXT','status':status,'profile':label,
                     'elapsed':'—','queue':'—','attempt':r.get('attempt','—'),'media_path':'',
                     'router_task_id':r.get('router_task_id'),'router_state':r.get('router_state'),
                     'semantic_state':semantic,'receipt_state':state,
                     'error':'AI từ chối; giữ receipt, không tự gửi lại.' if key=='refused' else (('Native Markdown · ' if r['task']=='SCREENPLAY_MARKDOWN' else 'Native JSON · ') if r.get('native') else '')+'Receipt cục bộ · '+status})
    summary=('TEXT · '+str(len(rows))+' receipt hiển thị (tối đa 100) · Chờ/đang xử lý theo receipt: '+str(counts['pending'])+
             ' · JSON: '+str(counts['json'])+' · Markdown: '+str(counts['markdown'])+' · Từ chối: '+str(counts['refused'])+' · Lỗi: '+str(counts['error'])+
             ' · Chưa rõ: '+str(counts['unknown']))
    return rows,summary
