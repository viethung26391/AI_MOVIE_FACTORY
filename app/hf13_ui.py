"""HF13 desktop workspaces. Existing R8 production actions remain the source of truth."""
import json,uuid
from pathlib import Path
from PySide6.QtCore import Qt,QTimer,QUrl,QSize,QRectF
from PySide6.QtGui import QPainter,QColor,QFont,QPixmap,QIcon,QImageReader,QDesktopServices
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,QPushButton,QFrame,QStackedWidget,QComboBox,QPlainTextEdit,QLineEdit,QSpinBox,QTableWidget,QTableWidgetItem,QFileDialog,QInputDialog,QProgressBar,QHeaderView,QSplitter,QScrollArea,QListWidget,QListWidgetItem,QSlider,QTabWidget,QCheckBox,QAbstractItemView,QStyle)
from .hf12_ui import Editor as OldEditor,label,button,card
from . import hf12_director as d,hf13_contract as c,r8_engine as eng
from .media import file_sha256
from .hf16_live import Poller
from .release_identity import release_label
from .workspace_paths import pick_export_file,pick_export_directory


def heading(layout,title,sub):
    layout.addWidget(label(title,'hf13Title'));layout.addWidget(label(sub,'hf13Muted'))

def scroll_page():
    scroll=QScrollArea();scroll.setWidgetResizable(True);w=QWidget();v=QVBoxLayout(w);v.setContentsMargins(22,18,22,18);v.setSpacing(12);scroll.setWidget(w);return scroll,v

def panel(layout,title=None):
    f=QFrame();f.setObjectName('hf13Panel');v=QVBoxLayout(f);v.setContentsMargins(16,14,16,14);v.setSpacing(9);layout.addWidget(f)
    if title:v.addWidget(label(title,'hf13Section'))
    return v

def thumb(path,size=QSize(160,100)):
    if path and Path(path).is_file():
        rd=QImageReader(str(path));s=rd.size()
        if s.isValid():s.scale(size,Qt.KeepAspectRatio);rd.setScaledSize(s)
        im=rd.read()
        if not im.isNull():return QIcon(QPixmap.fromImage(im))
    return QIcon()

class Player(QWidget):
    """Local playback only. Multimedia missing/codec failure is visible, not fake preview."""
    def __init__(self):
        super().__init__();self.path='';self.player=None;v=QVBoxLayout(self);v.setContentsMargins(4,4,4,4)
        self.status=label('Chọn một video để xem');self.status.setAlignment(Qt.AlignCenter)
        try:
            from PySide6.QtMultimedia import QMediaPlayer,QAudioOutput
            from PySide6.QtMultimediaWidgets import QVideoWidget
            video=QVideoWidget();video.setMinimumHeight(230);v.addWidget(video,1);self.player=QMediaPlayer(self);self.audio=QAudioOutput(self);self.audio.setVolume(.7);self.player.setAudioOutput(self.audio);self.player.setVideoOutput(video)
        except (ImportError,RuntimeError,OSError):
            fallback=label('Qt Multimedia chưa khả dụng. Có thể mở video bằng trình phát Windows.');fallback.setAlignment(Qt.AlignCenter);v.addWidget(fallback,1)
        v.addWidget(self.status);self.seek=QSlider(Qt.Horizontal);self.seek.setRange(0,0);v.addWidget(self.seek);h=QHBoxLayout();v.addLayout(h)
        self.play_btn=button(h,'▶ Phát',self.play);button(h,'Tạm dừng',self.pause);button(h,'Mở ngoài',self.external);self.play_btn.setEnabled(False)
        if self.player:
            self.player.durationChanged.connect(lambda n:self.seek.setRange(0,max(0,int(n))))
            self.player.positionChanged.connect(self.position);self.seek.sliderMoved.connect(self.player.setPosition);self.player.errorOccurred.connect(lambda *_:self.status.setText('Không phát được bằng Qt: '+self.player.errorString()))
    def position(self,n):
        if not self.seek.isSliderDown():self.seek.setValue(int(n))
        self.status.setText(f'{n/1000:.2f}s / {self.player.duration()/1000:.2f}s')
    def load(self,path):
        path=str(path or '')
        if path==self.path:return
        self.pause();self.path=path;ok=bool(path and Path(path).is_file());self.play_btn.setEnabled(ok)
        if self.player:self.player.setSource(QUrl.fromLocalFile(path) if ok else QUrl())
        self.status.setText(Path(path).name if ok else 'Chưa có video trong phạm vi này')
    def pause(self):
        if self.player:self.player.pause()
    def play(self):
        if self.player:self.player.play()
        else:self.external()
    def external(self):
        if self.path and Path(self.path).is_file():QDesktopServices.openUrl(QUrl.fromLocalFile(self.path))

class Timeline(QWidget):
    def __init__(self):super().__init__();self.rows=[];self.cues=[];self.target=0;self.setMinimumHeight(175)
    def set_data(self,rows,target,cues=()):self.rows=rows;self.target=target;self.cues=list(cues);self.update()
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.Antialiasing);p.fillRect(self.rect(),QColor('#101722'));left=92;w=max(1,self.width()-left-18);total=max([self.target,1000]+[x['end_ms'] for x in self.rows]);scale=w/total
        p.setFont(QFont('Segoe UI',9));p.setPen(QColor('#9eacc2'))
        for i in range(7):
            x=left+w*i/6;p.drawText(int(x),16,f'{total*i/6000:.1f}s');p.setPen(QColor('#314055'));p.drawLine(int(x),22,int(x),self.height()-6);p.setPen(QColor('#9eacc2'))
        for name,y in [('VIDEO',30),('THOẠI ASR',75),('NHẠC',120)]:p.setPen(QColor('#b9c7d9'));p.drawText(8,y+22,name);p.fillRect(QRectF(left,y,w,35),QColor('#1d2838'))
        for i,r in enumerate(self.rows):
            x=left+r['start_ms']*scale;wid=max(1,(r['end_ms']-r['start_ms'])*scale-1);rect=QRectF(x,30,wid,35);p.setBrush(QColor(['#6650ac','#316d99','#327a71','#986044'][i%4]));p.setPen(Qt.NoPen);p.drawRoundedRect(rect,4,4);p.setPen(QColor('white'));p.save();p.setClipRect(rect);p.drawText(rect,Qt.AlignCenter,r['shot_id'][-12:]);p.restore()
            if r['uncertain_audio']:p.fillRect(QRectF(x,75,wid,35),QColor('#765733'));p.drawText(QRectF(x,75,wid,35),Qt.AlignCenter,'?')
            else:
                for a,b in r['dialogues']:p.fillRect(QRectF(left+a*scale,75,max(1,(b-a)*scale),35),QColor('#266b91'))
        for a in self.cues:p.fillRect(QRectF(left+a['start_ms']*scale,120,max(1,(a['end_ms']-a['start_ms'])*scale),35),QColor('#805cc2'))
        if self.target:p.setPen(QColor('#f5bd67'));x=int(left+self.target*scale);p.drawLine(x,22,x,160)
        p.end()

