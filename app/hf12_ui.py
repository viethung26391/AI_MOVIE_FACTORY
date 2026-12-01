"""HF12 permanent sidebar and functional local post-production workspace."""
import json,uuid
from pathlib import Path
from PySide6.QtCore import Qt,QTimer,QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,QPushButton,QFrame,QStackedWidget,QComboBox,QPlainTextEdit,QTableWidget,QTableWidgetItem,QFileDialog,QInputDialog,QProgressBar,QHeaderView,QSplitter)
from . import hf12_director as d,r8_engine as eng
from .storage import Store
from .workspace_paths import pick_export_file,pick_export_directory

def label(s,style=''):
    w=QLabel(s);w.setWordWrap(True);w.setObjectName(style);return w

def button(l,s,f,primary=False):
    b=QPushButton(s);b.setMinimumHeight(36);b.setProperty('primary',primary);b.clicked.connect(f);l.addWidget(b);return b

def card(l,s):
    w=QFrame();w.setObjectName('hf12Card');v=QVBoxLayout(w);v.setContentsMargins(15,12,15,12);v.addWidget(label(s,'hf12Muted'));l.addWidget(w);return v

class Editor(QWidget):
    def __init__(self,st):
        super().__init__(st);self.st=st;self.inv=None;self.draft=None;self.key=None
        v=QVBoxLayout(self);v.setContentsMargins(18,14,18,14);v.addWidget(label('CINEMA EDITOR / AI DIRECTOR','hf12Heading'));v.addWidget(label('Dựng cục bộ · GPT nhận văn bản · Muse phân tích qua trao đổi thủ công, chưa nghiệm thu tự động','hf12Muted'))
        h=QHBoxLayout();v.addLayout(h);self.ep=QComboBox();h.addWidget(self.ep,1);button(h,'Nạp Shot đã QC',self.load,True);button(h,'Proxy Muse',self.proxy);button(h,'Mở thư mục bản dựng',self.folder)
        sp=QSplitter(Qt.Horizontal);v.addWidget(sp,1)
        w=QWidget();l=QVBoxLayout(w);l.addWidget(label('MEDIA BIN','hf12Heading'));self.table=QTableWidget(0,4);self.table.setHorizontalHeaderLabels(['Shot','Nguồn (s)','Thoại','Audio']);self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch);self.table.setEditTriggers(QTableWidget.NoEditTriggers);l.addWidget(self.table);button(l,'Xem Shot',self.play_shot);sp.addWidget(w)
        w=QWidget();l=QVBoxLayout(w);l.addWidget(label('EDIT DECISION / TIMELINE JSON','hf12Heading'));self.plan=QPlainTextEdit();self.plan.setPlaceholderText('Nhập JSON từ GPT hoặc sửa điểm cắt');l.addWidget(self.plan,1);h=QHBoxLayout();l.addLayout(h);button(h,'Xuất yêu cầu GPT (EN)',self.export);button(h,'Nhập JSON',self.import_plan);button(h,'Dựng nháp',self.render,True);sp.addWidget(w)
        w=QWidget();l=QVBoxLayout(w);l.addWidget(label('DIRECTOR INSPECTOR','hf12Heading'));self.inspector=label('Nạp Shot để bắt đầu.');l.addWidget(self.inspector);l.addStretch();button(l,'Xem bản dựng',self.play);button(l,'Yêu cầu nhạc Muse (EN)',self.music);button(l,'Phối nhạc theo đoạn',self.mix);sp.addWidget(w);sp.setSizes([300,640,280]);self.status=label('Chưa có phiên dựng.','hf12Muted');v.addWidget(self.status);self.ep.currentIndexChanged.connect(self.reset)
    def reset(self,*_):
        self.inv=None;self.draft=None;self.plan.clear();self.table.setRowCount(0);self.inspector.setText('Nạp Shot để bắt đầu.')
    def refresh(self):
        p=self.st.pid;eps=tuple(dict.fromkeys(s['episode_id'] for s in self.st.store.scenes(p))) if p else ();key=(p,eps)
        if key!=self.key:
            self.key=key;self.ep.blockSignals(True);self.ep.clear();self.ep.addItems(eps);self.ep.blockSignals(False);self.reset()
    def run(self,fn,done):
        st=self.st
        if st.r8.busy() or st.workers or st.login_workers or st.muse_polling or st.muse_downloading:raise ValueError('Đang có tác vụ khác')
        pid=st.require_pid();ep=self.ep.currentText();db=st.store.path
        if not ep:raise ValueError('Chưa có tập')
        def work(report):
            from filelock import FileLock
            with FileLock(str(db.parent/'r8_production.lock'),timeout=0):
                local=Store(db,recover_progress=False)
                try:return fn(local,pid,ep)
                finally:local.close()
        def received(x):
            if st.pid==pid and self.ep.currentText()==ep:done(x)
        st.tracked_worker('HF12_EDITOR','Cinema Editor',ep,work,received)
    def load(self):
        def done(inv):
            self.inv=inv;self.draft=None;self.table.setRowCount(len(inv['shots']))
            for i,s in enumerate(inv['shots']):
                for j,val in enumerate((s['shot_id'],f'{s["duration_ms"]/1000:.3f}',len(s['locked_dialogue']),'Giữ nguyên' if s['uncertain_audio'] else 'Có dữ liệu')):self.table.setItem(i,j,QTableWidgetItem(str(val)))
            self.plan.setPlainText(json.dumps(d.director_request(inv)['example'],ensure_ascii=False,indent=2));total=sum(s['duration_ms'] for s in inv['shots']);self.inspector.setText(f'Nguồn {total/1000:.3f}s\nMục tiêu {inv["target_ms"]/1000:.3f}s\nDư {(total-inv["target_ms"])/1000:.3f}s\n\nJSON mẫu giữ nguyên nguồn. Chọn điểm cắt trước khi dựng.');self.status.setText('Đã nạp nguồn')
        self.st.safe(lambda:self.run(d.inventory,done))
    def require(self):
        if not self.inv or self.inv['project_id']!=self.st.pid or self.inv['episode']!=self.ep.currentText():raise ValueError('Nạp nguồn trước')
        return self.inv
    def export(self):
        def act():
            inv=self.require();p=pick_export_file(self,self.st.store.path.parent,'Yêu cầu GPT','EDIT_REQUEST_EN.json','JSON (*.json)')
            if p:eng.atomic_json(p,d.director_request(inv));self.status.setText('Đã xuất yêu cầu text-only; gửi cùng báo cáo Muse nếu có.')
        self.st.safe(act)
    def import_plan(self):
        def act():
            p,_=QFileDialog.getOpenFileName(self,'Nhập điểm cắt','','JSON (*.json)')
            if p:
                if Path(p).stat().st_size>2_000_000:raise ValueError('JSON quá lớn')
                self.plan.setPlainText(Path(p).read_text(encoding='utf-8-sig'))
        self.st.safe(act)
    def render(self):
        def act():
            inv=self.require();plan=json.loads(self.plan.toPlainText());d.validate_edit(inv,plan)
            def done(r):
                self.draft=r;self.status.setText('Bản nháp '+str(r['duration_ms']/1000)+'s · '+r['picture']);self.inspector.setText('CHƯA DUYỆT NGHỆ THU\n'+ '\n'.join(r['warnings']))
            self.run(lambda s,p,e:d.render_draft(s,p,e,plan),done)
        self.st.safe(act)
    def proxy(self):
        def act():
            inv=self.require();folder=pick_export_directory(self,self.st.store.path.parent,'Nơi xuất proxy Muse')
            if not folder:return
            root=Path(folder)/('MUSE_ANALYSIS_'+uuid.uuid4().hex[:8]);root.mkdir()
            def work(s,p,e):
                cur=d.inventory(s,p,e)
                if cur['revision']!=inv['revision']:raise ValueError('Nguồn đổi, nạp lại')
                for sh in cur['shots']:d.proxy(sh['path'],root/sh['shot_id'])
                eng.atomic_json(root/'EDIT_REQUEST_EN.json',d.director_request(cur));return str(root)
            self.run(work,lambda p:self.status.setText('Proxy theo Shot + timecode: '+p))
        self.st.safe(act)
    def play_shot(self):
        def act():
            inv=self.require();i=self.table.currentRow()
            if i>=0:QDesktopServices.openUrl(QUrl.fromLocalFile(inv['shots'][i]['path']))
        self.st.safe(act)
    def play(self):
        if self.draft:QDesktopServices.openUrl(QUrl.fromLocalFile(self.draft['picture']))
    def folder(self):
        if self.draft:QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self.draft['picture']).parent)))
    def music(self):
        def act():
            if not self.draft:raise ValueError('Cần bản dựng trước')
            if not self.st.confirm('Đã xem và chọn bản dựng này làm Picture Lock cho nhạc?'):return
            p=pick_export_file(self,self.st.store.path.parent,'Yêu cầu nhạc Muse','MUSIC_REQUEST_EN.json','JSON (*.json)')
            if p:eng.atomic_json(p,d.music_request(self.draft));self.status.setText('Gửi JSON và picture.mp4 cho Muse nếu có hỗ trợ')
        self.st.safe(act)
    def mix(self):
        def act():
            if not self.draft:raise ValueError('Cần bản dựng trước')
            p,_=QFileDialog.getOpenFileName(self,'File nhạc có quyền sử dụng','','Audio (*.wav *.mp3 *.m4a *.flac *.ogg)')
            if not p:return
            endmax=self.draft['duration_ms']/1000;a,ok=QInputDialog.getDouble(self,'Music cue','Bắt đầu (s)',0,0,endmax,3)
            if not ok:return
            b,ok=QInputDialog.getDouble(self,'Music cue','Kết thúc (s)',endmax,a,endmax,3)
            if not ok:return
            vol,ok=QInputDialog.getDouble(self,'Music cue','Âm lượng 0–1',.18,0,1,2)
            if not ok or not self.st.confirm('Xác nhận quyền sử dụng nhạc? Audio nguồn có thể đã có nhạc.'):return
            rec=dict(self.draft);out=Path(rec['picture']).parent/('music_'+uuid.uuid4().hex[:8]+'.mp4');cue=dict(path=p,start_ms=round(a*1000),end_ms=round(b*1000),volume=vol,rights_confirmed=True)
            def work(s,p,e):
                if s.project(p)['revision']!=rec['revision']:raise ValueError('Dự án đổi sau dựng')
                r=d.mix_cues(rec,[cue],out);eng.atomic_json(out.with_suffix('.json'),r|{'cues':[cue]});return r
            self.run(work,lambda r:self.status.setText('Bản nháp phối âm: '+r['path']))
        self.st.safe(act)

