"""Read-only, project-scoped progress presentation for HF16 P3. No AI calls."""
from datetime import datetime,timezone,timedelta
from pathlib import Path
import json
from PySide6.QtWidgets import QWidget,QVBoxLayout,QLabel,QPlainTextEdit,QPushButton
from . import gpt_gateway_link as link

VN=timezone(timedelta(hours=7))
def vn_time(value):
    try:
        d=datetime.fromisoformat(value)
        if d.tzinfo is None:return value+' (chưa rõ múi giờ)'
        return d.astimezone(VN).strftime('%d/%m/%Y %H:%M:%S')
    except (TypeError,ValueError):return str(value or '—')

def load_status(home,pid):
    if not pid or not link.ID.fullmatch(pid):return {},{}
    root=Path(home)/'gpt2api_link'/pid
    try:
        rec=link.load(root/'current.json')
        if rec.get('project_id')!=pid:return {},{}
        folder=Path(rec['request_path']).parent.resolve()
        if root.resolve() not in folder.parents:return rec,{}
        status=folder/'research_status.json'
        if status.is_file() and status.stat().st_size<512*1024:return rec,link.load(status)
        # P2 blocked history still visible without migration or mutation.
        pack=folder/'research_pack.json'
        if not pack.is_file() or pack.stat().st_size>4*1024*1024:return rec,{}
        obj=link.load(pack);facts=obj.get('facts',[])
        if obj.get('project_id')!=pid or obj.get('request_id')!=rec.get('request_id'):return rec,{}
        return rec,{'state':'RESEARCH_BLOCKED' if obj.get('status')=='INSUFFICIENT' else obj.get('status'),'round':'Lịch sử','source_count':len(obj.get('sources',[])),'fact_count':len(facts),'error_count':len(obj.get('errors',[])),'missing':obj.get('missing',[]),'topics':[{'id':t['id'],'scope':t['scope'],'accepted':sum(f['topic_id']==t['id'] for f in facts),'min_facts':t['min_facts'],'study_required':t['study_required'],'study_count':sum(f['topic_id']==t['id'] and f['kind']=='STUDY' for f in facts)} for t in obj.get('plan',{}).get('topics',[])],'errors':obj.get('errors',[])[-20:],'rejected':obj.get('rejected',[])}
    except (OSError,ValueError,KeyError,TypeError):return {},{}

STATE={'RESEARCH_PENDING':'Đang nghiên cứu','RESEARCH_BLOCKED':'CHẶN BIÊN KỊCH — thiếu bằng chứng','PLANNING':'Lập kế hoạch','FETCHING':'Tìm và tải nguồn','FACT_CHECK':'Đối chiếu dữ kiện','REVIEWED':'Đã rà soát một vòng','EVIDENCE_READY':'Đủ dữ kiện theo kiểm tra AI','NOT_REQUIRED':'Không yêu cầu nghiên cứu','SUBMIT_PENDING':'Đang đối chiếu gửi Job','QUEUED':'Đã xếp hàng biên kịch','RUNNING':'Đang xử lý GPT','DRAFT_READY':'Nháp đã nhận','IMPORTED':'Đã nhập nháp','REVIEW_REQUIRED':'Cần kiểm tra','FAILED':'Lỗi','UNKNOWN':'Chưa rõ kết quả'}

class ProjectReadout(QWidget):
    def __init__(self,st):
        super().__init__();self.st=st;self.last=None;v=QVBoxLayout(self);v.setContentsMargins(0,0,0,0)
        self.title=QLabel('DỰ ÁN ĐANG CHỌN — chỉ đọc');self.title.setObjectName('hf13Section');v.addWidget(self.title)
        self.summary=QLabel('Chưa có dự án');self.summary.setWordWrap(True);v.addWidget(self.summary)
        self.idea=QPlainTextEdit();self.idea.setReadOnly(True);self.idea.setPlaceholderText('Ý tưởng đã lưu trong dự án');self.idea.setMaximumHeight(110);v.addWidget(self.idea)
    def refresh(self):
        pid=self.st.pid;p=self.st.store.project(pid) if pid else None
        if not p:
            if self.last is not None:self.summary.setText('Chưa có dự án');self.idea.clear();self.last=None
            return
        key=(pid,p['revision'],p['title'],p['idea'],p['language'],p['target_sec'],p['subtitles'])
        if self.last==key:return
        self.last=key
        from .hf12_director import planning_contract
        try:d=planning_contract(self.st.store,pid) or {}
        except (ValueError,OSError):d={}
        self.summary.setText(f"{p['title']}  ·  REV {p['revision']}\n{p['mode']}  |  {p['style']}  |  {p['aspect']}\n{p['episodes']} tập × {p['target_sec']}s thành phẩm · nguồn {d.get('source_seconds','—')}s\nThoại: {p['language']}  |  Phụ đề: {p['subtitles']}")
        self.idea.setPlainText(p['idea'])