class Editor(OldEditor):
    def __init__(self,st):
        QWidget.__init__(self,st);self.st=st;self.inv=None;self.draft=None;self.key=None;self.report=None;self.cues=[];self.syncing=False;self.last_auto_output=None
        v=QVBoxLayout(self);v.setContentsMargins(20,14,20,14);heading(v,'Cinema Editor','POST-PRODUCTION  /  Timeline nguồn thật · HF16 · HF15 Collector kế thừa · Chưa duyệt nghệ thuật')
        h=QHBoxLayout();v.addLayout(h);self.ep=QComboBox();h.addWidget(self.ep,1);button(h,'Nạp Shot QC',self.load,True);button(h,'Gói Muse phân tích',self.proxy);button(h,'Mở thư mục MP4',self.folder);button(h,'Sao chép đường dẫn',self.copy_picture)
        sp=QSplitter(Qt.Horizontal);v.addWidget(sp,3)
        w=QWidget();l=QVBoxLayout(w);l.addWidget(label('MEDIA BIN','hf13Section'));self.table=QTableWidget(0,4);self.table.setHorizontalHeaderLabels(['Shot','Nguồn (s)','Thoại','Audio']);self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch);self.table.setEditTriggers(QTableWidget.NoEditTriggers);self.table.setSelectionBehavior(QAbstractItemView.SelectRows);l.addWidget(self.table);button(l,'Xem Shot',self.play_shot);sp.addWidget(w)
        self.preview=Player();sp.addWidget(self.preview)
        w=QWidget();l=QVBoxLayout(w);l.addWidget(label('AI DIRECTOR','hf13Section'));self.inspector=label('Nạp Shot để bắt đầu.');l.addWidget(self.inspector);button(l,'AUTO HẬU KỲ · GPT + Muse',self.auto_edit,True);button(l,'Test Muse · 1 MP4',self.test_media);button(l,'FIX01J · MUSE CẮT NHIỀU ĐOẠN',self.fix01j_edit);button(l,'MỞ BẢN DỰNG FIX01J / P1',self.open_fix01j_draft);button(l,'MỞ BẢN DỰNG SHOT ĐÃ CHỌN',self.open_scoped_preview);button(l,'P1 · SHOT CÓ NOTE / ĐỒNG BỘ',self.p1_notes);button(l,'P1 · MỞ PHIM ĐÃ ĐỒNG BỘ',self.p1_open_sync);button(l,'FIX01J · CẤU HÌNH QC',lambda:self.st.safe(lambda:__import__('app.hf16_fix01j_ui',fromlist=['dialog']).dialog(self.st)));button(l,'Nhập báo cáo Muse',self.import_report);button(l,'Xuất yêu cầu GPT (EN)',self.export);button(l,'Nhập quyết định GPT',self.import_plan);button(l,'Lưu điểm cắt',self.save_plan);button(l,'Dựng nháp cục bộ',self.render,True);button(l,'Xem bản dựng',self.play);l.addStretch();sp.addWidget(w);sp.setSizes([320,720,300])
        bottom=QTabWidget();v.addWidget(bottom,2);w=QWidget();l=QVBoxLayout(w);self.timeline=Timeline();l.addWidget(self.timeline);self.edit=QTableWidget(0,4);self.edit.setHorizontalHeaderLabels(['Shot','In (giây)','Out (giây)','Lý do']);self.edit.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch);l.addWidget(self.edit,1);bottom.addTab(w,'Timeline / Điểm cắt')
        w=QWidget();l=QVBoxLayout(w);l.addWidget(label('Music cues theo bản dựng · Audio gốc trộn chung, không giả lập stem riêng'));self.cue_table=QTableWidget(0,4);self.cue_table.setHorizontalHeaderLabels(['File nhạc','Bắt đầu','Kết thúc','Gain']);self.cue_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch);self.cue_table.setEditTriggers(QTableWidget.NoEditTriggers);l.addWidget(self.cue_table);h=QHBoxLayout();l.addLayout(h);button(h,'AUTO: AI dự án → Muse → nhạc',self.auto_music,True);button(h,'CP07 · Mở phim đã phối / QC',self.open_cp07_final);button(h,'Yêu cầu nhạc Muse (EN)',self.music);button(h,'Thêm cue',self.add_cue);button(h,'Xóa cue',self.remove_cue);button(h,'Phối và xem nháp',self.mix,True);bottom.addTab(w,'Music & Audio')
        w=QWidget();l=QVBoxLayout(w);self.plan=QPlainTextEdit();self.plan.setPlaceholderText('JSON nội bộ');l.addWidget(self.plan);bottom.addTab(w,'Kỹ thuật / JSON');self.status=label('Chưa có phiên dựng.','hf13Muted');v.addWidget(self.status);self.ep.currentIndexChanged.connect(self.reset);self.plan.textChanged.connect(self.sync_plan);self.edit.itemChanged.connect(self.change_clip)
    def copy_picture(self):
        from PySide6.QtWidgets import QApplication
        p=self.last_auto_output or (self.draft or {}).get('picture')
        if p:QApplication.clipboard().setText(str(p));self.status.setText('Đã sao chép đường dẫn MP4')
    def folder(self):
        p=self.last_auto_output or (self.draft or {}).get('picture')
        if p:QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(p).parent)))
        else:super().folder()
    def auto_clients(self):
        from .hf15_auto import MuseTransport,GPTTransport
        from .providers import MuseClient
        st=self.st;pid=st.require_pid();ep=self.ep.currentText()
        if not ep:raise ValueError('Chọn tập phim')
        if not st.muse_browser_confirm.isChecked() or not st.muse_video_ref_experiment.isChecked():raise ValueError('Xác nhận phiên Muse và quyền gửi media trong Cài đặt trước')
        panel=st.gpt_panel;account=panel.account.currentData();model=panel.model.currentData();effort=panel.effort.currentText()
        client=MuseClient(st.muse_token.text().strip(),st.muse_url.text().strip(),admin_key=st.muse_admin_token.text().strip())
        root=st.store.path.parent/'hf15'/pid/ep
        from .hf16_ai_router import from_studio
        muse=MuseTransport(client,scope=pid+'/'+ep);gpt=from_studio(st,pid,root)
        return muse,gpt,root,min(10,st.gateway_concurrency.value())
    def run_auto(self,fn,done):
        st=self.st
        if st.r8.busy() or st.workers or st.login_workers or st.muse_polling or st.muse_downloading or getattr(st,'audio_qc_busy',False):raise ValueError('Đang có tác vụ khác')
        pid=st.require_pid();ep=self.ep.currentText();db=st.store.path
        from .storage import Store
        def work(report):
            from filelock import FileLock
            with FileLock(str(db.parent/'r8_production.lock'),timeout=0):
                local=Store(db,recover_progress=False)
                try:return fn(local,pid,ep,report)
                finally:local.close()
        def received(x):
            if st.pid==pid and self.ep.currentText()==ep:done(x)
        def failed(err):self.status.setText('HF15 dừng an toàn: '+str(err)[:350]);st.error(err)
        self.status.setText('HF15 FIX02: Đang khởi tạo nhiệm vụ AI…')
        st.tracked_worker('HF15_AUTO','AI Communication / Cinema',ep,work,received,fail=failed)
    def test_media(self):
        def act():
            from . import hf15_auto as a,hf16_fix01j as j
            from .providers import MuseClient
            st=self.st
            if not st.muse_browser_confirm.isChecked() or not st.muse_video_ref_experiment.isChecked():raise ValueError('Xác nhận quyền gửi media Muse trong Cài đặt')
            pid=st.require_pid();ep=self.ep.currentText()
            path,_=QFileDialog.getOpenFileName(self,'Chọn MP4 bất kỳ — không yêu cầu QC_PASS','','Video MP4 (*.mp4)')
            if not path:return
            if not st.confirm('Gửi đúng MP4 bạn chọn cho Muse phân tích? Không gọi GPT, không sửa trạng thái QC, không tạo lại Shot.'):return
            muse=a.MuseTransport(MuseClient(st.muse_token.text().strip(),st.muse_url.text().strip(),admin_key=st.muse_admin_token.text().strip()),scope=pid+'/FIX01J_LAB')
            def work(s,p,e,notify):
                sha=file_sha256(path);folder=j.root(s.path.parent,p)/'lab'/sha
                obj=j.analyze_attachment(muse,path,folder,notify=notify)
                return {'path':str(folder/'independent.json'),'speech':obj['speech_status'],'visual':obj['visual_status'],'report':obj}
            def completed(r):
                self.status.setText('Đã nhận báo cáo · '+r['path']);self.inspector.setText('Hình: '+r['visual']+' · Thoại: '+r['speech']+' · Chưa thay đổi QC');self.preview.load(path);st.info(json.dumps(r['report'],ensure_ascii=False,indent=2)[:12000])
            self.run_auto(work,completed)
        self.st.safe(act)
    def p1_open_sync(self):
        def act():
            from .hf16_fix01k_p1 import active_sync,sync_status
            st=self.st;pid=st.require_pid();ep=self.ep.currentText();status=sync_status(st.store,pid,ep);r=active_sync(st.store,pid,ep)
            if status['state']=='RENDERED':
                if not st.confirm('Transaction đã render xong nhưng chưa commit. Chỉ phục hồi bản dựng đã có theo hash, không render lại và không gọi AI. Tiếp tục?'):return
                def recover_work(s,p,e,notify):
                    from .hf16_fix01k_p1 import recover_sync
                    return recover_sync(s,p,e)
                self.run_auto(recover_work,lambda r:self.p1_open_sync())
                return
            if status['state']=='PREPARED':
                raise ValueError('Batch Sync PREPARED · cần đối soát transaction; chưa có bản dựng để phục hồi')
            if not r:raise ValueError('Chưa có phiên bản đồng bộ P1')
            film=r['film'];path=film['picture']
            if file_sha256(path)!=film['sha256']:raise ValueError('File phim đã đổi')
            self.draft=film;self.last_auto_output=path;self.preview.load(path);self.status.setText('P1 bản đồng bộ độc lập · '+path);self.inspector.setText('Trạng thái Sync: '+status['state']+' · '+status['action']+'\n'+' | '.join(film.get('warnings',[])))
        self.st.safe(act)
    def p1_notes(self):
        def act():
            from PySide6.QtWidgets import QDialog,QDialogButtonBox
            from . import hf16_fix01k_p1 as p1
            st=self.st;pid=st.require_pid();ep=self.ep.currentText()
            if st.r8.busy() or st.workers:raise ValueError('Dừng tác vụ trước khi xử lý NOTE')
            if not ep:raise ValueError('Chọn tập phim')
            dlg=QDialog(st);dlg.setWindowTitle('P1 · SHOT CÓ NOTE / CHỜ ĐỒNG BỘ');dlg.resize(950,650);v=QVBoxLayout(dlg);v.addWidget(label('Chỉ làm lại Shot đã chọn; không tự ghép. Đồng bộ chỉ khi bấm nút riêng.'))
            rows=[x for x in p1.current_notes(st.store,pid) if x['episode']==ep];table=QListWidget();v.addWidget(table,1);details=QPlainTextEdit();details.setReadOnly(True);v.addWidget(details,2)
            def current():
                i=table.currentRow()
                if not 0<=i<len(rows):raise ValueError('Chọn Shot')
                return rows[i]
            def show(*_):
                if table.currentRow()<0:return
                n=current();stage=p1.stage_state(st.store,pid,st.store.shot(pid,n['shot_id']))
                try:
                    ranking=p1.best_take_candidates(st.store,pid,n['shot_id'])
                    ranked=ranking.get('candidates',[]);rejected=ranking.get('rejected',[])
                    take_lines=['','XẾP HẠNG TAKE — KỸ THUẬT, CHƯA TỰ CHỌN: '+ranking.get('selection','USER_DECISION_REQUIRED')]
                    take_lines.extend('#'+str(x['rank'])+' '+x['key']+' · '+str(x['decision'])+' · video='+str(x['video_check'])+' · audio='+str(x['audio_check'])+' · issues='+str(x['issue_count']) for x in ranked)
                    take_lines.extend('LOẠI '+str(x.get('key',''))+' · '+str(x['reason']) for x in rejected)
                    ranking_text='\n'.join(take_lines)
                except (OSError,ValueError,KeyError,TypeError) as ex:
                    ranking_text='\nXẾP HẠNG TAKE: CHƯA KHẢ DỤNG · '+str(ex)[:180]
                details.setPlainText(n['shot_id']+' · 0–'+str(n['duration_ms'])+' ms nguồn\nEDL phim: '+str(n.get('film_ranges_ms_edl',[]))+'\n'+'\n'.join(n['issues'])+'\nNgười dùng: '+n['user_decision']+'\nTake chờ: '+stage.get('state','CHƯA LÀM LẠI')+'\n'+str(stage.get('qc',{}).get('issues',''))+ranking_text)
            for n in rows:
                stage=p1.stage_state(st.store,pid,st.store.shot(pid,n['shot_id']));table.addItem(n['shot_id']+' | '+n['user_decision']+' | '+stage.get('state','NOTE'))
            table.currentRowChanged.connect(show)
            if rows:table.setCurrentRow(0)
            h=QHBoxLayout();v.addLayout(h)
            button(h,'XEM NGUỒN',lambda:st.safe(lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(current()['path']))))
            def view_candidate():
                n=current();r=p1.stage_state(st.store,pid,st.store.shot(pid,n['shot_id']))
                if r.get('state')!='READY' or file_sha256(r['path'])!=r['sha256']:raise ValueError('Chưa có Take sẵn sàng')
                QDesktopServices.openUrl(QUrl.fromLocalFile(r['path']))
            button(h,'XEM TAKE MỚI',lambda:st.safe(view_candidate))
            def accept():
                n=current();p1.accept_note(st.store,pid,n['shot_id'],n['sha256']);n['user_decision']='USER_ACCEPTED';table.currentItem().setText(n['shot_id']+' | USER_ACCEPTED');show()
            button(h,'PASS / CHẤP NHẬN',lambda:st.safe(accept))
            def accept_all():
                if not st.confirm('Chấp nhận toàn bộ NOTE của tập đang chọn, không bắt buộc xem? Giữ nguyên kết quả QC và lịch sử Take.'):return
                p1.accept_notes(st.store,pid,rows)
                for i,n in enumerate(rows):
                    n['user_decision']='USER_ACCEPTED';table.item(i).setText(n['shot_id']+' | USER_ACCEPTED')
                show()
            button(v,'DUYỆT TẤT CẢ NOTE CỦA TẬP',lambda:st.safe(accept_all),True)
            def redo():
                n=current();sid=n['shot_id']
                if not st.muse_browser_confirm.isChecked() or not st.muse_video_ref_experiment.isChecked():raise ValueError('Xác nhận quyền Muse media trong Cài đặt')
                client=st.muse_client();model=st.r7_model.text().strip();dlg.accept()
                self.run_auto(lambda s,p,e,notify:p1.retake(s,p,sid,client,model,notify),lambda r:self.status.setText('Take '+sid+' · '+r['state']+' · CHỜ ĐỒNG BỘ; phim cũ giữ nguyên'))
            button(h,'LÀM LẠI / TIẾP TỤC TAKE',lambda:st.safe(redo),True)
            def sync():
                dlg.accept();self.run_auto(lambda s,p,e,notify:p1.sync_ready(s,p,e,notify),lambda r:self.p1_open_sync())
            button(v,'XỬ LÝ ĐỒNG BỘ — TẤT CẢ TAKE SẴN SÀNG',lambda:st.safe(sync),True)
            button(v,'ĐÓNG',dlg.accept);dlg.exec()
        self.st.safe(act)
    def open_scoped_preview(self):
        def act():
            st=self.st;pid=st.require_pid();ep=self.ep.currentText()
            root=st.store.path.parent/'hf16'/pid/'shot_previews'/ep
            from PySide6.QtWidgets import QInputDialog
            records=[]
            for f in sorted(root.glob('*.json'),key=lambda p:p.stat().st_mtime,reverse=True):
                r=json.loads(f.read_text(encoding='utf-8'))
                if r.get('project_id')==pid and r.get('episode')==ep and r.get('scope')=='SHOT_PREVIEW' and Path(r['picture']).is_file() and file_sha256(r['picture'])==r['sha256']:records.append(r)
            if not records:raise ValueError('Chưa có bản dựng Shot hợp lệ.')
            options=[str(i+1)+' · '+', '.join(r['selected_shots'])+' · '+str(r['duration_ms'])+'ms' for i,r in enumerate(records)]
            selected,ok=QInputDialog.getItem(st,'Bản dựng Shot','Chọn bản dựng',options,0,False)
            if not ok:return
            r=records[options.index(selected)];path=r['picture'];lang=st.store.project(pid)['language'].split('-')[0];burn=r.get('burned_subtitles',{}).get(lang,{})
            if burn and Path(burn['path']).is_file() and file_sha256(burn['path'])==burn['sha256']:path=burn['path']
            self.preview.load(path);self.status.setText('SHOT PREVIEW — '+str(r['duration_ms'])+'ms · không phải thành phẩm tập phim');self.inspector.setText(' | '.join(r.get('warnings',[]))+' | Phủ phụ đề: '+json.dumps(r.get('subtitle_coverage',{}),ensure_ascii=False))
        self.st.safe(act)
    def open_fix01j_draft(self):
        def act():
            from . import hf16_fix01j as j
            st=self.st;pid=st.require_pid();ep=self.ep.currentText();rev=st.store.project(pid)['revision']
            ref=j.root(st.store.path.parent,pid)/'edit'/ep/str(rev)/'draft_ref.json'
            if not ref.is_file():raise ValueError('Chưa có bản dựng FIX01J đúng revision. Tạo hoặc tiếp tục hậu kỳ.')
            r=json.loads(ref.read_text(encoding='utf-8'));path=r['picture']
            if r['revision']!=rev or file_sha256(path)!=r['sha256']:raise ValueError('Bản dựng đã đổi')
            lang=st.store.project(pid)['language'].split('-')[0];burn=r.get('burned_subtitles',{}).get(lang,{})
            if burn and Path(burn['path']).is_file() and file_sha256(burn['path'])==burn['sha256']:path=burn['path']
            self.draft=r;self.last_auto_output=path;self.preview.load(path);self.plan.setPlainText(json.dumps(r['plan'],ensure_ascii=False,indent=2));self.status.setText('FIX01J bản nháp · '+path)
            self.inspector.setText('Muse: '+r.get('muse_review',{}).get('status','CHƯA QC')+' · '+str(r.get('completion',''))+' · '+str(len(r.get('p1_notes',[])))+' Shot có NOTE · Chưa duyệt phát hành\n'+' | '.join(r.get('warnings',[])))
        self.st.safe(act)
    def fix01j_edit(self):
        def act():
            from . import hf16_fix01j as j,hf15_auto as a
            st=self.st;pid=st.require_pid();ep=self.ep.currentText()
            if not ep:raise ValueError('Chọn tập')
            from .cp07_studio_candidate import assert_legacy_allowed
            assert_legacy_allowed(st.store.path.parent,pid)
            if not st.muse_browser_confirm.isChecked() or not st.muse_video_ref_experiment.isChecked():raise ValueError('Xác nhận quyền gửi media Muse trong Cài đặt')
            if not st.confirm('Muse phân tích toàn bộ từng Shot đã QC, cắt nhiều đoạn, dựng bản nháp, đồng bộ phụ đề, kiểm định video thật. Không gọi GPT; không ghi đè nguồn. Tiếp tục?'):return
            muse=a.MuseTransport(st.muse_client(),scope=pid+'/'+ep+'/FIX01J_EDIT')
            def work(s,p,e,notify):return j.auto_edit(s,p,e,muse,notify)
            def completed(r):
                self.draft=r;self.last_auto_output=r['picture'];self.preview.load(r['picture']);self.plan.setPlainText(json.dumps(r['plan'],ensure_ascii=False,indent=2));self.status.setText('FIX01J bản nháp · '+r['picture']);self.inspector.setText('Muse final review: '+r['muse_review']['status']+' · Chưa duyệt phát hành')
            self.run_auto(work,completed)
        self.st.safe(act)
    def auto_edit(self):
        def act():
            from . import hf15_auto as a
            muse,gpt,root,cap=self.auto_clients();model=self.st.r7_model.text().strip();attempts=self.st.r8.quality_attempts.value()
            if not self.st.confirm('HF16 Preview: tự gửi MP4 thật cho Muse, tự gọi GPT, tối đa một vòng sửa Shot và dựng nháp. Sử dụng hạn mức tài khoản đã xác nhận; giữ nguồn cũ. Tiếp tục?'):return
            include_music=self.st.confirm('Tự sáng tác và phối nhạc sau khi QC bản dựng đạt? Xác nhận bạn có quyền sử dụng bản nhạc cho thử nghiệm nội bộ; chưa phải quyền phát hành thương mại. Chọn No để chỉ dựng hình.')
            def work(s,p,e,notify):
                return a.auto_postproduction(s,p,e,muse,gpt,cap,notify,model,lambda inv,assessment,required,folder:a.repair_batch(s,p,e,inv,assessment,required,folder,muse.client,model,cap,attempts,notify,direction_gpt=gpt),include_music)
            def done(r):
                if r['state'] in ('REPAIR_REQUIRED','REVIEW_REQUIRED'):
                    self.status.setText('QC chưa đạt; không dựng giả. Xem báo cáo: '+r['folder']);self.inspector.setText('Cần sửa / xác minh thêm: '+', '.join(r.get('required',[])));return
                self.inv=d.inventory(self.st.store,self.st.pid,self.ep.currentText());self.inv['target_ms']=r['draft'].get('accepted_duration_ms',self.inv['target_ms']);self.report=r['report'];self.plan.setPlainText(json.dumps(r['plan'],ensure_ascii=False,indent=2));self.draft=r['draft'];self.last_auto_output=self.draft['picture'];self.cues=[]
                if 'mix' in r:self.last_auto_output=r['mix']['path'];self.cues=[r['cue']]
                self.update_cues();self.preview.load(self.last_auto_output);self.inspector.setText(r['state']+' · Chưa duyệt nghệ thuật');self.status.setText('Đã lưu: '+self.last_auto_output)
            self.run_auto(work,done)
        self.st.safe(act)
    def open_cp07_final(self):
        def act():
            from .cp07_final_preview import current_preview
            from .hf16_fix01j import root
            from .gpt_gateway_link import load
            st=self.st;pid=st.require_pid();ep=self.ep.currentText();revision=st.store.project(pid)['revision']
            rec=load(root(st.store.path.parent,pid)/'edit'/ep/str(revision)/'draft_ref.json')
            result=current_preview(st.store,pid,ep,rec)
            if result is None:raise ValueError('Chưa có hồ sơ QC bản phối CP07. Dùng AUTO nhạc để hoàn tất.')
            self.show_cp07_final(rec,result)
        self.st.safe(act)
    def show_cp07_final(self,rec,result):
        lang=self.st.store.project(self.st.require_pid())['language'].split('-')[0]
        item=result['burned_subtitles'].get(lang,result['mix'])
        self.draft=rec;self.plan.setPlainText(json.dumps(rec['plan'],ensure_ascii=False,indent=2))
        self.cues=[result['cue']];self.update_cues();self.last_auto_output=item['path'];self.preview.load(item['path'])
        self.status.setText('CP07 · '+result['state']+' · bản phối thử nội bộ, chưa duyệt phát hành')
        self.inspector.setText('Final QC: '+result['final_qc']+' · '+str(len(result['notes']))+' NOTE\n'+' | '.join(result['warnings']))
    def auto_music(self):
        def act():
            from . import hf15_auto as a
            if not self.draft:raise ValueError('Cần bản dựng đã nạp')
            rec=dict(self.draft)
            from .cp07_studio_candidate import owner_path,authorize_production
            st=self.st;pid=st.require_pid();rt=None
            if owner_path(st.store.path.parent,pid).exists():
                if not st.muse_browser_confirm.isChecked() or not st.muse_video_ref_experiment.isChecked():raise ValueError('Xác nhận quyền gửi media Muse trong Cài đặt')
                rt=authorize_production(st.store,pid,st.gpt_panel.cp07_sessions.get(pid),'film')
            else:muse,gpt,root,_=self.auto_clients()
            if not self.st.confirm('Gửi bản dựng thật tới Muse sáng tác nhạc. Tool tự tải file. Xác nhận bạn có quyền dùng bản nhạc cho bản phối thử nội bộ? Chưa xác nhận phát hành thương mại.'):return
            def work(s,p,e,notify):
                if s.project(p)['revision']!=rec['revision']:raise ValueError('Revision đã đổi')
                if rt is not None:
                    from .cp07_studio_remaining import mix_current
                    from .cp07_final_preview import finalize_current
                    mix_current(s,p,e,rt,rec,notify,permission=True)
                    return finalize_current(s,p,e,rt,rec,notify)
                return a.mix_auto(rec,muse,gpt,root/'music'/rec['sha256'],notify)
            def done(value):
                if rt is not None:
                    self.show_cp07_final(rec,value);return
                r,entry=value;self.cues=[entry];self.update_cues();self.last_auto_output=r['path'];self.preview.load(r['path']);self.status.setText('Đã phối nháp, chưa Final QC: '+r['path'])
            self.run_auto(work,done)
        self.st.safe(act)
    def reset(self,*_):
        self.last_auto_output=None;self.report=None;self.cues=[];self.preview.load('');super().reset();self.update_cues()
    def load(self):
        self.last_auto_output=None;self.report=None;self.cues=[];self.update_cues();super().load()
    def render(self):
        def act():
            inv=self.require();plan=json.loads(self.plan.toPlainText());d.validate_edit(inv,plan)
            def done(r):
                try:current=json.loads(self.plan.toPlainText())
                except ValueError:current=None
                if current!=plan:
                    self.status.setText('Đã lưu bản nháp cũ; Timeline đã thay đổi, dựng lại khi cần.');return
                self.draft=r;self.last_auto_output=r['picture'];self.cues=[];self.update_cues();self.preview.load(r['picture']);self.inspector.setText('CHƯA DUYỆT NGHỆ THU\n'+'\n'.join(r['warnings']));self.status.setText('Đã dựng nháp: '+r['picture'])
            self.run(lambda st,p,e:d.render_draft(st,p,e,plan),done)
        self.st.safe(act)
    def sync_plan(self):
        if self.syncing:return
        self.syncing=True
        try:
            if not self.inv:raise ValueError('Nạp nguồn')
            plan=json.loads(self.plan.toPlainText());
            if self.draft and plan!=self.draft.get('plan'):
                self.draft=None;self.last_auto_output=None;self.cues=[];self.cue_table.setRowCount(0);self.preview.load('')
            rows=c.timeline_rows(self.inv,plan);self.timeline.set_data(rows,self.inv['target_ms'],self.cues);self.edit.setRowCount(len(rows))
            for i,r in enumerate(rows):
                for j,value in enumerate((r['shot_id'],f"{r['in_ms']/1000:.3f}",f"{r['out_ms']/1000:.3f}",plan['clips'][i].get('reason',''))):
                    x=QTableWidgetItem(str(value));x.setFlags(x.flags() & ~Qt.ItemIsEditable if j==0 else x.flags());self.edit.setItem(i,j,x)
            total=rows[-1]['end_ms'] if rows else 0
            try:d.validate_edit(self.inv,plan);note='Điểm cắt hợp lệ về kỹ thuật, chưa duyệt hình ảnh.'
            except ValueError as ex:note=str(ex)
            self.inspector.setText(note);self.status.setText(f'Timeline {total/1000:.3f}s / {self.inv["target_ms"]/1000:.3f}s · '+note)
        except (ValueError,TypeError,KeyError,AttributeError):
            self.timeline.set_data([],0);self.edit.setRowCount(0);self.draft=None;self.cues=[];self.cue_table.setRowCount(0);self.status.setText('Timeline chưa hợp lệ hoặc chưa có nguồn.')
        finally:self.syncing=False
    def change_clip(self,item):
        if self.syncing or not self.inv:return
        def act():
            plan=json.loads(self.plan.toPlainText());i=item.row();clip=plan['clips'][i];a=round(float(self.edit.item(i,1).text())*1000);b=round(float(self.edit.item(i,2).text())*1000);old=dict(clip);clip.update(in_ms=a,out_ms=b,reason=self.edit.item(i,3).text());c.timeline_rows(self.inv,plan)
            if clip!=old:
                self.draft=None;self.last_auto_output=None;self.cues=[];self.update_cues();self.preview.load('')
            self.plan.setPlainText(json.dumps(plan,ensure_ascii=False,indent=2))
        try:act()
        except (ValueError,TypeError,KeyError,OverflowError) as ex:self.status.setText('Điểm cắt không hợp lệ: '+str(ex));self.sync_plan()
    def save_plan(self):
        def act():
            inv=self.require();plan=json.loads(self.plan.toPlainText());c.timeline_rows(inv,plan);p=pick_export_file(self,self.st.store.path.parent,'Lưu điểm cắt','EDIT_PLAN.json','JSON (*.json)')
            if p:eng.atomic_json(p,plan);self.status.setText('Đã lưu kế hoạch; chưa duyệt nghệ thuật.')
        self.st.safe(act)
    def import_plan(self):
        super().import_plan()
    def import_report(self):
        def act():
            inv=self.require();p,_=QFileDialog.getOpenFileName(self,'Báo cáo Muse','','JSON (*.json)')
            if not p:return
            if Path(p).stat().st_size>2_000_000:raise ValueError('Báo cáo quá lớn')
            self.report=c.validate_report(inv,json.loads(Path(p).read_text(encoding='utf-8-sig')));self.status.setText('Đã nhập báo cáo nguồn-bound; chưa xác minh Muse thực sự xem media.')
        self.st.safe(act)
    def export(self):
        def act():
            inv=self.require();p=pick_export_file(self,self.st.store.path.parent,'Yêu cầu GPT','EDIT_REQUEST_EN.json','JSON (*.json)')
            if p:eng.atomic_json(p,c.director_request(inv,self.report));self.status.setText('Đã xuất yêu cầu GPT text-only')
        self.st.safe(act)
    def proxy(self):
        def act():
            inv=self.require();folder=pick_export_directory(self,self.st.store.path.parent,'Nơi xuất gói Muse')
            if not folder:return
            root=Path(folder)/('MUSE_ANALYSIS_'+uuid.uuid4().hex[:8]);root.mkdir()
            def work(s,p,e):
                cur=d.inventory(s,p,e)
                if cur['revision']!=inv['revision'] or [(x['shot_id'],x['sha256']) for x in cur['shots']]!=[(x['shot_id'],x['sha256']) for x in inv['shots']]:raise ValueError('Nguồn đổi')
                for sh in cur['shots']:d.proxy(sh['path'],root/sh['shot_id'])
                eng.atomic_json(root/'MUSE_REQUEST_EN.json',c.muse_report_request(cur));return str(root)
            self.run(work,lambda p:self.status.setText('Gói phân tích đã xuất; gửi Muse thủ công: '+p))
        self.st.safe(act)
    def play_shot(self):
        def act():
            inv=self.require();i=self.table.currentRow()
            if i>=0:self.preview.load(inv['shots'][i]['path']);self.preview.play()
        self.st.safe(act)
    def play(self):
        if self.draft:self.preview.load(self.last_auto_output or self.draft['picture']);self.preview.play()
    def update_cues(self):
        self.cue_table.setRowCount(len(self.cues))
        for i,x in enumerate(self.cues):
            for j,val in enumerate((Path(x['path']).name,x['start_ms']/1000,x['end_ms']/1000,x['volume'])):self.cue_table.setItem(i,j,QTableWidgetItem(str(val)))
        self.sync_plan()
    def add_cue(self):
        def act():
            if not self.draft:raise ValueError('Dựng và xem bản nháp trước')
            if len(self.cues)>=12:raise ValueError('Tối đa 12 cue')
            p,_=QFileDialog.getOpenFileName(self,'Nhạc có quyền sử dụng','','Audio (*.wav *.mp3 *.m4a *.flac *.ogg)')
            if not p:return
            end=self.draft['duration_ms']/1000;a,ok=QInputDialog.getDouble(self,'Music cue','Bắt đầu (s)',0,0,end,3)
            if not ok:return
            b,ok=QInputDialog.getDouble(self,'Music cue','Kết thúc (s)',end,a,end,3)
            if not ok:return
            vol,ok=QInputDialog.getDouble(self,'Music cue','Gain 0–1',.18,0,1,2)
            if not ok or not self.st.confirm('Xác nhận quyền sử dụng nhạc? Audio nguồn có thể đã có nhạc.'):return
            cue=dict(path=p,start_ms=round(a*1000),end_ms=round(b*1000),volume=vol,rights_confirmed=True)
            if cue['start_ms']>=cue['end_ms'] or any(cue['start_ms']<x['end_ms'] and x['start_ms']<cue['end_ms'] for x in self.cues):raise ValueError('Cue chồng lấn hoặc rỗng')
            self.cues=sorted(self.cues+[cue],key=lambda x:x['start_ms']);self.update_cues()
        self.st.safe(act)
    def remove_cue(self):
        i=self.cue_table.currentRow()
        if 0<=i<len(self.cues):self.cues.pop(i);self.update_cues()
    def mix(self):
        def act():
            if not self.draft or not self.cues:raise ValueError('Cần bản dựng và cue')
            rec=dict(self.draft);cues=[dict(x) for x in self.cues];out=Path(rec['picture']).parent/('music_'+uuid.uuid4().hex[:8]+'.mp4')
            def work(s,p,e):
                if s.project(p)['revision']!=rec['revision']:raise ValueError('Dự án đổi sau dựng')
                r=d.mix_cues(rec,cues,out);eng.atomic_json(out.with_suffix('.json'),r|{'cues':cues});return r
            def done(r):
                if self.draft and self.draft['sha256']==rec['sha256'] and self.cues==cues:self.last_auto_output=r['path'];self.preview.load(r['path'])
                self.status.setText('Bản nháp phối âm đã lưu, cần xem/nghe: '+r['path'])
            self.run(work,done)
        self.st.safe(act)