class Shell(QWidget):
    def __init__(self,st,tabs):
        super().__init__(st);self.st=st;self.tabs=tabs;h=QHBoxLayout(self);h.setContentsMargins(0,0,0,0);h.setSpacing(12)
        nav=QFrame();nav.setObjectName('hf12Nav');nav.setFixedWidth(190);n=QVBoxLayout(nav);n.setContentsMargins(12,16,12,14);n.addWidget(label('MOVIE FACTORY','hf12Heading'));n.addWidget(label('V1 / PRO CINEMA HF12','hf12Muted'));n.addSpacing(12);h.addWidget(nav)
        self.stack=QStackedWidget();h.addWidget(self.stack,1);dash=QWidget();v=QVBoxLayout(dash);v.setContentsMargins(22,18,22,18);v.addWidget(label('PRODUCTION COMMAND CENTER','hf12Heading'));v.addWidget(label('Dữ liệu thực tế · Không mô phỏng trạng thái Online','hf12Muted'));r=QHBoxLayout();v.addLayout(r);self.metrics=[]
        for s in ('DỰ ÁN','SCENE','SHOT QC','VIDEO ĐÃ TẢI'):
            x=card(r,s);w=label('—','hf12Metric');x.addWidget(w);self.metrics.append(w)
        x=card(v,'DỰ ÁN HIỆN TẠI');self.project=label('Chưa chọn dự án','hf12Heading');x.addWidget(self.project);self.detail=label('');x.addWidget(self.detail);self.progress=QProgressBar();x.addWidget(self.progress)
        x=card(v,'DÂY CHUYỀN SẢN XUẤT');g=QGridLayout();x.addLayout(g)
        for i,(s,t) in enumerate((('01 Ý tưởng / GPT',0),('02 Master',1),('03 Scene / Shot',2),('04 Dựng cục bộ',3),('05 Cinema Editor',7),('06 Cài đặt',4))):
            b=QPushButton(s);b.setMinimumHeight(52);b.clicked.connect(lambda _,t=t:self.go(t));g.addWidget(b,i//3,i%3)
        x=card(v,'CAPABILITY / GIỚI HẠN');x.addWidget(label('GPT text, Muse tạo ảnh/video: giữ luồng HF11.\nGPT Vision, Muse phân tích MP4 và trả WAV: chưa nghiệm thu.\nCinema Editor trao đổi JSON và media thủ công; không tự gọi GPT Vision.'));button(v,'TẠO PHIM MỚI / FORM Ý TƯỞNG',lambda:self.go(0),True);v.addStretch()
        self.stack.addWidget(dash);self.stack.addWidget(tabs);self.editor=Editor(st);self.stack.addWidget(self.editor);self.buttons=[]
        for s,t in (('Tổng quan',-1),('Ý tưởng & GPT',0),('Master Studio',1),('Sản xuất / QC',2),('Phim hoàn chỉnh',3),('Cinema Editor / Audio',7),('Cài đặt',4),('GPT Live / Gateway',5)):
            b=button(n,s,lambda _,t=t:self.go(t));b.setCheckable(True);self.buttons.append((b,t))
        n.addStretch();button(n,'Muse Live',lambda:st.safe(st.r8.muse_live));n.addWidget(label('Gateway: xem trạng thái thật tại Cài đặt','hf12Muted'));self.timer=QTimer(self);self.timer.timeout.connect(self.refresh);self.timer.start(2500);tabs.currentChanged.connect(self.tab_changed);self.go(-1)
    def tab_changed(self,i):
        if i>=0:self.stack.setCurrentIndex(1);self.highlight(i)
    def highlight(self,t):
        for b,x in self.buttons:b.setChecked(x==t)
    def go(self,t):
        if t==-1:self.stack.setCurrentIndex(0);self.refresh()
        elif t==7:self.editor.refresh();self.stack.setCurrentIndex(2)
        elif self.tabs.isTabEnabled(t):self.tabs.setCurrentIndex(t);self.stack.setCurrentIndex(1)
        else:return
        self.highlight(t)
    def refresh(self):
        st=self.st;self.editor.refresh();pid=st.pid;p=st.store.project(pid) if pid else None;sc=st.store.scenes(pid) if p else [];sh=st.store.shots(pid) if p else [];jobs=st.store.jobs(pid) if p else []
        for w,val in zip(self.metrics,(len(st.store.projects()),len(sc),f'{sum(s["status"]=="QC_PASS" for s in sh)}/{len(sh)}',sum(j['kind']=='video' and j['status'].lower()=='downloaded' for j in jobs))):w.setText(str(val))
        self.project.setText(p['title'] if p else 'Chưa chọn dự án')
        if p:
            from .progress import project_milestones
            m=project_milestones(st.store,pid);self.detail.setText(f'{p["style"]} · {p["aspect"]} · {p["target_sec"]}s/tập\n'+m['detail']);self.progress.setValue(m['percent'] or 0);self.progress.setFormat(m['detail'])
        else:self.detail.setText('Tạo phim mới để bắt đầu');self.progress.setValue(0)
        for b,t in self.buttons:
            if 0<=t<6:b.setEnabled(self.tabs.isTabEnabled(t))
