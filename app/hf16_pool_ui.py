"""Read-only account health view for FIX01E. No secrets, no automatic live probe."""
from PySide6.QtWidgets import QWidget,QVBoxLayout,QLabel,QPushButton,QTableWidget,QTableWidgetItem,QHeaderView
from .hf16_pool_view import pool_snapshot
class PoolPane(QWidget):
    def __init__(self,st):
        super().__init__();self.st=st;v=QVBoxLayout(self);self.label=QLabel('Account Pool · chưa đọc trạng thái Gateway');self.label.setWordWrap(True);v.addWidget(self.label)
        self.button=QPushButton('Làm mới Account Pool (chỉ đọc)');self.button.clicked.connect(lambda:st.safe(self.refresh));v.addWidget(self.button)
        self.table=QTableWidget(0,7);self.table.setHorizontalHeaderLabels(['Account ID','Trạng thái','Chờ (s)','Lỗi Proxy','Đang dùng','Image','Video']);self.table.setEditTriggers(QTableWidget.NoEditTriggers);self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents);self.table.horizontalHeader().setStretchLastSection(True);v.addWidget(self.table,1)
    def refresh(self):
        if not self.button.isEnabled():return
        client=self.st.muse_client()
        self.button.setEnabled(False);self.label.setText('Đang đọc trạng thái…')
        def done(data):
            self.button.setEnabled(True);self.table.setRowCount(len(data['accounts']))
            for i,r in enumerate(data['accounts']):
                for j,k in enumerate(('account_id','state','cooldown_remaining_sec','proxy_error_count','busy','image','video')):self.table.setItem(i,j,QTableWidgetItem(str(r[k])))
            self.label.setText('Snapshot cục bộ · '+str(len(data['accounts']))+' tài khoản · không xác nhận năng lực tạo media'+(' · FIX01G media receipt' if data.get('media_protocol') else ' · Gateway cũ, chưa xác minh FIX01G')+(' · lỗi lưu cooldown' if data['persistence_error'] else ''))
        def error(e):
            self.button.setEnabled(True);self.table.setRowCount(0);self.label.setText('Chưa đọc được Pool FIX01G. Kiểm tra Gateway và API Key trong Cài đặt.')
        self.st.run_worker_custom(lambda:pool_snapshot(client),done,error)
