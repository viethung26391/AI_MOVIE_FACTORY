"""Read-only monitor pane plus compact sidebar summary on every Studio page."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget,QVBoxLayout,QLabel,QTableWidget,QTableWidgetItem,QHeaderView,QAbstractItemView
from .hf16_live import Poller
from .cp07_live_snapshot import snapshot,PROVIDERS


class MultiAIPane(QWidget):
    def __init__(self):
        super().__init__();self.poller=Poller(interval=5);self.scope=None;self.signature=None
        self.summary=QLabel('Multi-AI · Chưa đọc receipt')
        self.summary.setWordWrap(True);self.summary.setTextFormat(Qt.PlainText)
        self.summary.setObjectName('hf13Muted')
        v=QVBoxLayout(self);self.status=QLabel('Dữ liệu cục bộ, không phải heartbeat AI.')
        self.status.setWordWrap(True);self.status.setTextFormat(Qt.PlainText);v.addWidget(self.status)
        self.table=QTableWidget(0,8)
        self.table.setHorizontalHeaderLabels(['Dự án','AI','Nhiệm vụ','Nguồn','Trạng thái receipt','Kết nối','Model','Cập nhật (s)'])
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.horizontalHeader().setStretchLastSection(True);v.addWidget(self.table,1)

    def tick(self,home,project_ids,*,visible=False):
        scope=(str(home),tuple(sorted(project_ids)))
        if scope!=self.scope:
            self.scope=scope;self.poller=Poller(interval=5);self.signature=None
            self.table.setRowCount(0)
        self.poller.tick(lambda:snapshot(scope[0],scope[1]))
        data=self.poller.snapshot
        if not data:
            self.summary.setText('Multi-AI · Chưa có snapshot')
            self.status.setText('Chưa có dữ liệu receipt; không xác nhận AI đang chạy.')
            return
        prefix='[CŨ] ' if self.poller.stale else ''
        self.summary.setText(prefix+'Multi-AI · Receipt chờ/đã khóa/chưa rõ\n'+
            '\n'.join(p+': '+str(data['summary'][p]['unresolved']) for p in PROVIDERS)+
            '\nChưa gán: '+str(data['unassigned'])+' · Không phải số Job live')
        self.status.setText(prefix+'Receipt cục bộ · Router và Exchange là hai lớp, có thể cùng một nhiệm vụ. '
            'Không suy ra số request tính phí hoặc máy chủ đang chạy. '
            'Bản ghi không đọc được: '+str(data['invalid_receipts'])+
            (' · Giới hạn mẫu, chưa hiển thị hết' if data['truncated'] else ''))
        if visible:
            rows=data['jobs'];sig=(self.poller.stale,rows)
            if sig==self.signature:return
            self.signature=sig;self.table.setRowCount(len(rows))
            for i,r in enumerate(rows):
                vals=(r['project_id'],r['provider'],r['task'],r['layer'],
                      prefix+r['state_label']+(' · Receipt cũ' if r['stale_claim'] else ''),
                      r['connection'],r['model'],r['receipt_age_sec'])
                for j,val in enumerate(vals):self.table.setItem(i,j,QTableWidgetItem(str(val)))
