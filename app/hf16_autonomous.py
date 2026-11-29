"""FIX01I cooperative production waiting and resource observations. No paid calls."""
WAIT_STATES=frozenset(('WAITING_MUSE_ACCOUNT','WAITING_RESOURCE','WAITING_GATEWAY','RECONCILING'))
RESUMABLE=WAIT_STATES|{'RUNNING','PAUSED','BLOCKED','REVIEW_REQUIRED'}
class Deferred(RuntimeError):pass

def pool_view(accounts,health):
    if isinstance(accounts,dict):accounts=accounts.get('accounts')
    if not isinstance(accounts,list) or not isinstance(health,dict) or health.get('protocol')!='HF16_POOL_HEALTH_V1' or not isinstance(health.get('accounts'),list):return None
    states={a.get('account_id'):a for a in health['accounts'] if isinstance(a,dict)}
    eligible={k:set() for k in ('image','video','text')};busy=set()
    for a in accounts:
        if not isinstance(a,dict):continue
        aid=a.get('id');h=states.get(aid)
        if not aid or not h or a.get('enabled') is False or a.get('ok') is False or a.get('cookie_count')==0:continue
        if a.get('quota_remaining')==0 or a.get('credits_remaining')==0 or a.get('status') in ('disabled','expired','invalid','exhausted','error'):continue
        if h.get('state') not in ('SESSION_OK_RECORDED','UNVERIFIED','BUSY','RECHECK_ON_NEXT_LEASE'):continue
        if h.get('busy'):busy.add(aid)
        for kind in eligible:
            if (h.get('media_health') or {}).get(kind,{}).get('state')!='COOLDOWN':eligible[kind].add(aid)
    return {'eligible':{k:len(v) for k,v in eligible.items()},'busy':len(busy),'total':len(accounts)}

def waiting_state(view,wait,recovering,resource_wait=False):
    if view is None:return 'WAITING_GATEWAY'
    if not any(view['eligible'].values()) or resource_wait:return 'WAITING_MUSE_ACCOUNT'
    if recovering:return 'RECONCILING'
    if wait:return 'WAITING_RESOURCE'
    return None

MESSAGES={
 'WAITING_GATEWAY':'Chờ kết nối Muse2API; giữ nguyên phiên sản xuất, tự kiểm tra lại.',
 'WAITING_MUSE_ACCOUNT':'Chưa có Muse phù hợp. Bạn có thể đăng nhập hoặc sửa từng proxy tại QUẢN LÝ MUSE; Tool tự tiếp tục khi có tài khoản phù hợp.',
 'WAITING_RESOURCE':'Đang chờ tài nguyên / Job / phụ thuộc; không kết thúc phiên sản xuất.',
 'RECONCILING':'Đang đối soát kết quả riêng; các tác vụ độc lập vẫn tiếp tục.',
}
