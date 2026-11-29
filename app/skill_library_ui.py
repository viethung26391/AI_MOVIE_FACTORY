"""Modeless Skill library manager; downloads run on Studio tracked worker."""
from pathlib import Path
import datetime as dt, threading
from PySide6.QtCore import Qt,QTimer
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QTableWidget,QTableWidgetItem,QHeaderView,QAbstractItemView,QPlainTextEdit,QFileDialog,QInputDialog,QProgressBar,QMessageBox,QLineEdit)
from . import skill_downloader as lib

GROUPS={'Tự động theo nội dung':sorted(lib.ROLES), 'Biên kịch / đối thoại / hook':['screenplay','dialogue','hook','crew','reels'], 'Đạo diễn / Prompt Muse':['directing','camera','prompt','continuity'], 'Nhân vật / bối cảnh / storyboard':['character','environment','storyboard','animation'], 'QC / dựng / âm thanh':['production','continuity','editing','audio'], 'Đa nhiệm (điện ảnh chung)':sorted(lib.ROLES-{'research'}), 'Nghiên cứu':['research']}

def local_time(value):
    if not value:return '—'
    try:return dt.datetime.fromtimestamp(float(value),dt.timezone(dt.timedelta(hours=7))).strftime('%d/%m %H:%M:%S')+' VN'
    except (ValueError,TypeError,OverflowError):return '—'

