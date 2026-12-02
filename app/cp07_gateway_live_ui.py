"""Gateway monitor in Studio; no new paid operations or worker UI access."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget,QVBoxLayout,QLabel,QTableWidget,QTableWidgetItem,QHeaderView,QAbstractItemView,QPushButton
from .hf16_live import Poller
from .cp07_gateway_live import gateway_snapshot,account_rows,gpt_counts

class GatewayPane(QWidget):
    def __init__(self):
        super().__init__();self.poller=Poller(interval=5,label='Muse');self.scope=None
        self.summary=QLabel('Gateway · Chưa đọc trạng thái')
        self.summary.setTextFormat(Qt.PlainText);self.summary.setWordWrap(True);self.summary.setObjectName('hf13Muted')
        v=QVBoxLayout(self);self.status=QLabel('Snapshot Gateway cục bộ · chỉ đọc')
        self.status.setTextFormat(Qt.PlainText);self.status.setWordWrap(True);v.addWidget(self.status)
        self.refresh_button=QPushButton('Làm mới trạng thái Gateway (chỉ đọc)');self.refresh_button.clicked.connect(self.request_refresh);v.addWidget(self.refresh_button)
        self.table=QTableWidget(0,9)
        self.table.setHorizontalHeaderLabels(['Profile Muse','Account ID','Trạng thái','Lease','Cooldown (s)','Lỗi Proxy','Image','Video','Job đã đối chiếu'])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers);self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True);v.addWidget(self.table,1)
        self.jobs=QTableWidget(0,6)
        self.jobs.setHorizontalHeaderLabels(['Dự án','Job ID','Loại','Account','Trạng thái','Stage'])
        self.jobs.setEditTriggers(QAbstractItemView.NoEditTriggers);self.jobs.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive);self.jobs.horizontalHeader().setStretchLastSection(True);v.addWidget(self.jobs,1)

    def request_refresh(self):
        # Reuse the same poller; never open a second client or start a second worker.
        self.poller.next_at=0
        self.refresh_button.setEnabled(False)

    def tick(self,st,gpt,project_ids,*,visible=False):
        home=str(st.store.path.parent);scope=(home,tuple(sorted(project_ids)))
        if scope!=self.scope:
            # Do not multiply in-flight GETs on scope change. Wait until old
            # worker has returned, then discard old data before showing new.
            if self.poller.busy:
                self.poller.next_at=float('inf')
                self.poller.tick(lambda:{'jobs':[]})
                if self.poller.busy:
                    self.summary.setText('Gateway · Đang đổi phạm vi');self.table.setRowCount(0);self.jobs.setRowCount(0);return
            self.poller=Poller(interval=5,label='Muse');self.scope=scope
        def prepare():
            client=st.muse_client()  # capture Qt fields only on GUI thread
            def fetch():
                try:return gateway_snapshot(client,home,scope[1])
                finally:client.session.close()
            return fetch
        self.poller.tick(None,prepare=prepare)
        data=self.poller.snapshot
        self.refresh_button.setEnabled(not self.poller.busy)
        # The inherited profile source remains authoritative; older embedded
        # hosts without that interface expose the local Store mapping only.
        source=getattr(st,'muse_profile_rows',None)
        profiles=tuple(source() if callable(source) else st.store.login_profiles()) if data else ()
        rows=account_rows(data,profiles,stale=self.poller.stale) if data else []
        counts=gpt_counts(gpt.snapshot,gpt.stale)
        g='GPT: chưa xác minh' if counts is None else 'GPT: '+str(counts['running'])+' chạy / '+str(counts['queued'])+' chờ'
        if not data or self.poller.stale or any(x['stale'] for x in rows):m='Muse: chưa xác minh hiện tại'
        else:m='Muse: '+str(sum(r['busy'] for r in rows))+'/'+str(len(rows))+' lease bận · '+str(sum(r['state']=='PROXY_COOLDOWN' for r in rows))+' cooldown'
        self.summary.setText(g+'\n'+m)
        self.status.setText(self.poller.state+' · '+m+' · Pool là trạng thái Gateway ghi nhận, không xác nhận tài khoản đã test live. '
                            'Job TEXT/QC/nhạc: mẫu tối đa 8 receipt đang chờ; Image/Video xem bảng Job Studio. '
                            'Không gán Job khi thiếu Account ID. '+('Có dữ liệu chưa đọc hết. ' if data.get('truncated') else '')+
                            'Lỗi đọc Job: '+str(data.get('lookup_errors',0))+
                            (' · FIX01G media receipt' if data.get('media_protocol') else ' · Chưa xác minh FIX01G')+
                            (' · Lỗi lưu trạng thái Pool' if data.get('persistence_error') else ''))
        if not visible:return
        self.table.setRowCount(len(rows))
        for i,r in enumerate(rows):
            vals=(r['profile'],r['account_id'],('[CŨ] ' if r['stale'] else '')+r['state'],
                  'Bận' if r['busy'] else 'Không bận',r['cooldown'],r['proxy_errors'],r['image'],r['video'],r['task'])
            for j,val in enumerate(vals):self.table.setItem(i,j,QTableWidgetItem(str(val)))
        jobs=data.get('jobs',[]);self.jobs.setRowCount(len(jobs))
        import time
        from .cp07_gateway_live import profile_labels
        names=profile_labels(profiles)
        for i,r in enumerate(jobs):
            old=self.poller.stale or time.time()-r['observed_at']>15
            name=names.get(r['account_id'],r['account_id'])
            vals=(r['project_id'],r['id'],r['task'],name,('[CŨ] ' if old else '')+r['state'],r['stage'])
            for j,val in enumerate(vals):self.jobs.setItem(i,j,QTableWidgetItem(str(val)))
