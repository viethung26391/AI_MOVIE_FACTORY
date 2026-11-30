"""Local read-only Studio Job monitor. No extra provider calls, no competing workers."""
from pathlib import Path
import json,time
from PySide6.QtCore import QTimer,QUrl,Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QLabel,QTableWidget,QTableWidgetItem,QHeaderView,QPushButton,QPlainTextEdit
from .production_control import identity
from .progress import clean_progress_detail

class MuseMonitor(QDialog):
    def __init__(self,st,pid):
        super().__init__(st);self.st=st;self.pid=pid;self.items=[];self.signature=None
        self.setWindowTitle('PRO CINEMA  •  MUSE LIVE MONITOR');self.resize(1080,650)
        v=QVBoxLayout(self);title=QLabel('MUSE LIVE  •  '+str(st.store.project(pid)['title']));title.setObjectName('workspaceTitle');v.addWidget(title)
        h=QHBoxLayout();v.addLayout(h);self.cards=[]
        for label in ('Đang xử lý','Đã tải','Lỗi','Chưa rõ'):
            c=QLabel(label+'\n—');c.setAlignment(Qt.AlignCenter);c.setStyleSheet('font-size:18px;font-weight:600;padding:16px;border:1px solid #64748b;border-radius:10px;');h.addWidget(c);self.cards.append((label,c))
        v.addWidget(QLabel('Các thẻ phía trên chỉ đếm media. TEXT có thống kê riêng; receipt cục bộ không phải heartbeat Gateway.'))
        self.text_summary=QLabel('TEXT · Chưa đọc receipt');self.text_summary.setWordWrap(True);self.text_summary.setTextFormat(Qt.PlainText);v.addWidget(self.text_summary)
        v.addWidget(QLabel('Dữ liệu Job Studio của dự án hiện tại. Account chỉ hiển thị khi Gateway trả ID xác thực; thời gian là dữ liệu báo cáo, không phải % render.'))
        self.table=QTableWidget(0,6);self.table.setHorizontalHeaderLabels(['Tài nguyên','Loại','Trạng thái','Profile Muse','Thời gian (s)','Job']);self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows);self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers);self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch);v.addWidget(self.table,2)
        self.detail=QPlainTextEdit();self.detail.setReadOnly(True);v.addWidget(self.detail,1)
        self.table.itemSelectionChanged.connect(self.show_detail)
        b=QPushButton('Mở ảnh / video đã tải');b.clicked.connect(self.open_media);v.addWidget(b)
        close=QPushButton('Đóng — Job vẫn chạy');close.clicked.connect(self.accept);v.addWidget(close)
        self.timer=QTimer(self);self.timer.setInterval(2200);self.timer.timeout.connect(self.refresh);self.timer.start();self.finished.connect(lambda _:self.timer.stop());self.refresh()
    def refresh(self):
        # Never load the entire raw gateway history or credentials into UI. Limit active/recent tasks.
        store=self.st.store
        jobs=store.many('SELECT id,shot_id,kind,status,media_path,error,response_json AS raw,created_at FROM muse_jobs WHERE project_id=? ORDER BY created_at DESC,rowid DESC LIMIT 200',(self.pid,))
        counts=store.many('SELECT LOWER(status) state,COUNT(*) n FROM muse_jobs WHERE project_id=? GROUP BY LOWER(status)',(self.pid,));d={r['state']:r['n'] for r in counts}
        vals=[sum(d.get(x,0) for x in ('submitting','started','queued','pending','running','processing','in_progress','completed')),d.get('downloaded',0),sum(d.get(x,0) for x in ('failed','error','cancelled','canceled','preflight_failed')),sum(d.get(x,0) for x in ('unknown','legacy_review'))]
        data=[]
        for j in jobs:
            try:raw=json.loads(j.get('raw') or '{}');raw=raw.get('gateway_raw',raw)
            except (ValueError,TypeError,AttributeError):raw={}
            if not isinstance(raw,dict):raw={}
            ident=identity(store,j['id']);profile=ident['profile_label'];account=raw.get('account')
            if not ident['profile_id'] and profile=='CHƯA XÁC ĐỊNH PROFILE' and isinstance(account,str) and account and all(c.isalnum() or c in '-_' for c in account) and len(account)<=100:profile='Gateway ID '+account+' (chưa map Profile)'
            data.append(dict(j,profile=profile,elapsed=raw.get('total_elapsed',raw.get('elapsed','—')),queue=raw.get('queue_elapsed','—'),attempt=raw.get('attempt','—')))
        from .hf15_auto import receipt_rows
        root=store.path.parent
        receipts=receipt_rows(root/'fix01j'/self.pid)+receipt_rows(root/'hf15'/self.pid)
        profiles={x['gateway_account_id']:x['label'] for x in store.login_profiles() if x.get('gateway_account_id')}
        extra=[]
        for x in receipts:
            st=x['state'];stage=x.get('stage','');aid=x.get('account_id','');domain=x.get('approval_domain','')
            label=(profiles.get(aid,'Gateway ID '+aid) if aid else 'Chưa xác minh')
            vals[0]+=st in ('QUEUED','RUNNING','SUBMIT_PENDING');vals[1]+=st=='COMPLETED';vals[2]+=st=='FAILED';vals[3]+=st=='UNKNOWN'
            extra.append({'id':x['id'],'shot_id':x.get('input_sha256','')[:12],'kind':x.get('mode','MEDIA'),'status':st+' · '+stage,'profile':label,'elapsed':'—','queue':'—','attempt':x.get('recovery_attempts',0),'media_path':'','error':x.get('error','')+(' · Chờ quyền '+domain if domain else '')+' · Checkpoint '+str(max(0,int(time.time()-x.get('updated_at',time.time()))))+'s trước (không phải heartbeat)'})
        from .cp07_muse_monitor_rows import text_monitor_rows
        text_rows,text_summary=text_monitor_rows(root,self.pid,store.login_profiles())
        self.text_summary.setText(text_summary)
        data=text_rows+extra+data
        for (label,c),n in zip(self.cards,vals):c.setText(str(n)+'\n'+label)
        sig=[(x['id'],x['status'],x['profile'],x['elapsed'],x['queue'],x['attempt'],x['media_path'],x['error']) for x in data]
        if sig==self.signature:return
        chosen=self.items[self.table.currentRow()]['id'] if 0<=self.table.currentRow()<len(self.items) else None
        self.signature=sig;self.items=data;self.table.setRowCount(len(data))
        for i,j in enumerate(data):
            for k,val in enumerate([j['shot_id'],j['kind'],j['status'],j['profile'],j['elapsed'],j['id']]):self.table.setItem(i,k,QTableWidgetItem(str(val)))
            if j['id']==chosen:self.table.selectRow(i)
        self.show_detail()
    def selected(self):
        i=self.table.currentRow();return self.items[i] if 0<=i<len(self.items) else None
    def show_detail(self):
        j=self.selected()
        if not j:self.detail.setPlainText('Chọn một Job để xem chi tiết.');return
        self.detail.setPlainText('Tài nguyên: '+j['shot_id']+'\nProfile: '+j['profile']+'\nThời gian chờ: '+str(j['queue'])+'s\nLần thực hiện: '+str(j['attempt'])+'\nLỗi: '+clean_progress_detail(j['error']))
    def open_media(self):
        j=self.selected()
        if j and j['media_path'] and Path(j['media_path']).is_file():QDesktopServices.openUrl(QUrl.fromLocalFile(j['media_path']))
