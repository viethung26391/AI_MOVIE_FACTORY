"""Settings dialog, no paid call. Model/key changes use new connection IDs."""
from PySide6.QtCore import Qt,QTimer
from queue import Queue,Empty
from threading import Thread
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QLabel,QLineEdit,QComboBox,
    QSpinBox,QTableWidget,QTableWidgetItem,QHeaderView,QAbstractItemView,QPushButton,
    QDialogButtonBox,QMessageBox)
from .cp07_api_settings import ApiSettings
from .cp07_api_pool import LIMITS

def plain(text=''):
    w=QLabel(text);w.setTextFormat(Qt.PlainText);w.setWordWrap(True);return w

def buttons(d,v):
    b=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
    b.accepted.connect(d.accept);b.rejected.connect(d.reject);v.addWidget(b)

class ApiManager(QDialog):
    def __init__(self,home,parent=None,*,service=None):
        super().__init__(parent);self.setWindowTitle('AI Connection Manager · Claude / Gemini')
        self.resize(940,560);self.service=service or ApiSettings(home);self.data=None;self.probing=False;self.results=Queue(maxsize=1)
        self.poll=QTimer(self);self.poll.setInterval(200);self.poll.timeout.connect(self.finish_check)
        v=QVBoxLayout(self);v.addWidget(plain('Key lưu mã hóa DPAPI. Thay Key/model bằng ID mới. Nhóm quota phải tương ứng tài khoản/dự án thật; không tách nhóm để vượt hạn mức.'))
        self.status=plain();v.addWidget(self.status)
        self.table=QTableWidget(0,7);self.table.setHorizontalHeaderLabels(['ID kết nối','AI','Nhóm quota','Model','Bật','Trạng thái','Đang giữ slot'])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers);self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection);self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True);v.addWidget(self.table,1)
        r=QHBoxLayout();v.addLayout(r)
        self.actions={}
        for name,fn in [('Thêm Key',self.add),('Bật / tắt',self.toggle),('Xóa Key',self.retire),('Giới hạn quota',self.edit_limits),('Kiểm tra API',self.check),('Đồng bộ',self.sync),('Tải lại',self.refresh)]:
            b=QPushButton(name);b.clicked.connect(lambda _,fn=fn:self.safe(fn));r.addWidget(b);self.actions[name]=b
        from .cp07_credit_guard import status_text
        v.addWidget(plain('Giới hạn cục bộ không phải số dư chính thức. '+status_text()))
        self.close_button=QPushButton('Đóng');self.close_button.clicked.connect(self.accept);v.addWidget(self.close_button)
        self.safe(self.refresh)

    def reject(self):
        if not self.probing:super().reject()

    def closeEvent(self,event):
        if self.probing:event.ignore()
        else:super().closeEvent(event)

    def check(self):
        cid,m=self.current()
        from .cp07_credit_guard import require_direct_send
        require_direct_send(m['provider'],'TEXT')
        if not m['enabled']:raise ValueError('POOL_PROBE_ENABLE_FIRST')
        if QMessageBox.question(self,'Kiểm tra API','Gửi đúng một yêu cầu JSON nhỏ tới Key đã chọn; có thể tính phí. Tiếp tục?')!=QMessageBox.Yes:return
        revision=self.data['vault']['revision'];binding=self.data['binding'];service=self.service.service
        self.probing=True
        for b in self.actions.values():b.setEnabled(False)
        self.close_button.setEnabled(False);self.status.setText('Đang kiểm tra '+cid+' · Không tự gửi lại.')
        q=self.results
        def work():
            from .cp07_api_health import check_connection
            try:q.put((True,check_connection(service,cid,expected_revision=revision,expected_binding=binding)))
            except Exception:q.put((False,{'state':'PROBE_NOT_COMPLETED','connection_id':cid}))
        Thread(target=work,daemon=True,name='CP07-api-health').start();self.poll.start()

    def finish_check(self):
        try:ok,value=self.results.get_nowait()
        except Empty:return
        self.poll.stop();self.probing=False;self.close_button.setEnabled(True)
        self.safe(self.refresh)
        self.status.setText('Kiểm tra '+value['connection_id']+' · '+value['state']+' · Không tự thử lại.')

    def safe(self,fn):
        try:fn()
        except Exception as ex:
            # Only fixed status codes are rendered, never a raw exception.
            code=str(ex).split(' · ',1)[0]
            import re
            if not re.fullmatch('[A-Z0-9_]{1,100}',code):code='API_SETTINGS_FAILED'
            self.status.setText(code+' — Tải lại cấu hình; không tự gửi AI.')
            self.data=None
            for name,b in self.actions.items():b.setEnabled(name=='Tải lại')

    def refresh(self):
        self.data=self.service.snapshot();d=self.data
        pool=d['pool'] or {};rows=d['vault']['connections'];self.table.setRowCount(len(rows))
        for i,(cid,m) in enumerate(sorted(rows.items())):
            p=pool.get('connections',{}).get(cid,{})
            vals=(cid,m['provider'],m['group_id'],m['model_id'],'Có' if m['enabled'] else 'Không',
                  p.get('state','UNVERIFIED') if d['synced'] else 'SYNC_REQUIRED',p.get('usage',{}).get('concurrency',0))
            for j,x in enumerate(vals):self.table.setItem(i,j,QTableWidgetItem(str(x)))
        self.status.setText('Đã đồng bộ · quota cục bộ, chưa xác minh live' if d['synced'] else
                            'Chưa có Pool hoặc cần đồng bộ kho Key / quota.')
        editable=d['synced'] or d['binding'] is None
        for name,b in self.actions.items():b.setEnabled(editable or name in ('Đồng bộ','Tải lại'))
        from .cp07_credit_guard import direct_block_reason
        if all(direct_block_reason(p) is not None for p in ('CLAUDE','GEMINI')):
            self.actions['Kiểm tra API'].setEnabled(False)

    def apply(self,action,**kw):
        if self.data is None:raise ValueError('POOL_SETTINGS_RELOAD')
        self.service.mutate(action,revision=self.data['vault']['revision'],binding=self.data['binding'],**kw)
        self.refresh()

    def current(self):
        row=self.table.currentRow()
        if row<0:raise ValueError('POOL_SELECT_CONNECTION')
        cid=self.table.item(row,0).text();return cid,self.data['vault']['connections'][cid]

    def add(self):
        d=QDialog(self);d.setWindowTitle('Thêm API Key');v=QVBoxLayout(d);form=QFormLayout();v.addLayout(form)
        p=QComboBox();p.addItems(['CLAUDE','GEMINI']);cid=QLineEdit();group=QLineEdit()
        model=QLineEdit();base=QLineEdit('https://api.anthropic.com');key=QLineEdit();key.setEchoMode(QLineEdit.Password);key.setMaxLength(4096)
        output=QSpinBox();output.setRange(1,131072);output.setValue(32768)
        for label,w in [('AI',p),('ID mới (không chứa Key)',cid),('Nhóm quota (ID)',group),('Model',model),('HTTPS base Claude',base),('API Key',key),('Token đầu ra',output)]:form.addRow(label,w)
        p.currentTextChanged.connect(lambda name:base.setEnabled(name=='CLAUDE'))
        v.addWidget(plain('Key mới mặc định tắt. Giới hạn mặc định: 1 slot đồng thời mỗi scope; quota khác chưa cấu hình.'))
        buttons(d,v)
        try:
            if d.exec()!=QDialog.Accepted:return
            self.apply('add',cid=cid.text().strip(),key=key.text(),
                       metadata=dict(provider=p.currentText(),group_id=group.text().strip(),model_id=model.text().strip(),
                                     base_url=base.text().strip() if p.currentText()=='CLAUDE' else None,
                                     max_output_tokens=output.value(),enabled=False))
        finally:key.clear()

    def toggle(self):
        cid,m=self.current();self.apply('enable',cid=cid,enabled=not m['enabled'])

    def retire(self):
        cid,m=self.current()
        if m['enabled']:raise ValueError('VAULT_DISABLE_FIRST')
        if QMessageBox.question(self,'Xóa Key','Xóa Key khỏi kho mã hóa? Giữ ID và lịch sử quota.')==QMessageBox.Yes:
            self.apply('retire',cid=cid)

    def sync(self):
        if QMessageBox.question(self,'Đồng bộ','Giữ quota cũ; scope mới dùng 1 slot, các quota khác chưa cấu hình. Đồng bộ?')==QMessageBox.Yes:self.apply('sync')

    def edit_limits(self):
        d=QDialog(self);d.setWindowTitle('Giới hạn cục bộ');v=QVBoxLayout(d);form=QFormLayout();v.addLayout(form)
        c=self.data['config'];scope=QComboBox()
        for name,label in [('providers','Nhà cung cấp'),('groups','Nhóm quota'),('connections','API Key')]:scope.addItem(label,name)
        sid=QComboBox();form.addRow('Phạm vi',scope);form.addRow('ID',sid)
        fields={}
        for k in LIMITS:
            w=QLineEdit();fields[k]=w;form.addRow(k,w)
        def fill():
            rows=c[scope.currentData()];r=rows.get(sid.currentText())
            if r is None:return
            vals=r if scope.currentData()=='providers' else r['limits']
            for k,w in fields.items():w.setText('' if vals[k] is None else str(vals[k]))
        def reset():
            sid.clear();sid.addItems(sorted(c[scope.currentData()]));fill()
        scope.currentIndexChanged.connect(lambda _:reset());sid.currentIndexChanged.connect(lambda _:fill());reset()
        buttons(d,v)
        if d.exec()==QDialog.Accepted:
            vals={}
            for k,w in fields.items():
                raw=w.text().strip()
                if raw and (not raw.isascii() or not raw.isdigit() or len(raw)>13):raise ValueError('POOL_LIMIT_INVALID')
                vals[k]=int(raw) if raw else None
            self.apply('limits',scope=scope.currentData(),scope_id=sid.currentText(),budget=vals)

def open_manager(st):
    if st.workers or st.r8.busy() or st.gpt_panel.inflight:raise ValueError('POOL_INFLIGHT_CONFIG_BUSY')
    ApiManager(st.home,st).exec()