class ResearchPanel(QWidget):
    def __init__(self,st):
        super().__init__();self.st=st;self.last=None;v=QVBoxLayout(self);v.setContentsMargins(0,0,0,0)
        t=QLabel('RESEARCH INTELLIGENCE · TIẾN ĐỘ THỰC');t.setObjectName('hf13Section');v.addWidget(t)
        self.state=QLabel('Chưa có dữ liệu');self.state.setWordWrap(True);v.addWidget(self.state)
        self.counts=QLabel('');self.counts.setWordWrap(True);v.addWidget(self.counts)
        self.topics=QLabel('');self.topics.setWordWrap(True);v.addWidget(self.topics)
        self.data=QPlainTextEdit();self.data.setReadOnly(True);v.addWidget(self.data,1)
        self.hint=QLabel('COMPLETED của GPT không đồng nghĩa dữ kiện đạt. Không ước đoán tiến độ.');self.hint.setWordWrap(True);v.addWidget(self.hint)
    def refresh(self):
        if not self.isVisible():return
        rec,s=load_status(self.st.store.path.parent,self.st.pid)
        key=(self.st.pid,json.dumps([rec.get('state'),rec.get('validation_error'),rec.get('fact_audit'),s],ensure_ascii=False,sort_keys=True))
        if key==self.last:return
        self.last=key;state=rec.get('state') or ''
        self.state.setText(STATE.get(state,state or 'Chưa có yêu cầu')+(' · '+str(rec['validation_error']) if rec.get('validation_error') else ''))
        if not s:self.counts.clear();self.topics.clear();self.data.setPlainText('Chưa có bằng chứng lưu cho yêu cầu hiện tại.');return
        self.counts.setText(f"Nguồn: {s.get('source_count',0)}  ·  Dữ kiện: {s.get('fact_count',0)}  ·  Lỗi nguồn: {s.get('error_count',0)}"+ (f" (cũ {s['inherited_error_count']}, mới {s['new_error_count']}) · Khôi phục: {s.get('revalidated_count',0)}" if 'new_error_count' in s else ''))
        self.topics.setText('\n'.join(f"{t['scope']}: {t['accepted']}/{t['min_facts']} dữ kiện tối thiểu"+(' — THIẾU' if t['id'] in s.get('missing',[]) else '') for t in s.get('topics',[])))
        out=[STATE.get(s.get('state'),str(s.get('state') or '—')),f"Vòng {s.get('round','—')}/2   ·   Nguồn: {s.get('source_count',0)}   ·   Dữ kiện: {s.get('fact_count',0)}   ·   Lỗi nguồn: {s.get('error_count',0)}",'Cập nhật: '+vn_time(s.get('updated_at')),'']
        for t in s.get('topics',[]):
            out.append(f"{t['id']} · {t['scope']}  —  {t['accepted']}/{t['min_facts']} dữ kiện tối thiểu"+(' · nghiên cứu '+str(t['study_count']) if t.get('study_required') else ''))
        if s.get('missing'):out+=['','Thiếu: '+', '.join(s['missing'])]
        if s.get('facts'):out+=['','DỮ KIỆN ĐƯỢC AI RÀ SOÁT']+[f.get('id','')+' · '+f.get('claim_vi','')+' · '+f.get('source_id','') for f in s['facts']]
        if s.get('sources'):out+=['','TÀI LIỆU ĐÃ TẢI']+[x.get('id','')+' · '+x.get('title','')+'\n'+x.get('url','')+' · '+str(x.get('date','NOT_REPORTED')) for x in s['sources']]
        if s.get('citation_warnings'):out+=['','CẢNH BÁO TRÍCH DẪN — KHÔNG CHẶN']+[str(e.get('id'))+' · '+', '.join(e.get('warnings',[])) for e in s['citation_warnings']]
        audit=rec.get('fact_audit') or {}
        if audit:out+=['','KẾT LUẬN CHUYÊN MÔN GPT: '+str(audit.get('state')),str(audit.get('review',{}).get('summary_vi',''))]+['GPT cần sửa: '+str(x) for x in audit.get('review',{}).get('unsupported',[])]+['Cảnh báo Tool (không chặn): '+str(x) for x in audit.get('warnings',[])]
        if s.get('rejected'):out+=['','DỮ KIỆN BỊ LOẠI']+[str(e.get('id'))+' · '+str(e.get('error')) for e in s['rejected']]
        if s.get('errors'):out+=['','LỖI TRUY XUẤT (gần nhất)']+[('Lịch sử · ' if e.get('history')=='INHERITED' else 'Vòng này · ' if e.get('history')=='CURRENT' else '')+str(e.get('topic'))+' · '+str(e.get('provider',''))+' · '+str(e.get('error'))+'\n'+str(e.get('value','')) for e in s['errors']]
        scroll=self.data.verticalScrollBar();pos=scroll.value();self.data.setPlainText('\n'.join(out));scroll.setValue(pos)
