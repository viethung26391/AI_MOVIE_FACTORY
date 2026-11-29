from pathlib import Path
import json
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QSplitter,QComboBox,QPushButton,QPlainTextEdit,QLabel
from . import dialogue_r7
from .storage import Store

class CinemaQC(QWidget):
    def __init__(self,st,player_class):
        super().__init__();self.st=st;self.pid=None;v=QVBoxLayout(self);v.addWidget(QLabel('CINEMA QC · bằng chứng video thực tế / không tự duyệt'))
        bar=QHBoxLayout();v.addLayout(bar);self.shots=QComboBox();bar.addWidget(self.shots,1)
        for label,fn in [('Nạp Shot',self.refresh),('Phân tích media / ASR',self.run)]:
            b=QPushButton(label);b.clicked.connect(lambda _,f=fn:st.safe(f));bar.addWidget(b)
        split=QSplitter(Qt.Horizontal);v.addWidget(split,1);self.player=player_class();split.addWidget(self.player);self.detail=QPlainTextEdit();self.detail.setReadOnly(True);split.addWidget(self.detail);split.setSizes([600,650]);self.shots.currentIndexChanged.connect(self.select)
        self.detail.setPlainText('Chọn Nạp Shot. Kiểm tra video và báo cáo. Duyệt/sửa Shot tại QC hiện có; không tự gọi Muse.')
    def refresh(self):
        pid=self.st.require_pid();old=self.shots.currentData();self.pid=pid;self.shots.blockSignals(True);self.shots.clear()
        for sh in self.st.store.shots(pid):
            if sh.get('media_path'):self.shots.addItem(sh['id']+' · '+sh.get('status',''),sh['id'])
        i=self.shots.findData(old);self.shots.setCurrentIndex(i if i>=0 else 0);self.shots.blockSignals(False);self.select()
    def select(self,*_):
        sh=self.st.store.shot(self.pid,self.shots.currentData()) if self.pid and self.shots.currentData() else None
        self.player.load(sh['media_path'] if sh else '');self.detail.setPlainText('Bấm Phân tích media / ASR để lấy bằng chứng cho phiên bản hiện tại.' if sh else 'Chưa có video.')
    def run(self):
        pid=self.st.require_pid();sid=self.shots.currentData()
        if pid!=self.pid or not sid:raise ValueError('Nạp Shot của dự án hiện tại trước')
        if self.st.workers or self.st.r8_busy():raise ValueError('Studio đang bận')
        sh=self.st.store.shot(pid,sid)
        # The Store database lives under the project data root, not the source tree.
        from .ui import APP_HOME
        root=Path(APP_HOME)/'hf16'/pid/'cinema_qc';db=self.st.store.path;model=self.st.r7_model.text().strip()
        def work(report):
            from .hf16_cinema_qc import inspect
            report('FFmpeg kiểm tra giải mã, frame và lời thoại local');local=Store(db,recover_progress=False)
            try:return inspect(sh,root,dialogue_r7.report_for(local,pid,sh),model)
            finally:local.close()
        def done(result):
            r,out=result
            if self.pid==pid and self.shots.currentData()==sid:self.detail.setPlainText(json.dumps(r,ensure_ascii=False,indent=2)+'\n\n'+str(out))
        self.st.tracked_worker('CINEMA_QC','Kiểm định media '+sid,sid,work,done)
