"""Read local direct pool state, never submit requests or infer heartbeat."""
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget,QVBoxLayout,QLabel,QTableWidget,QTableWidgetItem,QAbstractItemView
from .hf16_live import Poller
from .cp07_credit_guard import status_text

def read_pool(home):
    if not (Path(home)/'hf16'/'direct_api_pool_v1.sqlite').is_file():
        return {'state':'NOT_CONFIGURED','connections':{},'jobs':[]}
    from .cp07_api_settings import ApiSettings
    d=ApiSettings(home).snapshot()
    if not d['synced']:return {'state':'SYNC_REQUIRED','connections':{},'jobs':[]}
    return dict(d['pool'],state='LOCAL_ONLY')

class DirectPoolPane(QWidget):
    def __init__(self):
        super().__init__();self.poller=Poller(interval=5,label='Direct API Pool');self.home=None
        self.summary=QLabel('Claude / Gemini · Chưa đọc Pool');self.summary.setWordWrap(True)
        self.summary.setTextFormat(Qt.PlainText);self.summary.setObjectName('hf13Muted')
        v=QVBoxLayout(self);self.status=QLabel('Chỉ đọc quota/lease cục bộ, không phải heartbeat.')
        self.status.setWordWrap(True);v.addWidget(self.status)
        policy=QLabel(status_text());policy.setTextFormat(Qt.PlainText);policy.setWordWrap(True);v.addWidget(policy)
        self.keys=self.table(v,['Key ID','AI','Nhóm','Health','Slot giữ / giới hạn','RPM','TPM'])
        self.jobs=self.table(v,['Key ID','Dự án','Task','ID nhiệm vụ','Lease'])
    @staticmethod
    def table(v,headers):
        w=QTableWidget(0,len(headers));w.setHorizontalHeaderLabels(headers)
        w.setEditTriggers(QAbstractItemView.NoEditTriggers);w.horizontalHeader().setStretchLastSection(True)
        v.addWidget(w,1);return w
    @staticmethod
    def fill(table,rows):
        table.setRowCount(len(rows))
        for i,row in enumerate(rows):
            for j,x in enumerate(row):table.setItem(i,j,QTableWidgetItem(str(x)))
    def tick(self,home,*,visible=False):
        home=str(Path(home).resolve())
        if home!=self.home:
            self.home=home;self.poller=Poller(interval=5,label='Direct API Pool')
            self.keys.setRowCount(0);self.jobs.setRowCount(0)
        self.poller.tick(lambda:read_pool(home));d=self.poller.snapshot
        prefix='[CŨ] ' if self.poller.stale else ''
        if not d or d.get('state')!='LOCAL_ONLY':
            self.summary.setText(prefix+'Claude / Gemini · '+(d or {}).get('state','Chưa đọc'))
            self.status.setText('Chưa có dữ liệu Pool đồng bộ.')
            if visible:self.fill(self.keys,[]);self.fill(self.jobs,[])
            return
        rows=d['connections'];jobs=d['jobs']
        self.summary.setText(prefix+'Claude / Gemini · slot giữ cục bộ\n'+' · '.join(
            p+': '+str(d['providers'].get(p,{}).get('usage',{}).get('concurrency',0)) for p in ('CLAUDE','GEMINI')))
        self.status.setText(prefix+'READY = kết quả kiểm tra trước đó; SEND_CLAIMED = đã giữ quyền gửi, không xác nhận server đang chạy. UNKNOWN vẫn giữ slot.'
            +(' · Chỉ hiển thị 200 lease đầu' if d.get('jobs_truncated') else ''))
        if visible:
            self.fill(self.keys,[(cid,r['provider'],r['group_id'],prefix+r['state'],
                str(r['usage']['concurrency'])+'/'+str(r['limits']['concurrency']),r['usage']['rpm'],r['usage']['tpm']) for cid,r in sorted(rows.items())])
            self.fill(self.jobs,[(j['connection_id'],j['project_id'],j['task'],j['task_id'],prefix+j['state']) for j in jobs])