class SkillLibrary(QDialog):
    def __init__(self,studio,cache):
        super().__init__(studio);self.st=studio;self.cache=Path(cache);self.setWindowTitle('FULL SKILL LIBRARY · P3.2.5');self.resize(1130,680);self.setModal(False);self.rows=[]
        v=QVBoxLayout(self);heading=QLabel('FULL SKILL LIBRARY & ADAPTIVE INTELLIGENCE PRO');heading.setStyleSheet('font-size: 21px; font-weight: 600;');v.addWidget(heading)
        sub=QLabel('Kho đầy đủ tách khỏi ngân sách GPT. Tải ZIP hoặc văn bản chọn lọc, tự lập chỉ mục, không chạy code. V8.6 giữ nguyên.');sub.setWordWrap(True);v.addWidget(sub)
        self.summary=QLabel();self.summary.setWordWrap(True);v.addWidget(self.summary);self.progress=QProgressBar();v.addWidget(self.progress)
        h=QHBoxLayout();v.addLayout(h);self.buttons=[]
        for title,fn in [('TẢI / BỔ SUNG',lambda:self.start(False)),('KIỂM TRA CẬP NHẬT',lambda:self.start(True)),('TẠM DỪNG',self.pause),('NHẬP ZIP',lambda:self.local(False)),('NHẬP FOLDER',lambda:self.local(True)),('THÊM LINK',self.add)]:
            b=QPushButton(title);b.clicked.connect(lambda _,f=fn:self.st.safe(f));h.addWidget(b);self.buttons.append(b)
        self.table=QTableWidget(0,6);self.table.setHorizontalHeaderLabels(['Repository','Nội dung cache','Tài liệu','License','Commit','Lần tải / trạng thái']);self.table.setSelectionBehavior(QAbstractItemView.SelectRows);self.table.setEditTriggers(QAbstractItemView.NoEditTriggers);self.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.Stretch);self.table.horizontalHeader().setSectionResizeMode(5,QHeaderView.Stretch);v.addWidget(self.table,4)
        self.detail=QPlainTextEdit();self.detail.setReadOnly(True);self.detail.setPlaceholderText('Chọn repository để xem phạm vi, thời gian, file và lý do chưa tải.');v.addWidget(self.detail,2);self.table.currentCellChanged.connect(lambda *_:self.show_detail())
        h=QHBoxLayout();v.addLayout(h);b=QPushButton('Làm mới bảng');b.clicked.connect(self.refresh);h.addWidget(b);b=QPushButton('Token GitHub (tùy chọn)');b.clicked.connect(lambda:self.st.safe(self.set_token));h.addWidget(b);b=QPushButton('XEM SKILL GPT SẼ NHẬN');b.clicked.connect(lambda:self.st.safe(self.preview));h.addWidget(b);b=QPushButton('ĐÁNH GIÁ SKILL');b.clicked.connect(lambda:self.st.safe(self.feedback));h.addWidget(b);h.addStretch();b=QPushButton('Đóng bảng (không hủy hàng đợi)');b.clicked.connect(self.close);h.addWidget(b)
        self.timer=QTimer(self);self.timer.setInterval(5000);self.timer.timeout.connect(self.refresh_if_visible);self.timer.start();self.refresh()
    def set_token(self):
        if getattr(self.st,'github_sync_busy',False):raise ValueError('Chờ tải xong hoặc tạm dừng')
        token,ok=QInputDialog.getText(self,'GitHub Token','Token chỉ dùng cho GitHub API, giữ trong RAM đến khi đóng Studio. Để trống để xóa.',QLineEdit.Password)
        if ok:self.st.skill_token=token.strip()
    def refresh_if_visible(self):
        if self.isVisible() and (getattr(self.st,'github_sync_busy',False) or lib.state(self.cache).get('enabled')):
            # Queue progress only; full inventory hash check runs when worker finishes or user refreshes.
            state=lib.state(self.cache)
            self.progress.setFormat('%v / %m repo · Hàng đợi: '+str(len(state.get('pending',[]))))
            if state.get('due') and not lib.due(self.cache):self.progress.setFormat('%v / %m repo · Tiếp tục '+local_time(state['due']))
    def refresh(self):
        rows=lib.cache_data(self.cache,include_text=False)['context/github_sources.json'];s=lib.state(self.cache);busy=getattr(self.st,'github_sync_busy',False);selected=self.table.currentRow();self.rows=rows
        good=sum(x['status']=='ORIGINAL_FETCHED' for x in rows);manual=sum(x['status']=='USER_SUPPLIED' for x in rows);docs=sum(sum(n.lower().endswith('.md') for n in x.get('files',{})) for x in rows)
        pending=len(s.get('pending',[]));wait=(' · Tiếp tục sau '+local_time(s.get('due'))) if s.get('enabled') and pending and not lib.due(self.cache) else ''
        legacy=sum(bool(x.get('files')) and x.get('library_schema')!=lib.LIBRARY_SCHEMA for x in rows)
        self.summary.setText(f'{len(rows)} repository  |  Gốc đã xác minh: {good}  |  Người dùng cung cấp: {manual}  |  Markdown: {docs}  |  Cache cũ cần bổ sung: {legacy}  |  Hàng đợi: {pending}'+(' · Đang xử lý' if busy else ' · Tự tiếp tục khi Studio rảnh' if s.get('enabled') and pending else ' · Đã dừng')+wait)
        self.progress.setRange(0,max(1,len(rows)));self.progress.setValue(good+manual);self.progress.setFormat('%v / %m repo có nội dung hợp lệ')
        self.table.blockSignals(True);self.table.setRowCount(len(rows))
        for i,x in enumerate(rows):
            values=[x['repo'],x['status'],str(sum(n.lower().endswith('.md') for n in x.get('files',{}))),x.get('license') or '—',(x.get('commit') or x.get('claimed_commit') or '')[:12] or '—',x.get('last_sync_status') or x.get('last_sync_reason') or '—']
            for j,value in enumerate(values):self.table.setItem(i,j,QTableWidgetItem(str(value)))
        if selected>=0 and selected<len(rows):self.table.selectRow(selected)
        self.table.blockSignals(False);self.show_detail()
        for i,b in enumerate(self.buttons):b.setEnabled((busy or s.get('enabled',False)) if i==2 else not busy)
    def show_detail(self):
        i=self.table.currentRow()
        if not 0<=i<len(self.rows):return
        x=self.rows[i];parts=[x['repo'],'Trạng thái cache: '+x['status'],'Nguồn: '+str(x.get('source_url','')),'Nhóm: '+', '.join(x.get('roles',[])),'Giấy phép: '+str(x.get('license','—')),'Commit xác minh: '+str(x.get('commit') or '—'),'Commit do ZIP tự khai: '+str(x.get('claimed_commit') or '—'),'Phương thức: '+str(x.get('method') or 'Cache P3.2.3'),'Bản nhập cục bộ riêng: '+('Có (chọn bản hợp lệ theo độ phủ, ưu tiên bản gốc khi ngang nhau)' if x.get('manual_available') else '—'),'Tải: '+str(x.get('retrieved_at','—')),'Lần kiểm tra: '+str(x.get('last_checked','—')),'Lỗi gần nhất: '+str(x.get('last_sync_reason') or x.get('reason') or '—'),'Thử lại: '+local_time(x.get('retry_at')),'Tài liệu thiếu / không được chọn: '+', '.join(x.get('missing_paths',[])),'Phạm vi kho: '+('Đã nhập Markdown đủ điều kiện trong lần tải' if x.get('library_schema')==lib.LIBRARY_SCHEMA else 'Cache cũ / chưa xác nhận đầy đủ'),'Tài liệu và SHA-256:']
        parts.extend(n+' · '+h for n,h in x.get('files',{}).items());self.detail.setPlainText('\n'.join(parts))
    def start(self,refresh):
        if refresh and QMessageBox.question(self,'Kiểm tra phiên bản','Kiểm tra lại repository đã tải, giữ cache cũ nếu lỗi?')!=QMessageBox.Yes:return
        lib.start(self.cache,refresh,expand=True);self.st.skill_resume_tick();self.refresh()
    def pause(self):
        if getattr(self.st,'github_sync_busy',False):self.st.skill_stop.set()
        else:lib.pause(self.cache)
        self.refresh()
    def add(self):
        url,ok=QInputDialog.getText(self,'Thêm nguồn Skill','URL GitHub công khai hoặc owner/repo')
        if not ok:return
        group,ok=QInputDialog.getItem(self,'Phạm vi sử dụng','Chọn nhóm Skill',list(GROUPS),0,False)
        if not ok:return
        repo=lib.add_repo(self.cache,url,GROUPS[group]);lib.enqueue(self.cache,repo);self.st.skill_resume_tick();self.refresh()
    def local(self,folder):
        if folder:
            path=QFileDialog.getExistingDirectory(self,'Chọn thư mục repository đã tải');paths=[path] if path else []
        else:paths,_=QFileDialog.getOpenFileNames(self,'Chọn một hoặc nhiều ZIP Skill','','ZIP (*.zip)')
        if not paths:return
        repos=[x['repo'] for x in lib.items(self.cache)];jobs=[]
        for path in paths:
            name=Path(path).stem.casefold();guess=next((i for i,r in enumerate(repos) if name==r.split('/')[1].casefold() or name.startswith(r.split('/')[1].casefold()+'-')),0)
            repo,ok=QInputDialog.getItem(self,'Xác nhận nguồn cục bộ',Path(path).name+' — chọn repository; thêm link trước nếu chưa có',repos,guess,False)
            if ok:jobs.append((repo,path))
        if not jobs:return
        def work(report):
            results=[]
            for i,(repo,path) in enumerate(jobs):
                if self.st.skill_stop.is_set():break
                report('Nhập Skill cục bộ',i,len(jobs),repo)
                try:meta=lib.import_local(self.cache,repo,path);results.append(repo+' · USER_SUPPLIED · '+str(len(meta['files']))+' file')
                except (OSError,ValueError,KeyError,RuntimeError,lib.zipfile.BadZipFile) as e:results.append(repo+' · '+str(e)[:180])
            return results
        self.st.github_sync_busy=True;self.st.skill_stop=threading.Event()
        def done(rows):self.st.github_sync_busy=False;self.refresh();self.st.info('\n'.join(rows))
        def fail(e):self.st.github_sync_busy=False;self.refresh();self.st.error(e)
        try:self.st.tracked_worker('GITHUB_DOCS','Nhập Skill cục bộ','github',work,done,fail)
        except BaseException:self.st.github_sync_busy=False;raise
    def preview(self):
        if getattr(self.st,'github_sync_busy',False):raise ValueError('Chờ tải Skill xong')
        from .hf16_skill_pro import capsule
        import json
        task,ok=QInputDialog.getItem(self,'Nhiệm vụ GPT','Chọn nghiệp vụ', ['SCREENPLAY','SCRIPT_DOCTOR','MASTER_QC','SHOT_BREAKDOWN','SHOT_DIRECTION','REVIEW_SHOTS','EDIT_DECISION','MUSIC_SPOTTING','FACT_AUDIT'],0,False)
        if not ok:return
        text,ok=QInputDialog.getMultiLineText(self,'Ngữ cảnh','Mô tả công việc cần thực hiện (không gọi GPT)')
        if not ok:return
        self.st.github_sync_busy=True;self.st.skill_stop=threading.Event()
        def work(report):
            report('Skill Intelligence',0,1,task)
            return capsule(task,self.cache.parent,context={'user_note':text})
        def done(cap):
            self.st.github_sync_busy=False
            dlg=QDialog(self);dlg.resize(1050,720);dlg.setWindowTitle('Skill Capsule · '+task);layout=QVBoxLayout(dlg)
            stats=cap.get('retrieval',{});layout.addWidget(QLabel(f"{stats.get('indexed_documents',0)} tài liệu đã xét · {stats.get('selected_sections',0)} đoạn gốc được chọn · {cap.get('text_bytes',0):,} byte / {cap.get('text_budget_bytes',0):,} byte"))
            table=QTableWidget(len(cap['references']),4);table.setHorizontalHeaderLabels(['Nguồn / tài liệu','Phạm vi','Điểm liên quan','Byte']);table.horizontalHeader().setSectionResizeMode(0,QHeaderView.Stretch);table.setSelectionBehavior(QAbstractItemView.SelectRows);table.setEditTriggers(QAbstractItemView.NoEditTriggers);layout.addWidget(table,2)
            pane=QPlainTextEdit();pane.setReadOnly(True);layout.addWidget(pane,3)
            for i,ref in enumerate(cap['references']):
                for j,val in enumerate((ref.get('id',''),str(ref.get('char_range','Toàn bộ mục')),str(ref.get('retrieval_score','Rule Kit')),str(len(ref['text'].encode())))):table.setItem(i,j,QTableWidgetItem(val))
            def detail(i,*_):
                if 0<=i<len(cap['references']):pane.setPlainText(cap['references'][i]['text'])
            table.currentCellChanged.connect(detail)
            if cap['references']:table.selectRow(0);detail(0)
            b=QPushButton('Xem JSON / bằng chứng kỹ thuật');b.clicked.connect(lambda:pane.setPlainText(json.dumps(cap,ensure_ascii=False,indent=2)));layout.addWidget(b);dlg.exec();self.refresh()
        def fail(e):self.st.github_sync_busy=False;self.st.error(e)
        try:self.st.tracked_worker('SKILL_PREVIEW','Xem Skill Capsule','github',work,done,fail)
        except BaseException:self.st.github_sync_busy=False;raise
    def feedback(self):
        from .skill_intelligence import record_feedback
        import re
        pid=getattr(self.st,'pid',None);choices={}
        if isinstance(pid,str) and re.fullmatch(r'[A-Za-z0-9_-]{1,120}',pid):
            roots=[self.cache.parent/'hf16'/pid/'gpt',self.cache.parent/'hf15'/pid,self.cache.parent/'gpt2api_link'/pid]
            paths=sorted((p for root in roots if root.is_dir() for p in root.rglob('hf15_*.json') if p.is_file() and not p.is_symlink()),key=lambda p:p.stat().st_mtime,reverse=True)[:120]
            for path in paths:
                if path.stat().st_size>8*1024*1024:continue
                row=lib.read(path,{});res=row.get('result',{});cap=row.get('skill_capsule',{})
                if res.get('state')=='COMPLETED' and res.get('project')==pid and row.get('skill_delivery',{}).get('present_in_outbound_prompt') and cap.get('references'):
                    choices[str(cap.get('task'))+' · '+str(res.get('id'))]=path
            for path in (self.cache.parent/'hf16'/pid/'collaboration').glob('MUSE_*.json'):
                if path.is_symlink() or path.stat().st_size>8*1024*1024:continue
                row=lib.read(path,{})
                if row.get('state')=='COMPLETED' and row.get('project_id')==pid and row.get('skill_delivery',{}).get('present_in_outbound_prompt'):
                    choices['Muse tham vấn · '+path.stem[5:21]]=path
        if choices:
            choice,ok=QInputDialog.getItem(self,'Job GPT / Muse của dự án','Chọn Job đã hoàn thành',list(choices)+['Chọn file khác…'],0,False)
            if not ok:return
            p=choices.get(choice)
        else:p=None
        if p is None:
            path,_=QFileDialog.getOpenFileName(self,'Chọn bản ghi Job GPT / Muse đã hoàn thành',str(self.cache.parent),'JSON (*.json)')
            if not path:return
            p=Path(path)
        if p.stat().st_size>8*1024*1024:raise ValueError('Bản ghi Job vượt giới hạn')
        rec=lib.read(p,{})
        refs=[x['id'] for x in rec.get('skill_capsule',{}).get('references',[]) if x.get('source') and x.get('path','').lower().endswith('.md')]
        if not refs:raise ValueError('Không có Skill đã gửi trong Job này')
        ref,ok=QInputDialog.getItem(self,'Đánh giá Skill','Chọn đúng tài liệu đã áp dụng',refs,0,False)
        if not ok:return
        labels={'Có ích':'HELPFUL','Không có ích':'NOT_HELPFUL','Chưa đủ căn cứ':'UNCERTAIN'}
        label,ok=QInputDialog.getItem(self,'Kết quả đánh giá','Nhận xét cá nhân, không phải chứng minh quan hệ nhân quả',list(labels),0,False)
        if not ok:return
        note,ok=QInputDialog.getMultiLineText(self,'Bằng chứng / nhận xét','Nêu kết quả thực tế hoặc lý do đánh giá')
        if ok:
            record_feedback(self.cache,rec,ref,labels[label],note);self.st.info('Đã lưu phản hồi. Chỉ điều chỉnh ưu tiên khi có đủ đánh giá độc lập; không tự kết luận QC.')