class Creative(QWidget):
    """Separate new-project form. Submit through existing validated create_project."""
    def __init__(self,st,go):
        super().__init__();self.st=st;self.go=go;root=QVBoxLayout(self);scroll,v=scroll_page();root.addWidget(scroll);heading(v,'Creative Studio','01 / NEW MOVIE  ·  Chỉ cần ý tưởng, định dạng và thời lượng')
        from .cp07_ufs_setup_ui import SkillFirst
        self.skill_first=SkillFirst(self,home=st.store.path.parent,store=st.store)
        skill=panel(v,'00  Chọn Skill trước khi nhập ý tưởng');skill.addWidget(self.skill_first)
        h=QHBoxLayout();v.addLayout(h);a=panel(h,'01  Câu chuyện');self.name=QLineEdit();self.name.setPlaceholderText('Tên phim (có thể để trống)');a.addWidget(self.name);self.idea=QPlainTextEdit();self.idea.setMinimumHeight(170);self.idea.setPlaceholderText('Kể câu chuyện bằng tiếng Việt...');a.addWidget(self.idea);self.extra=QPlainTextEdit();self.extra.setMaximumHeight(90);self.extra.setPlaceholderText('Yêu cầu sáng tạo bổ sung (tùy chọn)');a.addWidget(self.extra);a.addStretch()
        b=panel(h,'02  Phong cách & định dạng');g=QGridLayout();b.addLayout(g);self.fields={}
        for i,(text,attr) in enumerate([('Phong cách','project_style'),('Chế độ','project_mode'),('Khung hình','project_aspect'),('Ngôn ngữ thoại','project_lang'),('Phụ đề','project_sub'),('Lời thoại','dialogue_mode')]):
            src=getattr(st,attr);cb=QComboBox();cb.setEditable(src.isEditable());
            for j in range(src.count()):cb.addItem(src.itemText(j),src.itemData(j))
            cb.setCurrentIndex(src.currentIndex());g.addWidget(label(text),i,0);g.addWidget(cb,i,1);self.fields[attr]=cb
        from .hf16_genres import choices,profile,PROFILES
        self.genre=QComboBox()
        for title,code in choices():self.genre.addItem(title,code)
        g.addWidget(label('Thể loại câu chuyện'),6,0);g.addWidget(self.genre,6,1)
        self.genre_hint=label('','hf13Muted');self.genre_hint.setWordWrap(True);b.addWidget(self.genre_hint)
        def genre_hint(*_):
            from .hf16_genres import annotate
            p=profile({'idea':annotate(self.idea.toPlainText(),self.genre.currentData()),'style':self.fields['project_style'].currentText(),'mode':self.fields['project_mode'].currentText()})
            self.genre_hint.setText('Đề xuất Skill: '+p['label']+' · '+', '.join(PROFILES[k][0] for k in p['secondary'])+'\n'+', '.join(x.split('/')[-1] for x in p['preferred_sources'][:5])+'\nChỉ là ưu tiên; Tool chọn tài liệu theo từng nhiệm vụ, GPT quyết định sáng tạo.')
        self.genre.currentIndexChanged.connect(genre_hint);self.idea.textChanged.connect(genre_hint);self.fields['project_style'].currentTextChanged.connect(genre_hint);self.fields['project_mode'].currentTextChanged.connect(genre_hint);genre_hint()
        b.addWidget(label('Thể loại độc lập với phong cách và định dạng; Tự động không cần thao tác thêm.','hf13Muted'))
        h=QHBoxLayout();v.addLayout(h);a=panel(h,'03  Thời lượng');g=QGridLayout();a.addLayout(g);self.seconds=QSpinBox();self.seconds.setRange(10,20000);self.seconds.setValue(30);self.seconds.setSuffix(' s/tập');self.episodes=QSpinBox();self.episodes.setRange(1,1000);self.episodes.setValue(1);self.reserve=QSpinBox();self.reserve.setRange(0,100);self.reserve.setValue(100);self.reserve.setSuffix(' %');
        for i,(s,w) in enumerate([('Thành phẩm',self.seconds),('Số tập',self.episodes),('Dự phòng — chỉ luồng cũ',self.reserve)]):g.addWidget(label(s),i,0);g.addWidget(w,i,1)
        b=panel(h,'KẾ HOẠCH QUAY DỰ KIẾN');self.summary=label('','hf13Title');b.addWidget(self.summary);self.bar=QProgressBar();b.addWidget(self.bar);b.addWidget(label('Skill UFS: AI tự quyết định thời lượng nguồn. Dự phòng chỉ áp dụng luồng cũ.','hf13Muted'))
        for w in (self.seconds,self.episodes,self.reserve):w.valueChanged.connect(self.update_plan)
        self.skill_first.recipe.currentIndexChanged.connect(self.update_plan)
        self.update_plan();v.addWidget(label('Tool điều phối AI; kết quả phải qua Validator và QC.','hf13Muted'));h=QHBoxLayout();v.addLayout(h);button(h,'Cấu hình Classic / nâng cao',lambda:go(0));button(h,'Tạo dự án và mở thiết lập sản xuất',self.create,True);v.addStretch()
    def update_plan(self,*_):
        if self.skill_first.recipe.currentData() is not None:
            self.reserve.setEnabled(False);self.summary.setText(f'Mục tiêu {self.seconds.value()}s · AI quyết định nguồn');self.bar.setRange(0,1);self.bar.setValue(0);self.bar.setFormat('AUTO SMART · chưa lập kế hoạch quay');return
        self.reserve.setEnabled(True)
        p=d.duration_plan(self.seconds.value(),100/3 if self.reserve.value()==33 else self.reserve.value());
        if self.reserve.value()==100:
            import math
            p['source_seconds']=2*math.ceil(self.seconds.value()/10)*10;p['reserve_seconds']=p['source_seconds']-self.seconds.value()
        self.summary.setText(f"{p['target_seconds']}s  →  {p['source_seconds']}s nguồn  /  +{p['reserve_seconds']}s");self.bar.setRange(0,p['source_seconds']);self.bar.setValue(p['target_seconds']);self.bar.setFormat('Mục tiêu %v giây / nguồn %m giây')
    def create(self):
        def act():
            st=self.st
            if st.r8.busy() or st.workers or st.gpt_panel.inflight:raise ValueError('Đang có tác vụ khác')
            if not self.idea.toPlainText().strip():raise ValueError('Nhập ý tưởng phim')
            from .hf16_genres import annotate
            st.project_title.setText(self.name.text());st.project_idea.setPlainText(annotate(self.idea.toPlainText(),self.genre.currentData()));st.director_options.setChecked(bool(self.extra.toPlainText().strip()));st.director_emotion.setCurrentIndex(0);st.director_ending.setCurrentIndex(0);st.director_freedom.setCurrentIndex(0);st.director_extra.setPlainText(self.extra.toPlainText())
            for attr,cb in self.fields.items():
                src=getattr(st,attr)
                if src.isEditable():src.setCurrentText(cb.currentText())
                else:src.setCurrentIndex(cb.currentIndex())
            st.project_dur.setValue(self.seconds.value());st.project_ep.setValue(self.episodes.value());st.hf12_buffer.setValue(33 if self.skill_first.recipe.currentData() is not None else self.reserve.value())
            pid=st.create_project(skill_first=self.skill_first)
            if not pid:return
            self.go(0);st.tabs.widget(0).setCurrentIndex(1)
            if self.skill_first.recipe.currentData() is not None:st.gpt_panel.send_cp07()
        self.st.safe(act)

