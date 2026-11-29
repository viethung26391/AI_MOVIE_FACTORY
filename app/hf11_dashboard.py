"""Pro Cinema overview; read-only dashboard over existing state and tab controllers."""
from PySide6.QtCore import Qt,QTimer
from PySide6.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,QPushButton,QFrame,QProgressBar
from .progress import project_milestones

class Dashboard(QDialog):
    def __init__(self,st):
        super().__init__(st);self.st=st;self.setWindowTitle('AI MOVIE FACTORY — PRO CINEMA');self.resize(950,600)
        self.setObjectName('proCinemaDashboard');dark=st.property('studioTheme')!='light'
        bg,card,ink,sub,accent,border=('#10141e','#1c2533','#f1f5f9','#a8b3c8','#a78bfa','#344156') if dark else ('#eff3fa','#ffffff','#1e293b','#52627a','#6243c3','#cbd5e1')
        self.setStyleSheet(f'''QDialog#proCinemaDashboard {{background:{bg};color:{ink};}} QFrame[proCard="true"] {{background:{card};border:1px solid {border};border-radius:12px;}} QLabel[proValue="true"] {{font-size:29px;font-weight:700;color:{ink};}} QLabel[proMuted="true"] {{color:{sub};font-size:13px;}} QLabel[proHead="true"] {{font-size:22px;font-weight:700;color:{ink};}} QPushButton[primary="true"] {{background:#7654cc;color:white;padding:12px;border-radius:8px;}}''')
        v=QVBoxLayout(self);v.setContentsMargins(24,22,24,22);v.setSpacing(14)
        h=QHBoxLayout();v.addLayout(h);head=QLabel('AI MOVIE FACTORY');head.setProperty('proHead',True);h.addWidget(head);h.addStretch();tag=QLabel('PRO CINEMA  •  HF11');tag.setStyleSheet(f'color:{accent};font-weight:600;');h.addWidget(tag)
        desc=QLabel('Trung tâm điều hành — dữ liệu thực tế trong Studio');desc.setProperty('proMuted',True);v.addWidget(desc)
        g=QGridLayout();v.addLayout(g);self.values=[]
        for i,name in enumerate(('Dự án phim','Scene hiện tại','Shot đủ điều kiện','Job Muse đang xử lý')):
            f=QFrame();f.setProperty('proCard',True);l=QVBoxLayout(f);l.setContentsMargins(16,12,16,12);a=QLabel('—');a.setProperty('proValue',True);l.addWidget(a);b=QLabel(name);b.setProperty('proMuted',True);l.addWidget(b);g.addWidget(f,i//2,i%2);self.values.append(a)
        f=QFrame();f.setProperty('proCard',True);l=QVBoxLayout(f);l.setContentsMargins(16,16,16,16);self.project=QLabel('Chưa chọn dự án');self.project.setProperty('proHead',True);l.addWidget(self.project);self.detail=QLabel('');self.detail.setWordWrap(True);l.addWidget(self.detail);self.bar=QProgressBar();self.bar.setRange(0,100);l.addWidget(self.bar);v.addWidget(f)
        grid=QGridLayout();v.addLayout(grid)
        for i,(name,tab) in enumerate((('Dự án / Ý tưởng',0),('Master',1),('Sản xuất / QC',2),('Phim hoàn chỉnh',3),('Cài đặt',4),('GPT LIVE / Gateway',5))):
            b=QPushButton(name);b.setMinimumHeight(42);b.clicked.connect(lambda checked=False,t=tab:self.go(t));grid.addWidget(b,i//3,i%3)
        h=QHBoxLayout();v.addLayout(h);m=QPushButton('MUSE LIVE MONITOR');m.setProperty('primary',True);m.clicked.connect(self.muse);h.addWidget(m);c=QPushButton('Về giao diện Classic');c.clicked.connect(self.accept);h.addWidget(c)
        self.timer=QTimer(self);self.timer.setInterval(2200);self.timer.timeout.connect(self.refresh);self.timer.start();self.finished.connect(lambda _:self.timer.stop());self.refresh()
    def go(self,index):
        if self.st.tabs.isTabEnabled(index):self.st.tabs.setCurrentIndex(index);self.accept()
    def muse(self):
        if self.st.pid:self.accept();self.st.r8.muse_live()
    def refresh(self):
        st=self.st;pid=st.pid;store=st.store;pr=store.project(pid) if pid else None
        sc=store.scenes(pid) if pr else [];shots=store.shots(pid) if pr else [];active=store.one("SELECT COUNT(*) n FROM muse_jobs WHERE LOWER(status) IN ('submitting','started','queued','pending','running','processing','in_progress','completed')")['n']
        vals=[len(store.projects()),len(sc),f'{sum(x["status"]=="QC_PASS" for x in shots)}/{len(shots)}',active]
        for w,value in zip(self.values,vals):w.setText(str(value))
        if not pr:self.project.setText('Chưa chọn dự án');self.detail.setText('Mở Dự án để nhập ý tưởng phim.');self.bar.setValue(0);return
        self.project.setText(pr['title']);p=project_milestones(store,pid)
        self.detail.setText(f'{pr["style"]}  ·  {pr["aspect"]}  ·  {pr["target_sec"]} giây/tập\n'+p['detail']);self.bar.setValue(p['percent'] or 0);self.bar.setFormat(p['detail'])
