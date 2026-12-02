"""HF08 Studio control panel for the local GPT service. No OAuth secrets in Studio."""
from __future__ import annotations
import base64,json,os
from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QCheckBox,
    QTableWidget,QTableWidgetItem,QHeaderView,QAbstractItemView,QFileDialog,QInputDialog)
from . import managed_common as m,local_gateway as local

class ControlPanel(QWidget):
    def __init__(self,st,home):
        super().__init__(st);self.st=st;self.home=Path(home);self.busy=False;self.online=False;self.snapshot={};self.first=True
        self.muse_ready_observed=False;self.reconnect_attempts=0;self.reconnect_after=0.0
        from .cp07_live_profile_bridge import gateway_flags_path
        self.flags_path=self.home/'gateway_auto_flags.json';flags=local.auto_flags(gateway_flags_path(self.home))
        v=QVBoxLayout(self);self.status=QLabel('GPT2API: chờ kiểm tra');self.status.setWordWrap(True);v.addWidget(self.status)
        self.muse_status=QLabel('Muse2API: chờ kiểm tra');self.muse_status.setWordWrap(True);v.addWidget(self.muse_status)
        self.auto_gpt=QCheckBox('Tự khởi động GPT2API khi mở Studio');self.auto_gpt.setChecked(flags['gpt']);v.addWidget(self.auto_gpt)
        self.auto_muse=QCheckBox('Tự khởi động Muse2API đã cài khi mở Studio');self.auto_muse.setChecked(flags['muse']);v.addWidget(self.auto_muse)
        for c in (self.auto_gpt,self.auto_muse):c.toggled.connect(lambda *_:self.st.safe(self.save_flags))
        self.buttons=[]
        r=QHBoxLayout();v.addLayout(r)
        self.btn(r,'KHỞI ĐỘNG / KẾT NỐI GPT',self.start);self.btn(r,'Làm mới',self.refresh);self.btn(r,'Khởi động / kiểm tra Muse',self.muse_start)
        r=QHBoxLayout();v.addLayout(r)
        self.btn(r,'Cho phép GPT nhận Job',self.enable,True);self.btn(r,'Tạm dừng GPT',lambda:self.act('pause'),True);self.btn(r,'Dừng Gateway GPT (khi rảnh)',self.stop,True)
        v.addWidget(QLabel('TÀI KHOẢN GPT — OAuth chính thức, đăng nhập qua trình duyệt; token chỉ giữ trong RAM'))
        self.accounts=self.table(['Tên','Phiên','Model']);v.addWidget(self.accounts,1)
        r=QHBoxLayout();v.addLayout(r)
        self.btn(r,'Đăng nhập tài khoản mới',lambda:self.signin(False),True);self.btn(r,'Đăng nhập lại tài khoản chọn',lambda:self.signin(True),True);self.btn(r,'Hủy đăng nhập',lambda:self.act('cancel_signin'),True);self.btn(r,'Ngắt phiên chọn',self.logout,True)
        v.addWidget(QLabel('WORKFLOW — Studio dùng hash V8.6; ZIP contract 7.0 giữ nguyên'))
        self.wf=self.table(['Phiên bản','SHA-256']);v.addWidget(self.wf,1)
        r=QHBoxLayout();v.addLayout(r);self.btn(r,'Nhập Workflow ZIP',self.import_wf,True);self.btn(r,'Xuất chẩn đoán GPT + Studio (ZIP)',self.export)
        v.addWidget(QLabel('JOB GPT — 100 tác vụ gần nhất + tác vụ đang chạy/chờ; không tự gửi lại Job UNKNOWN'))
        self.jobs=self.table(['Dự án','Model','Trạng thái','Lỗi']);v.addWidget(self.jobs,2)
        r=QHBoxLayout();v.addLayout(r);self.btn(r,'Hủy Job được chọn',self.cancel,True);self.btn(r,'GPT LIVE MONITOR — Job chọn',self.monitor,True)
        self.timer=QTimer(self);self.timer.setInterval(7000);self.timer.timeout.connect(self.tick)
        self.sync_buttons();self.timer.start()
        # Wait until the main window is constructed. Tests on Linux never start services.
        if os.name=='nt' and not os.environ.get('HUNGPV_DISABLE_AUTO_GATEWAYS') and os.environ.get('QT_QPA_PLATFORM')!='offscreen':QTimer.singleShot(400,self.startup)
    def table(self,headers):
        t=QTableWidget(0,len(headers));t.setHorizontalHeaderLabels(headers);t.setSelectionBehavior(QAbstractItemView.SelectRows);t.setSelectionMode(QAbstractItemView.SingleSelection);t.setEditTriggers(QAbstractItemView.NoEditTriggers);t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch);return t
    def btn(self,r,text,fn,requires_online=False):
        b=QPushButton(text);b.clicked.connect(lambda:self.st.safe(fn));r.addWidget(b);self.buttons.append((b,requires_online));return b
    def sync_buttons(self):
        for b,req in self.buttons:b.setEnabled(not self.busy and (self.online or not req))
    def save_flags(self):m.atomic(self.flags_path,json.dumps({'gpt':self.auto_gpt.isChecked(),'muse':self.auto_muse.isChecked()}).encode())
    def selected(self,table,ids):
        i=table.currentRow();return ids[i] if 0<=i<len(ids) else None
    def fill(self,table,rows,old_ids,new_ids):
        old=self.selected(table,old_ids);table.setRowCount(len(rows))
        for i,row in enumerate(rows):
            for j,x in enumerate(row):table.setItem(i,j,QTableWidgetItem(str(x or '')))
        if old in new_ids:table.selectRow(new_ids.index(old))
        elif new_ids:table.selectRow(0)
    def work(self,fn,done,quiet=False):
        if self.busy:return
        self.busy=True;self.sync_buttons()
        def finish(x):
            self.busy=False
            try:done(x)
            except Exception:self.status.setText('Không cập nhật được giao diện; bấm Làm mới.')
            finally:self.sync_buttons()
        def fail(err):
            self.busy=False
            if not str(err).startswith('HTTP_409_'):
                self.online=False;self.st.gpt_panel.managed_ready=False
            self.sync_buttons()
            # Network errors are deliberately sanitized by managed_common.
            self.status.setText('GPT2API: '+str(err)[:160]+' • kiểm tra cổng / thiết lập; không tự gửi lại')
        self.st.run_worker_custom(fn,finish,fail)
    def apply_snapshot(self,d):
        self.online=True;self.snapshot=d
        self.status.setText('GPT2API: ĐÃ KẾT NỐI • '+('Tạm dừng: '+str(d.get('reason')) if d.get('paused') else 'Hàng đợi sẵn sàng')+' • '+str(d.get('version','Gateway cũ'))+' • '+str(d.get('auth_status'))+' • '+str(d.get('queued',0))+' Job chờ')
        a=d.get('accounts',[]);ids=[x['id'] for x in a];self.fill(self.accounts,[(x.get('label'),'Đã đăng nhập' if x.get('connected') else 'Cần xác thực lại',len(x.get('models',[]))) for x in a],getattr(self,'account_ids',[]),ids);self.account_ids=ids
        w=sorted(d.get('workflows',[]),key=lambda x:x.get('hash')!=self.st.gpt_panel.expected);ids=[x['hash'] for x in w];self.fill(self.wf,[(x.get('name'),x['hash']) for x in w],getattr(self,'wf_ids',[]),ids);self.wf_ids=ids
        j=d.get('jobs',[]);ids=[x['id'] for x in j];self.fill(self.jobs,[(x.get('project'),x.get('model'),x.get('state'),x.get('error')) for x in j],getattr(self,'job_ids',[]),ids);self.job_ids=ids
        self.st.gpt_panel.apply_managed_catalog(d)
    def refresh(self):self.work(lambda:m.status(),self.apply_snapshot)
    def tick(self):
        if os.name!='nt' or self.busy or self.st.workers or self.st.r8_busy():return
        from .cp07_auto_reconnect import allowed_environment,MAX_ATTEMPTS
        from time import monotonic
        pid=self.st.pid
        pending=bool(pid and self.st.r8 and self.st.r8.auto_state(pid).get('phase') in ('ufs_authoring','ufs_wait_gateway'))
        if allowed_environment() and pending and monotonic()>=self.reconnect_after and self.reconnect_attempts<MAX_ATTEMPTS:
            if not self.online or not self.muse_ready_observed or not m.port_busy() or not m.port_busy(18610):
                self.reconnect_attempts+=1;self.reconnect_after=monotonic()+30;self.startup();return
        # Observe already running services; never enable a paused queue.
        if self.online or m.port_busy():self.refresh()
    def startup(self):
        if self.busy:return
        # Both independent: one failure never prevents the other check.
        auto_gpt=self.auto_gpt.isChecked();auto_muse=self.auto_muse.isChecked();mgr=self.st.gateway_manager
        def run():
            try:g=local.start_gpt() if auto_gpt else (m.status() if m.port_busy() else None);err=''
            except Exception as e:g=None;err=str(e) if isinstance(e,m.ManagedError) else 'GPT_SERVICE_START_FAILED'
            try:msg=local.start_muse(mgr,allow_start=auto_muse)
            except Exception:msg='Muse2API: kiểm tra lại cài đặt cục bộ'
            return g,err,msg
        def done(r):
            d,err,msg=r;self.muse_status.setText(msg);self.st.load_local_muse_keys();self.st.show_gateway_state()
            self.muse_ready_observed='có account, chưa nghiệm thu render' in msg
            if d and self.muse_ready_observed:self.reconnect_attempts=0
            if d:self.apply_snapshot(d)
            else:self.online=False;self.status.setText('GPT2API: '+(err or 'Chưa chạy; tự khởi động đang tắt'))
            if 'có account, chưa nghiệm thu render' in msg:
                self.st.safe(self.st.do_refresh_accounts)
        self.work(run,done)
    def start(self):self.work(local.start_gpt,self.apply_snapshot)
    def muse_start(self):
        mgr=self.st.gateway_manager
        if not self.st.confirm('Khởi động lại kiểm tra Muse2API cục bộ nếu chưa chạy? Không tự gửi yêu cầu tạo media.'):return
        def done(msg):
            self.muse_status.setText(msg);self.st.load_local_muse_keys();self.st.show_gateway_state()
            self.muse_ready_observed='có account, chưa nghiệm thu render' in msg
            if self.muse_ready_observed:self.st.safe(self.st.do_refresh_accounts)
        self.work(lambda:local.start_muse(mgr,True),done)
    def act(self,name,**kwargs):
        def run():
            desc=m.read_descriptor();m.status(desc);result=m.action(desc,name,**kwargs)
            return result,None if name=='shutdown' else m.status(desc)
        def done(r):
            result,d=r
            if d:self.apply_snapshot(d)
            else:
                self.online=False;self.st.gpt_panel.managed_ready=False;self.status.setText('Đã yêu cầu dừng GPT2API khi rảnh. Không tự tắt Muse.')
                pid=self.st.pid
                if pid and self.st.r8 and self.st.r8.auto_enabled(pid):self.st.r8.set_auto(pid,'hold')
        self.work(run,done)
    def enable(self):
        if self.st.confirm('Cho phép GPT2API nhận Job từ các Tool cục bộ đã xác thực và tiếp tục Job chờ? Có thể sử dụng hạn mức ChatGPT. Không tự gửi lại Job UNKNOWN.'):self.act('enable')
    def stop(self):
        if self.st.confirm('Dừng GPT2API dùng chung khi không có Job đang chạy? Các Tool khác cũng sẽ mất kết nối. Job chờ được giữ lại.'):self.act('shutdown')
    def signin(self,existing):
        k=self.selected(self.accounts,getattr(self,'account_ids',[])) if existing else None
        if existing and not k:raise ValueError('Chọn tài khoản trước.')
        label=next((x['label'] for x in self.snapshot.get('accounts',[]) if x['id']==k),'GPT 01')
        if not existing:
            label,ok=QInputDialog.getText(self,'Tài khoản GPT mới','Tên nhận biết (không nhập mật khẩu):',text=label)
            if not ok or not label.strip():return
        self.act('signin',label=label,account=k)
    def logout(self):
        k=self.selected(self.accounts,getattr(self,'account_ids',[]))
        if k and self.st.confirm('Ngắt phiên GPT trên máy? Không thu hồi quyền từ xa.'):self.act('logout',account=k)
    def cancel(self):
        k=self.selected(self.jobs,getattr(self,'job_ids',[]))
        if k and self.st.confirm('Hủy Job đã chọn? Yêu cầu đã gửi có thể vẫn tính hạn mức; không tự gửi lại.'):self.act('cancel_job',job_id=k)
    def import_wf(self):
        path,_=QFileDialog.getOpenFileName(self,'Nhập Workflow ZIP có SHA256SUMS.txt','','ZIP (*.zip)')
        if not path:return
        p=Path(path)
        if p.stat().st_size>16*1024*1024:raise ValueError('ZIP vượt giới hạn 16 MB')
        self.act('import_workflow',zip_b64=base64.b64encode(p.read_bytes()).decode())
    def monitor(self):
        jid=self.selected(self.jobs,getattr(self,'job_ids',[]))
        if not jid:raise ValueError('Chọn một Job trước.')
        self.open_monitor(jid)
    def open_monitor(self,jid):
        from .hf10_monitor import LiveMonitor
        old=getattr(self,'live_monitor',None)
        if old:
            old.set_job(jid);old.show();old.raise_();old.activateWindow();return
        self.live_monitor=LiveMonitor(self.st,jid);self.live_monitor.show()
    def export(self):
        path,_=QFileDialog.getSaveFileName(self,'Lưu chẩn đoán GPT + Studio','GPT_STUDIO_DIAGNOSTIC.zip','ZIP (*.zip)')
        if not path:return
        if not path.lower().endswith('.zip'):path+='.zip'
        db=self.st.store.path
        def run():
            from .hf10_diagnostics import build
            import sqlite3
            from contextlib import closing
            try:
                d=m.read_descriptor();m.status(d);gateway=m.action(d,'diagnostics')
            except Exception:gateway={'status':'GATEWAY_UNAVAILABLE'}
            with closing(sqlite3.connect(Path(db).resolve().as_uri()+'?mode=ro',uri=True)) as conn:
                conn.row_factory=sqlite3.Row
                rows=conn.execute("SELECT category,state,detail,updated_at FROM workflow_progress WHERE category IN ('GPT2API','ZIP_APPLY') ORDER BY updated_at DESC LIMIT 100").fetchall()
                rows=list(rows)+conn.execute("SELECT kind AS category, CASE WHEN kind='HF11_IMPORT_ERROR' THEN 'FAILED' ELSE 'DONE' END AS state,detail,time AS updated_at FROM events WHERE kind IN ('HF11_IMPORT_ERROR','HF11_LOCAL_REPAIR') ORDER BY time DESC LIMIT 30").fetchall()
            m.atomic(Path(path),build(gateway,rows));return path
        self.work(run,lambda _:self.st.info('Đã xuất ZIP chẩn đoán đã lọc. Kiểm tra trước khi chia sẻ.'))