class Shell(QWidget):
    def __init__(self,st,tabs):
        super().__init__(st);self.st=st;self.tabs=tabs;self.signature=None;self.monitor_signature=None;self.last_pid=None;self.gallery_signature=None;h=QHBoxLayout(self);h.setContentsMargins(4,4,4,4);h.setSpacing(10)
        nav=QFrame();nav.setObjectName('hf13Nav');nav.setFixedWidth(222);n=QVBoxLayout(nav);n.setContentsMargins(14,18,14,14);n.setSpacing(6);n.addWidget(label('◈  MOVIE FACTORY','hf13Title'));n.addWidget(label(release_label(),'hf13Muted'));n.addSpacing(12);h.addWidget(nav)
        area=QWidget();a=QVBoxLayout(area);a.setContentsMargins(0,0,0,0);h.addWidget(area,1);bar=QHBoxLayout();a.addLayout(bar);self.current=label('Chưa chọn dự án','hf13Section');bar.addWidget(self.current,1);self.mode_button=button(bar,'AI DỰ ÁN',lambda:st.safe(self.choose_ai),True);self.stop_button=button(bar,'Dừng sản xuất',lambda:st.safe(st.r8.pause));button(bar,'Cài đặt',lambda:self.go(10));self.stack=QStackedWidget();a.addWidget(self.stack,1)
        dash,v=scroll_page();heading(v,'Production Command Center','STUDIO OVERVIEW  /  Dự án · Tiến độ · AI engines');r=QHBoxLayout();v.addLayout(r);self.metrics=[]
        for s in ('DỰ ÁN','SCENE HIỆN TẠI','SHOT ĐẠT QC','VIDEO ĐÃ TẢI'):
            x=panel(r,s);w=label('—','hf13Metric');x.addWidget(w);self.metrics.append(w)
        r=QHBoxLayout();v.addLayout(r);x=panel(r,'DỰ ÁN ĐANG LÀM');self.hero=QLabel('Chưa có ảnh dự án');self.hero.setObjectName('mediaPreview');self.hero.setMinimumHeight(170);self.hero.setAlignment(Qt.AlignCenter);x.addWidget(self.hero);self.project=label('Chưa chọn','hf13Title');x.addWidget(self.project);self.detail=label('');x.addWidget(self.detail);self.progress=QProgressBar();x.addWidget(self.progress);button(x,'Mở sản xuất',lambda:self.go(2),True)
        x=panel(r,'LIVE SYSTEM');self.health=label('Chờ trạng thái Gateway');x.addWidget(self.health);self.pipeline=label('Chưa có dữ liệu');x.addWidget(self.pipeline);button(x,'Live Monitor',lambda:self.go(11));x.addStretch()
        x=panel(v,'THƯ VIỆN PHIM  /  Chọn để mở');self.library=QListWidget();self.library.setViewMode(QListWidget.IconMode);self.library.setResizeMode(QListWidget.Adjust);self.library.setMovement(QListWidget.Static);self.library.setIconSize(QSize(180,100));self.library.setGridSize(QSize(220,160));self.library.setMinimumHeight(190);self.library.itemDoubleClicked.connect(self.open_project);x.addWidget(self.library);v.addStretch()
        self.stack.addWidget(dash);self.tab_scroll=QScrollArea();self.tab_scroll.setWidgetResizable(True);self.tab_scroll.setWidget(tabs);self.stack.addWidget(self.tab_scroll);self.editor=Editor(st);self.editor_scroll=QScrollArea();self.editor_scroll.setWidgetResizable(True);self.editor_scroll.setWidget(self.editor);self.stack.addWidget(self.editor_scroll);self.creative=Creative(st,self.go);self.stack.addWidget(self.creative)
        sys_page,v=scroll_page();heading(v,'Smart System Center','SYSTEM HEALTH  /  Kết nối thật, không tự suy diễn từ health');self.system_health=label('Đang lấy trạng thái');v.addWidget(self.system_health);g=QGridLayout();v.addLayout(g)
        for i,(title,desc,fn) in enumerate([('GPT Gateway','Đăng nhập và model; kiểm tra phiên',lambda:self.go(5)),('Muse Gateway','Tài khoản, Proxy và kiểm thử thật',lambda:self.go(4)),('Audio & FFmpeg','Model Whisper, âm thanh, dữ liệu',lambda:self.go(4)),('Data & Diagnostics','Backup, ZIP theo ngày, kỹ thuật',lambda:self.go(4))]):
            w=QFrame();w.setObjectName('hf13Panel');l=QVBoxLayout(w);l.addWidget(label(title,'hf13Section'));l.addWidget(label(desc,'hf13Muted'));button(l,'Mở cấu hình',fn);g.addWidget(w,i//2,i%2)
        from .cp07_hub_boundary import CENTER_CONTRACT_VERSION,PRODUCTION_ENABLED
        hub_note=label('Kết nối Gateway Center · '+CENTER_CONTRACT_VERSION+' · '+('Đã bật' if PRODUCTION_ENABLED else 'CHƯA KÍCH HOẠT — cần nghiệm thu SDK/API production của Center')+'\nGateway hiện hữu vẫn phục vụ dự án và phục hồi Job cũ.','hf13Muted');hub_note.setWordWrap(True);v.addWidget(hub_note)
        from .cp07_center_probe_ui import CenterPreflightPane
        self.center_preflight=CenterPreflightPane(st);v.addWidget(self.center_preflight)
        from .cp07_api_settings_ui import open_manager
        button(v,'Kết nối cũ · Claude / Gemini (cấu hình, lịch sử)',lambda:st.safe(lambda:open_manager(st)))
        button(v,'XUẤT ZIP CHẨN ĐOÁN HF16 (kể cả đang chạy)',st.r8.export_direction);button(v,'Kiểm tra trạng thái Gateway',lambda:st.safe(st.gateway_control.refresh));button(v,'FIX01K · MODEL / QC / NHỊP PHIM',lambda:st.safe(lambda:__import__('app.hf16_fix01j_ui',fromlist=['dialog']).dialog(st)));button(v,'Cài đặt đầy đủ / Classic',lambda:self.go(4));v.addStretch();self.stack.addWidget(sys_page)
        monitor=QWidget();v=QVBoxLayout(monitor);v.setContentsMargins(12,10,12,10);v.setSpacing(6)
        heading(v,'Live Production Center PRO','GPT / Muse / Claude / Gemini · Media / hậu kỳ · Receipt và Gateway tách biệt · Chỉ đọc');self.live_health=label('Chờ kiểm tra');v.addWidget(self.live_health)
        from .hf10_monitor import MonitorPane
        from .hf16_adaptive_ui import ResearchPanel
        self.gpt_jobs_poll=Poller();self.live_gpt_status=label('Chưa kiểm tra GPT');v.addWidget(self.live_gpt_status)
        self.unified_poll=Poller(interval=5,label='Receipt Multi-AI');self.unified_scope=None
        filters=QHBoxLayout();v.addLayout(filters);filters.addWidget(QLabel('Phạm vi'))
        self.live_scope=QComboBox();self.live_scope.setObjectName('cp07LiveScope');self.live_scope.addItem('Dự án hiện tại',False);self.live_scope.addItem('Toàn hệ thống',True);filters.addWidget(self.live_scope)
        filters.addWidget(QLabel('AI'));self.live_provider=QComboBox();self.live_provider.setObjectName('cp07LiveProvider')
        for name,key in (('Tất cả','ALL'),('GPT','GPT'),('Muse','MUSE'),('Claude','CLAUDE'),('Gemini','GEMINI'),('Tool / chưa gán','UNASSIGNED')):self.live_provider.addItem(name,key)
        filters.addWidget(self.live_provider)
        self.live_tool_rows=QCheckBox('Hiện tiến trình kỹ thuật Tool');self.live_tool_rows.setChecked(False);filters.addWidget(self.live_tool_rows);filters.addStretch()
        split=QSplitter(Qt.Horizontal);split.setChildrenCollapsible(False);v.addWidget(split,1)
        self.jobs=QTableWidget(0,9);self.jobs.setHorizontalHeaderLabels(['Dự án / Shot','Loại','Model / Profile','Trạng thái','Job ID','Tạo/Bắt đầu (ICT)','Kết thúc (ICT)','Cập nhật (ICT)','Đến cập nhật']);self.jobs.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch);self.jobs.horizontalHeader().setMinimumSectionSize(80);self.jobs.setEditTriggers(QTableWidget.NoEditTriggers);self.jobs.setSelectionBehavior(QAbstractItemView.SelectRows);self.jobs.setSelectionMode(QAbstractItemView.SingleSelection)
        self.jobs.setColumnWidth(0,155);self.jobs.setColumnWidth(1,215);self.jobs.setColumnWidth(2,175);self.jobs.setColumnWidth(3,260);self.jobs.setColumnHidden(4,True);self.jobs.setWordWrap(True);split.addWidget(self.jobs)
        self.jobs.verticalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.live_details=QTabWidget();self.live_research=ResearchPanel(st);self.live_reader=MonitorPane(st);self.live_details.addTab(self.live_research,'Nghiên cứu dự án');self.live_details.addTab(self.live_reader,'Chi tiết Job GPT');split.addWidget(self.live_details);self.live_details.setMinimumWidth(250);split.setStretchFactor(0,7);split.setStretchFactor(1,3);split.setSizes([900,400])
        self.jobs.itemSelectionChanged.connect(self.select_live_job)
        self.jobs.cellDoubleClicked.connect(lambda *_:self.open_selected_gpt_if_any())
        controls=QHBoxLayout();v.addLayout(controls);button(controls,'Chi tiết Job',lambda:st.safe(self.open_selected_job));button(controls,'Mở cửa sổ lớn',lambda:st.safe(self.open_selected_gpt_window));button(controls,'GPT / Workflow',lambda:self.go(5));button(controls,'Muse Live',lambda:st.safe(st.r8.muse_live));button(controls,'ZIP HF16',st.r8.export_direction);self.monitor_scroll=QScrollArea();self.monitor_scroll.setWidgetResizable(True);self.monitor_scroll.setWidget(monitor);self.stack.addWidget(self.monitor_scroll)
        from .hf16_fix01c_ui import CinemaLab,MuseReceiptPane
        self.lab=CinemaLab(st);self.stack.addWidget(self.lab);self.muse_receipts=MuseReceiptPane(st);self.live_details.addTab(self.muse_receipts,'Chi tiết Muse Text')
        from .cp07_live_ui import MultiAIPane
        self.multi_ai=MultiAIPane();self.live_details.addTab(self.multi_ai,'Multi-AI Receipts')
        from .cp07_gateway_live_ui import GatewayPane
        self.gateway_live=GatewayPane();self.live_details.addTab(self.gateway_live,'Gateway & Muse Account Pool')
        from .cp07_direct_live_ui import DirectPoolPane
        self.direct_live=DirectPoolPane();self.live_details.addTab(self.direct_live,'Pool cũ · Claude / Gemini')
        self.buttons=[]
        for s,t,ic in [('Tổng quan',-1,QStyle.SP_ComputerIcon),('Tạo phim mới',8,QStyle.SP_FileDialogNewFolder),('Kịch bản',0,QStyle.SP_FileDialogDetailedView),('Master Studio',1,QStyle.SP_DirIcon),('Cinema Lab',12,QStyle.SP_DialogHelpButton),('Sản xuất phim',2,QStyle.SP_MediaPlay),('Cinema Editor / Audio',7,QStyle.SP_MediaSeekForward),('Phim hoàn chỉnh',3,QStyle.SP_DialogApplyButton),('Live Monitor',11,QStyle.SP_FileDialogListView),('Cài đặt',10,QStyle.SP_ComputerIcon)]:
            b=button(n,s,lambda _,t=t:self.go(t));b.setIcon(self.style().standardIcon(ic));b.setCheckable(True);b.setObjectName('hf13NavButton');self.buttons.append((b,t))
        n.addStretch();self.nav_status=label('GPT / Muse · Chờ kiểm tra','hf13Muted');n.addWidget(self.nav_status);n.addWidget(self.multi_ai.summary);n.addWidget(self.gateway_live.summary);n.addWidget(self.direct_live.summary);self.timer=QTimer(self);self.timer.timeout.connect(self.refresh);self.timer.start(2500);tabs.currentChanged.connect(self.tab_changed);self.go(-1)
        self.restyle_existing()
    def restyle_existing(self):
        ws=self.st.r8;ws.owners.setViewMode(QListWidget.IconMode);ws.owners.setResizeMode(QListWidget.Adjust);ws.owners.setMovement(QListWidget.Static);ws.owners.setIconSize(QSize(112,100));ws.owners.setGridSize(QSize(165,145));ws.owners.setWordWrap(True)
        ws.jobs_live.setMaximumHeight(76);ws.canvas.setMinimumHeight(320)
        from .hf14_ui import Flow
        self.flow=Flow(self.st);pl=ws.production.layout();pl.removeWidget(ws.canvas);self.flow_tabs=QTabWidget();self.flow_tabs.addTab(self.flow,'Tiến trình phim');self.flow_tabs.addTab(ws.canvas,'Canvas Classic / kỹ thuật');from .hf16_qc_ui import CinemaQC
        self.cinema_qc=CinemaQC(self.st,Player);self.flow_tabs.addTab(self.cinema_qc,'Cinema QC');pl.addWidget(self.flow_tabs,1)
        # Retain original final list for approval/repair; add a separate real player.
        lay=ws.final.layout();lay.removeWidget(ws.final_list);sp=QSplitter(Qt.Horizontal);sp.addWidget(ws.final_list);self.review=Player();sp.addWidget(self.review);sp.setSizes([340,850]);lay.insertWidget(1,sp,1);from .hf14_ui import open_drafts
        button(lay,'Xem các phiên bản dựng / phối nhạc (không ghi đè)',lambda:self.st.safe(lambda:open_drafts(self.st)));ws.final_list.currentItemChanged.connect(lambda *_:self.review_refresh());ws.final_list.setMinimumWidth(240)
    def review_refresh(self):
        r=self.st.r8.current_film();self.review.load(r['path'] if r else '')
    def open_project(self,item):
        if self.st.r8.busy() or self.st.workers:
            self.st.statusBar().showMessage('Đang có tác vụ, chưa chuyển dự án.',8000);return
        i=self.st.project_selector.findData(item.data(Qt.UserRole))
        if i>=0:self.st.project_selector.setCurrentIndex(i);self.go(2)
    def tab_changed(self,i):
        # Internal legacy selection while running a Lab test must not steal the page.
        if self.stack.currentIndex()==6 and self.st.r8.busy():return
        if i>=0:self.editor.preview.pause();self.tab_scroll.verticalScrollBar().setValue(0);self.stack.setCurrentIndex(1);self.highlight(i)
    def highlight(self,t):
        for b,x in self.buttons:b.setChecked(x==(10 if t in (4,5) else t))
    def go(self,t):
        if t!=7:self.editor.preview.pause()
        if hasattr(self,'review') and t!=3:self.review.pause()
        if t==-1:self.stack.setCurrentIndex(0);self.refresh()
        elif t==7:self.editor.refresh();self.stack.setCurrentIndex(2)
        elif t==8:self.stack.setCurrentIndex(3)
        elif t==10:self.stack.setCurrentIndex(4);self.refresh()
        elif t==11:self.stack.setCurrentIndex(5);self.refresh()
        elif t==12:self.stack.setCurrentIndex(6)
        elif self.tabs.isTabEnabled(t):self.tabs.setCurrentIndex(t);self.stack.setCurrentIndex(1)
        else:
            if t==4 and self.st.r8_busy():
                self.st.info('Đang sản xuất: cấu hình thay đổi được khóa an toàn. Xem Live Monitor, QC chỉ đọc hoặc xuất ZIP HF16 ngay trong Smart System Center.')
            return
        self.highlight(t)
    def choose_ai(self):
        self.st.gpt_panel.engine_policy();self.refresh()
    def poster_path(self,pid):
        for a in reversed(self.st.store.assets(pid)):
            p=a['local_path'];
            if a.get('approved') and Path(p).suffix.lower() in ('.png','.jpg','.jpeg','.webp') and Path(p).is_file():return p
        return ''
    def export_hf15(self):
        from .hf15_auto import safe_diagnostic
        def act():
            pid=self.st.require_pid();path=pick_export_file(self,self.st.store.path.parent,'Xuất chẩn đoán HF15','HF15_FIX02_DIAGNOSTICS.zip','ZIP (*.zip)','logs')
            if path:
                safe_diagnostic(self.st.store.path.parent/'hf15'/pid,path);self.st.statusBar().showMessage('Đã xuất ZIP chẩn đoán HF15',8000)
        self.st.safe(act)
    def open_selected_gpt_if_any(self):
        row=self.jobs.currentRow();item=self.jobs.item(row,1) if row>=0 else None
        if item and item.text().startswith('GPT ·') and not item.text().startswith(('GPT · ROUTER ·','GPT · EXCHANGE ·')):self.st.safe(self.open_selected_gpt)
    def select_live_job(self):
        row=self.jobs.currentRow();kind=self.jobs.item(row,1) if row>=0 else None;item=self.jobs.item(row,4) if row>=0 else None
        self.live_reader.set_job(item.text() if kind and item and kind.text().startswith('GPT ·') and not kind.text().startswith(('GPT · ROUTER ·','GPT · EXCHANGE ·')) else None)
        if kind and item and kind.text().startswith(('MUSE MEDIA','image ·','video ·')):
            self.live_details.setCurrentWidget(self.gateway_live)
        elif kind and item and kind.text().startswith('MUSE TEXT'):
            self.muse_receipts.show_job(item.text());self.live_details.setCurrentWidget(self.muse_receipts)
        elif kind and any(kind.text().startswith(p+' · '+layer+' ·') for p in ('GPT','MUSE','CLAUDE','GEMINI','UNASSIGNED') for layer in ('ROUTER','EXCHANGE')):
            self.live_reader.set_job(None);self.live_details.setCurrentWidget(self.multi_ai)
    def open_selected_job(self):
        row=self.jobs.currentRow();kind=self.jobs.item(row,1) if row>=0 else None
        if kind and (kind.text().startswith(('MUSE TEXT','MUSE MEDIA','image ·','video ·')) or any(kind.text().startswith(p+' · '+layer+' ·') for p in ('GPT','MUSE','CLAUDE','GEMINI','UNASSIGNED') for layer in ('ROUTER','EXCHANGE'))):
            self.select_live_job();return
        self.open_selected_gpt()
    def open_selected_gpt(self):
        self.select_live_job()
        if not self.live_reader.jid:raise ValueError('Chọn một dòng Job GPT trong bảng.')
        self.live_details.setCurrentWidget(self.live_reader)
    def open_selected_gpt_window(self):
        self.open_selected_gpt();self.st.gateway_control.open_monitor(self.live_reader.jid)
    def refresh(self):
        st=self.st;self.editor.refresh();pid=st.pid;
        self.stop_button.setText('Đang dừng an toàn…' if st.r8.busy() and st.r8.stop and st.r8.stop.is_set() else 'Dừng sản xuất' if st.r8.busy() else 'Đã dừng cục bộ')
        self.stop_button.setEnabled(bool(st.r8.busy() or st.r8.auto_queue) and not bool(st.r8.stop and st.r8.stop.is_set()))
        from .hf16_ai_router import policy
        from .cp07_studio_candidate import owner_path,read_owner
        mode_label=policy(st.store.path.parent,pid) if pid else 'Chọn dự án'
        if pid and owner_path(st.store.path.parent,pid).exists():
            try:mode_label='CP07 · '+read_owner(st.store.path.parent,pid)['policy']['mode']
            except (OSError,ValueError,KeyError,TypeError):mode_label='CP07 · Cần đối soát'
        self.mode_button.setText('AI · '+mode_label);self.mode_button.setEnabled(bool(pid) and not st.r8_busy() and not st.workers and not st.gpt_panel.inflight)
        p=st.store.project(pid) if pid else None;sc=st.store.scenes(pid) if p else [];sh=st.store.shots(pid) if p else [];jobs=st.store.jobs(pid) if p else [];projects=st.store.projects();self.current.setText(p['title'] if p else 'Chưa chọn dự án');self.project.setText(p['title'] if p else 'Chưa chọn dự án')
        for w,val in zip(self.metrics,(len(projects),len(sc),f'{sum(s["status"]=="QC_PASS" for s in sh)}/{len(sh)}',sum(j['kind']=='video' and j['status'].lower()=='downloaded' for j in jobs))):w.setText(str(val))
        if p:
            from .progress import project_milestones
            m=project_milestones(st.store,pid);self.detail.setText(f'{p["style"]} · {p["aspect"]} · {p["target_sec"]}s/tập\n'+m['detail']);self.progress.setValue(m['percent'] or 0);self.progress.setFormat(m['detail'])
        else:self.detail.setText('Tạo phim mới để bắt đầu');self.progress.setValue(0);self.progress.setFormat('Chưa có dữ liệu')
        self.pipeline.setText(f'Kịch bản: {len(sc)} Scene\nShot: {len(sh)}\nQC: {sum(s["status"]=="QC_PASS" for s in sh)} đạt kỹ thuật / duyệt\nMedia AI: xem kết quả từng Job / QC; không suy ra từ cấu hình')
        control=st.gateway_control;health=control.status.text()+'\n'+control.muse_status.text();self.health.setText(health);self.system_health.setText(health);self.live_health.setText(health+'\n'+__import__('app.hf16_fix01k',fromlist=['live_status']).live_status(st.store.path.parent,pid,st.r8.busy(),bool(st.r8.stop and st.r8.stop.is_set())));self.nav_status.setText('GPT / Muse · Xem trạng thái tại Hệ thống')
        key=(pid,tuple((x['id'],x['revision'],x['title']) for x in projects),st.store.db.total_changes,st.store.db.execute('PRAGMA data_version').fetchone()[0])
        if key!=self.signature:
            self.signature=key;self.library.clear()
            for x in projects:
                item=QListWidgetItem(thumb(self.poster_path(x['id']),QSize(180,100)),x['title']+'\n'+str(x['target_sec'])+'s · '+x['aspect']);item.setData(Qt.UserRole,x['id']);self.library.addItem(item)
            poster=self.poster_path(pid) if p else '';self.hero.clear()
            if poster:self.hero.setPixmap(thumb(poster,QSize(420,180)).pixmap(420,180))
            else:self.hero.setText('Chưa có ảnh Master được duyệt')
        # Refresh gallery icons when actual owner list changes; original items retain IDs.
        if hasattr(self,'review'):
            ws=st.r8;sig=(key,tuple(ws.owners.item(i).text() for i in range(ws.owners.count())))
            if sig!=self.gallery_signature:
                self.gallery_signature=sig
                for i in range(ws.owners.count()):
                    it=ws.owners.item(i);data=it.data(Qt.UserRole)
                    if isinstance(data,(list,tuple)) and len(data)==2:
                        from .asset_reuse import owner
                        o=owner(st.store,pid,*data)
                        if o:it.setIcon(thumb(o.get('master_path','')))
            if self.stack.currentIndex()==1 and self.tabs.currentIndex()==3:self.review_refresh()
        self.multi_ai.tick(st.store.path.parent,tuple(x['id'] for x in projects),visible=self.stack.currentIndex()==5)
        from . import managed_common
        self.gpt_jobs_poll.tick(managed_common.status)
        self.gateway_live.tick(st,self.gpt_jobs_poll,tuple(x['id'] for x in projects),visible=self.stack.currentIndex()==5)
        self.direct_live.tick(st.store.path.parent,visible=self.stack.currentIndex()==5)
        if self.stack.currentIndex()==5:
            from .production_control import identity
            from .hf15_auto import receipt_rows
            from .cp07_unified_monitor import local_snapshot,table_rows_with_times,account_label
            all_projects=bool(self.live_scope.currentData());provider=self.live_provider.currentData()
            scope=tuple(sorted(x['id'] for x in projects if all_projects or x['id']==pid))
            profiles=st.muse_profile_rows()
            # Only immutable profile mapping crosses the worker boundary.
            mapped=tuple({'gateway_account_id':x.get('gateway_account_id'),'label':x.get('label')} for x in profiles)
            home=st.store.path.parent
            scope_key=(str(home),scope,tuple((x['gateway_account_id'],x['label']) for x in mapped))
            if scope_key!=self.unified_scope:
                self.unified_scope=scope_key;self.unified_poll=Poller(interval=5,label='Receipt Multi-AI')
            self.unified_poll.tick(lambda:local_snapshot(home,scope,mapped))
            data=self.unified_poll.snapshot
            self.live_gpt_status.setText(self.gpt_jobs_poll.state+' · '+self.unified_poll.state+
                ' · Receipt không phải heartbeat · Gộp Native/Router: '+str(data.get('merged_native_pairs',0))+
                (' · Dữ liệu bị giới hạn' if data.get('truncated') else '')+
                (' · Receipt lỗi: '+str(data['invalid_receipts']) if data.get('invalid_receipts') else ''))
            other=[]
            for x in st.store.progress_rows('',100):
                if x['project_id'] in scope and (self.live_tool_rows.isChecked() or provider=='UNASSIGNED'):
                    other.append(dict(project=x['project_id'],kind='TOOL · '+x['category']+' · '+x['item_id'],
                        profile=account_label(mapped,x.get('account_id')),status=x['state']+' · '+x['stage']+(' · '+str(x.get('detail') or '')[:500] if x['state']=='FAILED' else ''),id=x['work_id'],provider='UNASSIGNED'))
            for project in projects:
                project_id=project['id']
                if project_id not in scope:continue
                extra=receipt_rows(home/'hf15'/project_id)+receipt_rows(home/'fix01j'/project_id)+receipt_rows(home/'hf16'/project_id/'ufs_master_review')
                for x in extra[:100]:
                    other.append(dict(project=project_id,kind='MUSE MEDIA · '+x.get('mode','MEDIA'),
                        profile=account_label(mapped,x.get('account_id')),status=x['state']+' · '+x.get('stage',''),
                        id=x['id'],provider='MUSE',**{k:x.get(k) for k in ('created_at','started_at','completed_at','finished_at','updated_at')}))
                from .cp07_monitor_time import media_evidence
                for j in st.store.jobs(project_id)[:50]:
                    times=media_evidence(j);aid=times.pop('account_id',None);name=identity(st.store,j['id'])['profile_label']
                    if name=='CHƯA XÁC ĐỊNH PROFILE' and aid:name=account_label(mapped,aid)
                    other.append(dict(project=project_id,kind=j['kind']+' · '+j['shot_id'],
                        profile=name,status=j['status'],id=j['id'],provider='MUSE',**times))
            rows=table_rows_with_times(projects,pid,all_projects,provider,self.gpt_jobs_poll.snapshot,self.gpt_jobs_poll.stale,
                data,self.unified_poll.stale,other)
            sig=(pid,tuple(rows))
            if sig!=self.monitor_signature:
                selected=self.jobs.item(self.jobs.currentRow(),4) if self.jobs.currentRow()>=0 else None
                selected_id=selected.text() if selected else None
                self.monitor_signature=sig;self.jobs.blockSignals(True);self.jobs.setRowCount(len(rows))
                for i,row in enumerate(rows):
                    for k,val in enumerate(row):
                        item=QTableWidgetItem(str(val));item.setToolTip(str(val));self.jobs.setItem(i,k,item)
                    if selected_id==row[4]:self.jobs.selectRow(i)
                self.jobs.blockSignals(False);self.select_live_job()
            self.live_research.refresh()
        if hasattr(self,'flow') and self.stack.currentIndex()==1 and self.tabs.currentIndex()==2:self.flow.refresh()
        for b,t in self.buttons:
            if 0<=t<6:b.setEnabled(self.tabs.isTabEnabled(t))
