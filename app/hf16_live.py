"""HF16 FIX01: bounded read-only Gateway job snapshot for the unified monitor.
No AI requests, no queue mutations, no credentials or prompts in rows.
"""
from queue import Queue, Empty
from threading import Thread
from time import monotonic

TASKS = {
    'SCREENPLAY': 'GPT · Biên kịch', 'SCRIPT_REPAIR': 'GPT · Sửa kịch bản',
    'REPAIR_SHOT': 'GPT · Sửa Shot', 'SHOT_DIRECTION': 'GPT · Chỉ đạo Shot',
    'DIRECTION_FIX': 'GPT · Sửa chỉ đạo', 'REVIEW_SHOTS': 'GPT · QC Shot',
    'EDIT_DECISION': 'GPT · Cắt dựng', 'PICTURE_REVIEW': 'GPT · Duyệt bản dựng',
    'MUSIC_SPOTTING': 'GPT · Chỉ đạo nhạc', 'MIX_GAIN': 'GPT · Phối âm',
    'FINAL_REVIEW': 'GPT · Final QC',
    'RESEARCH_PLAN':'GPT · Lập kế hoạch nghiên cứu', 'FACT_CHECK':'GPT · Kiểm chứng dữ kiện', 'FACT_AUDIT':'GPT · Kiểm tra dữ kiện kịch bản','FACT_REPAIR':'GPT · Sửa nội dung khoa học',
}

def job_rows(snapshot, projects):
    """All returned GPT jobs, active first, stable real IDs; never invent a status."""
    names = {p['id']: p['title'] for p in projects}
    labels = {a['id']: a.get('label') or '—' for a in snapshot.get('accounts', [])}
    seen = set(); rows = []
    jobs = sorted(snapshot.get('jobs', []), key=lambda j: j.get('state') not in ('RUNNING', 'QUEUED'))
    for j in jobs:
        jid = j.get('id')
        if not jid or jid in seen: continue
        seen.add(jid)
        title = names.get(j.get('project'), j.get('project') or '—')
        kind = TASKS.get(j.get('task'), 'GPT · Biên kịch' if j.get('kind') == 'MOVIE_DRAFT' else 'GPT · Nhiệm vụ')
        model = ' / '.join(str(v) for v in (j.get('model'),j.get('effort')) if v)
        account = labels.get(j.get('account'), '—')
        status = str(j.get('state') or '—') + (' · '+str(j['error']) if j.get('error') else '')
        rows.append((title,kind,account+' · '+model,status,jid))
    return rows

class Poller:
    """One independent local status request at a time; no UI access from worker."""
    def __init__(self, interval=5, clock=monotonic, label='GPT'):
        self.interval=interval; self.clock=clock; self.next_at=0; self.busy=False
        self.results=Queue(maxsize=1); self.snapshot={}; self.state='Chưa kiểm tra GPT'
        self.updated=None; self.stale=True; self.label=label; self.state='Chưa kiểm tra '+label
    def tick(self, fetch, *, prepare=None):
        try: ok, value=self.results.get_nowait()
        except Empty: pass
        else:
            self.busy=False
            if ok:
                self.snapshot=value; self.updated=self.clock(); self.stale=False
                self.state=self.label+': đã cập nhật'
            else:
                self.stale=True; self.state=self.label+': không đọc được Gateway; dữ liệu cũ (nếu có)'
        now=self.clock()
        if self.updated is not None and now-self.updated>max(15,self.interval*3):
            self.stale=True;self.state=self.label+': dữ liệu cũ; đang chờ làm mới'
        if self.busy or now<self.next_at:return
        self.next_at=now+self.interval
        if prepare is not None:
            try:fetch=prepare()
            except Exception:
                self.stale=True;self.state=self.label+': chưa có kết nối; dữ liệu cũ (nếu có)';return
        self.busy=True
        queue=self.results
        def run():
            try:
                value=fetch()
                if not isinstance(value,dict) or not isinstance(value.get('jobs'),list):raise ValueError('bad snapshot')
                queue.put((True,value))
            except Exception:queue.put((False,None))
        Thread(target=run,daemon=True,name='HF16-local-job-monitor').start()
