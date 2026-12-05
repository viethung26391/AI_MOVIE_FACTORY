"""Small connection-check panel inside existing System Center, not a dashboard."""
import os
from datetime import datetime
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget,QVBoxLayout,QLabel,QPushButton,QFileDialog
from .cp07_center_probe import run_probe

class CenterPreflightPane(QWidget):
    def __init__(self,st):
        super().__init__();self.st=st;self.pending=False
        self.sdk_root=os.environ.get('HUNGPV_CENTER_SDK_ROOT','')
        self.credential=os.environ.get('HUNGPV_MOVIE_CENTER_CREDENTIAL','')
        v=QVBoxLayout(self);self.status=QLabel('Gateway Center · chưa kiểm tra · production khóa')
        self.status.setTextFormat(Qt.PlainText);self.status.setWordWrap(True);v.addWidget(self.status)
        self.check=QPushButton('Kiểm tra kết nối Center (chỉ đọc)')
        self.check.clicked.connect(lambda:st.safe(self.start));v.addWidget(self.check)
        self.choose=QPushButton('Chọn nguồn SDK và tệp kết nối riêng của Tool')
        self.choose.clicked.connect(lambda:st.safe(self.configure));v.addWidget(self.choose)

    def configure(self):
        if self.pending:return False
        sdk=QFileDialog.getExistingDirectory(self,'Chọn bản Center đã kiểm toán chứa thư mục hub',self.sdk_root)
        if not sdk:return False
        cred,_=QFileDialog.getOpenFileName(self,'Chọn tệp DPAPI riêng AI MOVIE FACTORY',
            self.credential,'Tệp kết nối DPAPI (*.dpapi)')
        if not cred:return False
        self.sdk_root,self.credential=sdk,cred
        self.status.setText('Đã chọn nguồn kiểm tra; chưa xác minh kết nối · production khóa')
        return True

    def start(self):
        if self.pending:return
        if self.st.workers or self.st.r8_busy():
            self.status.setText('Đang sản xuất hoặc xử lý tác vụ; không mở kiểm tra mới.')
            return
        if not self.sdk_root or not self.credential:
            if not self.configure():return
        sdk,cred=self.sdk_root,self.credential
        self.pending=True;self.check.setEnabled(False);self.choose.setEnabled(False)
        self.status.setText('Đang kiểm tra quyền và SDK của Center · không gửi AI')
        def reset():
            self.pending=False;self.check.setEnabled(True);self.choose.setEnabled(True)
        def done(d):
            reset()
            state='trực tuyến' if d['hub_status']=='ONLINE' else 'suy giảm'
            self.status.setText('Lần kiểm tra '+datetime.now().strftime('%d/%m %H:%M:%S')+
                ' · xác thực Tool thành công · Center '+state+
                '\nPhạm vi: '+', '.join(d['provider_scopes']).upper()+
                ' · năng lực thực thi chưa nghiệm thu · production khóa')
        def failed(_):
            reset()
            self.status.setText('Không xác minh được Center hoặc tệp kết nối riêng. '
                'Không đổi Gateway, không gửi AI · production khóa')
        try:self.st.run_worker_custom(lambda:run_probe(sdk,cred),done,failed)
        except Exception:failed(None)
