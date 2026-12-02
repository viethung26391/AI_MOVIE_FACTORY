"""HF14 real project review and production flow, using existing store (read-only views)."""
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLabel,QComboBox,QPlainTextEdit,QPushButton,QTreeWidget,QTreeWidgetItem,QTabWidget,QSplitter,QTextBrowser,QDialog,QCheckBox,QScrollArea,QDialogButtonBox,QFileDialog
from . import hf14_policy as policy,pro_master,native,asset_reuse
from .hf12_ui import label,button
from . import hf16_screenplay_review as review

class Screenplay(QWidget):
    def __init__(self,st):
        super().__init__();self.st=st;self.key=None;self.current=None
        v=QVBoxLayout(self);v.addWidget(label('SCREENPLAY STUDIO · Đọc và nghiệm thu kịch bản','hf13Title'))
        self.status=label('Chưa chọn kịch bản');v.addWidget(self.status)
        self.versions=QComboBox();v.addWidget(self.versions);self.versions.currentIndexChanged.connect(self.load)
        self.views=QTabWidget();v.addWidget(self.views,4)
        split=QSplitter(Qt.Horizontal);self.tree=QTreeWidget();self.tree.setHeaderLabels(['Cảnh / Shot','Thoại']);self.tree.setMinimumWidth(210);self.tree.setColumnWidth(0,240);split.addWidget(self.tree)
        self.detail=QTextBrowser();self.detail.setOpenLinks(False);self.detail.setOpenExternalLinks(False);split.addWidget(self.detail);split.setStretchFactor(0,1);split.setStretchFactor(1,3);split.setSizes([320,850]);self.views.addTab(split,'Theo cảnh / Shot')
        self.doc=QPlainTextEdit();self.doc.setReadOnly(True);self.views.addTab(self.doc,'Kịch bản gốc')
        self.doctor_view=QTextBrowser();self.doctor_view.setOpenLinks(False);self.doctor_view.setOpenExternalLinks(False);self.views.addTab(self.doctor_view,'Script Doctor');self.revision_view=QPlainTextEdit();self.revision_view.setReadOnly(True);self.views.addTab(self.revision_view,'Bản sửa · Diff');self.candidate_path=None;self.doctor_report=None
        self.tree.currentItemChanged.connect(self.select_shot);self.snapshot=None;self.shot_rows={};self.names={}
        self.note=QPlainTextEdit();self.note.setPlaceholderText('Yêu cầu sửa kịch bản bằng tiếng Việt. HF14 chuẩn bị ghi chú cho lần gửi GPT có xác nhận; chưa tự gọi GPT sửa.');self.note.setMaximumHeight(100);v.addWidget(self.note)
        h=QHBoxLayout();v.addLayout(h);button(h,'SCRIPT DOCTOR · nhận xét',lambda:self.st.safe(self.st.gpt_panel.script_doctor));button(h,'Đánh giá V8.6 + nguồn',lambda:self.st.safe(lambda:self.st.gpt_panel.script_doctor(True)));button(h,'Chọn góp ý & tạo bản sửa',self.prepare_revision);button(h,'Áp dụng bản sửa',self.apply_revision);button(h,'Quay lại bản trước',self.rollback_revision);h2=QHBoxLayout();v.addLayout(h2);button(h2,'Đọc bản thảo CP07 đã lưu',lambda:self.st.safe(self.read_saved_cp07));button(h2,'Sửa Fact cục bộ',self.repair_facts);button(h2,'Phụ đề thành phẩm',self.release_subtitles);self.approve=button(h2,'DUYỆT KỊCH BẢN HIỆN TẠI',self.approve_script,True)
    def refresh(self,force=False):
        pid=self.st.pid;rows=self.st.store.proposals(pid) if pid else [];key=(pid,tuple((r['id'],r['status']) for r in rows))
        if key==self.key and not force:
            self.approve.setEnabled(bool(self.current and self.current[2]=='APPLIED' and not self.st.r8_busy() and not self.st.workers and not policy.script_approval(self.st.store,pid)));return
        previous=self.versions.currentData() if self.key and self.key[0]==pid else None;self.key=key;self.versions.blockSignals(True);self.versions.clear()
        for r in rows:self.versions.addItem(r['created_at']+' · '+r['status']+' · '+r['id'],r['id'])
        idx=self.versions.findData(previous) if previous and not force else -1
        if idx<0:idx=next((i for i,r in enumerate(rows) if r['status']=='APPLIED'),0)
        self.versions.setCurrentIndex(idx if rows else -1);self.versions.blockSignals(False);self.load()
    def _save_revision_note(self):
        ident=getattr(self,'_revision_note_identity',None)
        if ident:
            from .hf16_fix01 import save_note
            save_note(self.st.store.path.parent,*ident,self.note.toPlainText(),kind='revision')
    def load(self,*_):
        self._save_revision_note();self._revision_note_identity=None;self.note.clear()
        self.current=None;self.snapshot=None;self.doctor_report=None;self.candidate_path=None;self.revision_view.clear();self.doc.clear();self.tree.clear();self.detail.clear();self.doctor_view.setPlainText('Chưa có báo cáo Script Doctor cho phiên bản này.');self.shot_rows={};self.names={};self.approve.setEnabled(False);pid=self.st.pid;prop=self.versions.currentData()
        if not pid or not prop:self.status.setText('Chưa có kịch bản đã nhập. Gửi GPT hoặc nhập ZIP hợp lệ.');return
        try:
            content,digest,state=policy.screenplay(self.st.store,pid,prop);self.current=(prop,digest,state);self.doc.setPlainText(content)
            approved=policy.script_approval(self.st.store,pid) and next((r['id'] for r in self.st.store.proposals(pid) if r['status']=='APPLIED'),None)==prop
            from .cp07_ufs_auto import script_ready
            machine_ready=not approved and script_ready(self.st.store,pid)
            self.status.setText(('ĐÃ DUYỆT' if approved else 'AUTO · AI/Validator đã kiểm định, chưa duyệt người dùng' if machine_ready else 'CHƯA DUYỆT')+' · '+state+' · Đọc duyệt nguyên văn + bản dịch có sẵn · Phụ đề xuất phim: '+self.st.store.project(pid)['subtitles']+'.'+(' · Phụ đề đang lưu VI; yêu cầu thành phẩm EN, bản đọc VI. Chưa tự đổi.' if pid=='MOV_4AF69AA540' and self.st.store.project(pid)['subtitles']=='VI' else ''));self.approve.setEnabled(state=='APPLIED' and not approved and not self.st.r8_busy() and not self.st.workers)
            self.snapshot=review.snapshot(self.st.store,pid,prop);plan=self.snapshot['plan'];
            from .hf16_fix01 import read_note
            self._revision_note_identity=(pid,self.snapshot['identity']['current_revision']);self.note.setPlainText(read_note(self.st.store.path.parent,*self._revision_note_identity,kind='revision'));
            self.names={x['key']:x.get('name',x['key']) for x in plan.get('characters',[])}
            first=None
            for i,(scene,shots) in enumerate(review.sections(plan),1):
                item=QTreeWidgetItem(self.tree,[scene.get('title') or scene['key'],str(len(shots))+' Shot']);item.setData(0,Qt.UserRole,('scene',i));self.shot_rows[('scene',i)]=(scene,None,[])
                for j,(shot,lines) in enumerate(shots,1):
                    key=('shot',i,j);child=QTreeWidgetItem(item,[shot['key']+' · '+str(shot.get('estimated_seconds','—'))+'s',str(len(lines))]);child.setData(0,Qt.UserRole,key);self.shot_rows[key]=(scene,shot,lines)
                    if first is None:first=child
            self.tree.expandAll()
            if first:self.tree.setCurrentItem(first)
            else:self.detail.setPlainText('Bản này chưa có Shot có cấu trúc. Xem Kịch bản gốc.')
            path=review.v86_report_path(self.st.store.path.parent,self.snapshot)
            if not path.is_file():path=review.report_path(self.st.store.path.parent,self.snapshot)
            if path.is_file():
                r=review.link.load(path)
                if r.get('snapshot_sha256')==review.digest(self.snapshot):self.doctor_report=r;self.doctor_view.setHtml(review.report_html(r))
            candidates=self.st.store.path.parent/'hf16'/pid/'revisions'
            for f in sorted(candidates.glob('*/candidate.json'),key=lambda x:x.stat().st_mtime,reverse=True):
                try:
                    r=review.link.load(f)
                    if r.get('parent_sha256')==review.digest(self.snapshot):self.show_candidate(f,r,select=False);break
                except (ValueError,OSError):continue
        except (OSError,ValueError,KeyError,TypeError) as e:self.detail.setPlainText('Không hiển thị được cấu trúc Shot: '+str(e)+' · Xem Kịch bản gốc.');self.status.setText(str(e))
    def read_saved_cp07(self):
        pid=self.st.require_pid()
        if self.st.store.proposals(pid):
            raise ValueError('Dự án đã có proposal; chọn phiên bản đã nhập để đọc.')
        from .cp07_saved_draft_review import preview,render
        result=preview(self.st.store.path.parent,pid,self.st.store.project(pid)['revision'])
        self.current=None;self.snapshot=None;self.approve.setEnabled(False)
        self.doc.setPlainText(render(result));self.views.setCurrentWidget(self.doc)
        self.status.setText('CP07 · BẢN THẢO CHƯA DUYỆT · Gói sản xuất REFUSED · Không gửi lại')
    def select_shot(self,item,*_):
        if not item:return
        key=item.data(0,Qt.UserRole)
        if isinstance(key,list):key=tuple(key)
        if key not in self.shot_rows:return
        scene,shot,lines=self.shot_rows[key]
        if shot:self.detail.setHtml(review.shot_html(scene,shot,lines,self.names))
        else:
            from .hf16_dynamic import budget
            b=budget(self.snapshot['plan']);part=b['parts'].get(scene['key'],{});self.detail.setHtml('<h2>'+review.html_text(scene.get('title',scene['key']))+'</h2><p>Nguồn / giữ / dự phòng dự kiến (ms): '+review.html_text(part)+'</p><p>'+review.html_text(scene.get('script',''))+'</p>')
    def show_doctor(self,r):
        same=self.snapshot and r.get('snapshot_sha256')==review.digest(self.snapshot)
        if same:self.doctor_report=r
        self.doctor_view.setHtml(('' if same else '<p>Báo cáo cho snapshot khác / bản nháp chưa nhập; không phải kịch bản đang hiển thị.</p>')+review.report_html(r));self.views.setCurrentWidget(self.doctor_view)
    def show_candidate(self,path,r,select=True):
        if not self.snapshot or r.get('parent_sha256')!=review.digest(self.snapshot):return
        self.candidate_path=Path(path);self.revision_view.setPlainText('BẢN SỬA RIÊNG — CHƯA DUYỆT\nFact Audit: '+r['audit']['state']+'\nPhạm vi: '+', '.join(r['scope_scenes'])+'\n'+r['diff'])
        if select:self.views.setCurrentWidget(self.revision_view)
    def prepare_revision(self):
        def act():
            from . import hf16_revision as rev
            self.st.gpt_panel.ready()
            if not self.snapshot or not self.doctor_report:raise ValueError('Chọn kịch bản và mở báo cáo Script Doctor đúng snapshot')
            rev.ensure_available(self.st.store,self.snapshot)
            dialog=QDialog(self);dialog.setWindowTitle('Chọn góp ý cần sửa — phạm vi toàn cảnh chứa góp ý');dialog.resize(900,580);v=QVBoxLayout(dialog);scroll=QScrollArea();scroll.setWidgetResizable(True);body=QWidget();rows=QVBoxLayout(body);checks=[]
            for i,f in enumerate(self.doctor_report['review']['findings']):
                c=QCheckBox(str(i+1)+'. '+f['severity']+' · '+f['scene_key']+' / '+(f.get('shot_key') or 'toàn cảnh'));rows.addWidget(c);checks.append(c);l=QLabel(f['reason_vi']+'\n'+f['suggestion_en']);l.setWordWrap(True);rows.addWidget(l)
            scroll.setWidget(body);v.addWidget(scroll);buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel);buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);v.addWidget(buttons)
            if not dialog.exec():return
            ids=[i for i,c in enumerate(checks) if c.isChecked()]
            if not ids:raise ValueError('Chưa chọn góp ý')
            from .cp07_studio_candidate import owner_path,read_owner
            pid=self.st.require_pid();candidate=owner_path(self.st.store.path.parent,pid).exists()
            if candidate:
                level=read_owner(self.st.store.path.parent,pid)['policy']['creativity']
                message='CP07 · '+level+' · Tạo bản sửa riêng qua AI đã chọn; Muse tham vấn Scene nếu PRO/MAX, Fact Audit nếu có nguồn; chỉ áp dụng sau khi đọc và xác minh, chưa render.'
            else:message='Tạo bản sửa riêng từ các cảnh được chọn? Chế độ '+self.st.gpt_panel.cinema_mode.currentText()+' · tham vấn và kiểm định theo cấu hình hiện có. Không áp dụng hoặc render.'
            if not self.st.confirm(message):return
            self._save_revision_note();self.st.gpt_panel.revise_screenplay(self.snapshot,self.doctor_report,ids,self.note.toPlainText().strip())
        self.st.safe(act)
    def release_subtitles(self):
        def act():
            from .hf16_revision import ensure_available,set_release_subtitles
            self.st.gpt_panel.ready()
            if not self.snapshot:raise ValueError('Chọn kịch bản đã nhập')
            pid=ensure_available(self.st.store,self.snapshot)
            d=QDialog(self);d.setWindowTitle('Phụ đề thành phẩm (không đổi bản dịch đọc duyệt)');v=QVBoxLayout(d);choice=QComboBox()
            from .project_options import SUBTITLE_OPTIONS
            for title,code in SUBTITLE_OPTIONS:choice.addItem(title,code)
            choice.setCurrentIndex(choice.findData(self.st.store.project(pid)['subtitles']));v.addWidget(choice);v.addWidget(QLabel('Đổi cấu hình sẽ tăng revision. Nếu có candidate chưa áp dụng, hãy áp dụng trước hoặc giữ cấu hình cũ.'))
            buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel);buttons.accepted.connect(d.accept);buttons.rejected.connect(d.reject);v.addWidget(buttons)
            if d.exec() and choice.currentData()!=self.st.store.project(pid)['subtitles'] and self.st.confirm('Đổi phụ đề xuất phim, giữ nguyên lời thoại và bản dịch đọc duyệt? Candidate cũ sẽ không còn đúng revision.'):
                set_release_subtitles(self.st.store,self.snapshot,choice.currentData());self.refresh(force=True)
        self.st.safe(act)
    def repair_facts(self):
        def act():
            self.st.gpt_panel.ready()
            if not self.candidate_path:raise ValueError('Chưa có bản sửa để sửa Fact')
            if not self.st.confirm('Sửa đúng lỗi Fact Audit của bản sửa đang xem? Tối đa một Job sửa và một Job audit lại; không nghiên cứu lại, không viết lại toàn bộ, không áp dụng.') :return
            self.st.gpt_panel.repair_revision_facts(self.candidate_path)
        self.st.safe(act)
    def apply_revision(self):
        def act():
            from . import hf16_revision as rev
            self.st.gpt_panel.ready()
            if not self.candidate_path:raise ValueError('Chưa có bản sửa đã kiểm định để đọc diff')
            if not self.st.confirm('Áp dụng bản sửa đã đọc vào dự án chưa duyệt/chưa sản xuất? Tạo proposal lịch sử mới, giữ ID Scene/Shot, không duyệt hoặc chạy Muse.'):return
            from filelock import FileLock
            pid=self.st.require_pid();rt=self.st.gpt_panel.cp07_sessions.get(pid)
            with FileLock(str(self.st.store.path.parent/'r8_production.lock'),timeout=0):
                prop=rev.apply(self.st.store,self.candidate_path,runtime=rt)
            self.refresh(force=True);self.st.info('Đã áp dụng bản sửa '+prop+' · chưa duyệt')
        self.st.safe(act)
    def rollback_revision(self):
        def act():
            from . import hf16_revision as rev
            self.st.gpt_panel.ready()
            if not self.current:raise ValueError('Chọn bản sửa hiện tại')
            if not self.st.confirm('Khôi phục nội dung bản trước thành revision mới? Chỉ khi chưa duyệt/chưa sản xuất và chưa thay đổi kể từ lúc áp dụng.'):return
            from filelock import FileLock
            pid=self.st.require_pid();rt=self.st.gpt_panel.cp07_sessions.get(pid)
            with FileLock(str(self.st.store.path.parent/'r8_production.lock'),timeout=0):
                prop=rev.rollback(self.st.store,pid,self.current[0],runtime=rt)
            self.refresh(force=True);self.st.info('Đã khôi phục thành '+prop+' · chưa duyệt')
        self.st.safe(act)
    def approve_script(self):
        def act():
            pid=self.st.require_pid()
            if self.st.r8_busy() or self.st.workers:raise ValueError('Đang có tác vụ')
            rows=[r for r in self.st.store.proposals(pid) if r['status']=='APPLIED']
            if not self.current or not rows or rows[0]['id']!=self.current[0]:raise ValueError('Chỉ duyệt kịch bản đang áp dụng mới nhất')
            _,digest,_=policy.screenplay(self.st.store,pid,rows[0]['id'])
            if digest!=self.current[1]:raise ValueError('Nội dung đã đổi; nạp lại để đọc')
            if not self.st.confirm('Bạn đã đọc và chấp thuận kịch bản hiện tại? Nếu đã cho phép tự động, Tool sẽ tạo Master sau bước này.'):return
            root=self.st.store.path.parent/'hf14'/pid;pending=policy.read(root/'script_pending.json')
            policy.write(root/'script_review.json',{'proposal':rows[0]['id'],'sha256':digest})
            if pending.get('auto_after_review') and pro_master.gpt_ready(self.st.store,pid):self.st.r8.set_auto(pid,'master')
            self.load();self.st.info('Đã duyệt kịch bản. Xem Master Studio để theo dõi tiến độ.')
        self.st.safe(act)

class Flow(QWidget):
    def __init__(self,st):
        super().__init__();self.st=st;self.key=None
        v=QVBoxLayout(self);v.addWidget(label('MOVIE PRODUCTION FLOW','hf13Title'));self.summary=label('Chưa có dự án');v.addWidget(self.summary)
        self.tree=QTreeWidget();self.tree.setHeaderLabels(['Công đoạn / tài nguyên','Trạng thái xác minh']);self.tree.setColumnWidth(0,440);v.addWidget(self.tree,1)
        self.tree.itemDoubleClicked.connect(self.open_stage);v.addWidget(label('Bấm đúp công đoạn để mở màn hình tương ứng · Không gọi AI từ sơ đồ.'))
    def open_stage(self,item,*_):
        go=item.data(0,Qt.UserRole)
        if go is not None and hasattr(self.st,'hf12_shell'):
            self.st.hf12_shell.go(go)
            if go==0:self.st.workspace_groups[0].setCurrentIndex(2)
    def refresh(self):
        st=self.st;pid=st.pid;ws=st.r8
        if not pid:self.key=None;self.tree.clear();self.summary.setText('Chưa có dự án');return
        p=st.store.project(pid);sc=st.store.scenes(pid);sh=st.store.shots(pid);jobs=st.store.jobs(pid);slots=native.rows(st.store,pid)
        from .production_control import identity
        from .cp07_scene_pool import dispatch_view
        from .hf16_shot_scope import history_states
        from .r8_engine import read_json,checkpoint
        approval=policy.script_approval(st.store,pid)
        state=read_json(checkpoint(st.store.path.parent,pid))
        if state.get('project_id')!=pid:state={}
        dispatch=dispatch_view(sc,sh,slots,jobs)
        directions=history_states(st.store.path.parent,pid)
        who={j['id']:identity(st.store,j['id'])['profile_label'] for j in jobs}
        k=(pid,p['revision'],tuple((s['slot_id'],s['selected_asset_id']) for s in slots),tuple((j['id'],j['status'],who[j['id']]) for j in jobs),tuple((s['id'],s['status']) for s in sh),ws.master_msg.text(),ws.production_msg.text(),approval,getattr(ws,'_films',None),getattr(ws,'_final_signature',None),directions,state.get('updated_at'))
        if self.key==k:return
        self.key=k;self.tree.clear();self.summary.setText(p['title']+' · '+str(p['target_sec'])+' giây/tập · '+ws.production_msg.text())
        def stage(name,state,go):
            t=QTreeWidgetItem(self.tree,[name,state]);t.setData(0,Qt.UserRole,go);return t
        stage('01 · Ý tưởng','Đã tạo dự án',0)
        stage('02 · Kịch bản',('Đã duyệt nội dung' if approval else 'Đã có cấu trúc; chưa duyệt HF14') if sc else 'Chưa có',0)
        masters=[s for s in slots if asset_reuse.is_master(s) or pro_master.is_sheet(s)]
        t=stage('03 · Master',f'{sum(bool(s["selected_asset_id"]) for s in masters)}/{len(masters)} đã khóa · không phải QC nghệ thuật',1)
        by_target={}
        for j in jobs:by_target.setdefault(j['shot_id'],[]).append(j)
        def job_status(target):
            group=by_target.get(target,[])
            if not group:return 'Chờ'
            from .r8_engine import ACTIVE
            active=[j for j in group if j['status'].lower() in ACTIVE]
            visible=active if active else group[:1]
            return ' | '.join(j['status']+' · '+who[j['id']] for j in visible[:3])
        for s in masters:
            o=asset_reuse.owner(st.store,pid,s['owner_type'],s['owner_id']);name=o['name'] if o else s['owner_id'];q='Đã khóa' if s['selected_asset_id'] else job_status(s['slot_id'])
            QTreeWidgetItem(t,[name+' / '+pro_master.LABELS.get(s['role'],s['role']),q])
        others=[s for s in slots if not asset_reuse.is_master(s) and not pro_master.is_sheet(s)]
        stage('04 · Storyboard / Keyframe',f'{sum(bool(s["selected_asset_id"]) for s in others)}/{len(others)} slot đã chọn',2)
        t=stage('05 · Sản xuất video / QC',f'{sum(s["status"]=="QC_PASS" for s in sh)}/{len(sh)} Shot QC kỹ thuật',2)
        from collections import defaultdict
        by_ep=defaultdict(list);by_scene=defaultdict(list)
        for scene in sc:by_ep[scene['episode_id']].append(scene)
        for shot in sh:by_scene[shot['scene_id']].append(shot)
        slots_by_shot=defaultdict(list)
        for slot in others:
            if slot['owner_type']=='keyframe':slots_by_shot[slot['owner_id']].append(slot)
        stats={r['scene_id']:r for r in dispatch['scenes']}
        for ep,scenes in by_ep.items():
            e=QTreeWidgetItem(t,[ep,'Scene: '+str(len(scenes))])
            for scene in scenes:
                d=stats[scene['id']]
                r=QTreeWidgetItem(e,[scene['id']+' · '+scene['title'],f"QC {d['qc_pass']}/{d['shots']} · video chờ/đang xử lý {d['video_active']} · chưa rõ {d['unknown_video']} · ảnh đang chờ {d['image_active']}"])
                for shot in by_scene[scene['id']]:
                    sid=shot['id'];q=' · Direction lịch sử: '+directions.get(sid,'CHƯA GHI NHẬN')
                    sr=QTreeWidgetItem(r,[sid,shot['status']+q+' · '+job_status(sid)])
                    for slot in slots_by_shot.get(sid,[]):
                        QTreeWidgetItem(sr,[slot['role']+' · '+slot['slot_id'],'Đã chọn' if slot['selected_asset_id'] else job_status(slot['slot_id'])])
        stage('06 · Cinema Editor','Script-first · QC/EDL theo bằng chứng',7)
        stage('07 · Music & Audio','Xem bản phối và NOTE đã ghi nhận; không suy ra quyền phát hành',7)
        t=stage('08 · Final Review',f'{len(getattr(ws,"_films",[]) or [])} phim registry cũ · {len(getattr(ws,"_preview_rows",{}))} CP07 bản xem nội bộ',3)
        for ep,row in getattr(ws,'_preview_rows',{}).items():
            QTreeWidgetItem(t,[ep+' · MP4 CP07','Có NOTE · kiểm định khi mở' if row['has_notes'] else 'Ứng viên · kiểm định khi mở'])
        self.tree.expandToDepth(0)

def open_drafts(st):
    from PySide6.QtWidgets import QDialog
    from .hf13_ui import Player
    from .media import file_sha256
    pid=st.require_pid();item=st.r8.final_list.currentItem();ep=item.data(Qt.UserRole) if item else None
    if not ep:raise ValueError('Chọn tập phim trước')
    rows=policy.draft_versions(st.store.path.parent,pid,ep)
    if not rows:raise ValueError('Chưa có bản dựng nháp được lưu')
    dlg=QDialog(st);dlg.setWindowTitle('PHIÊN BẢN HẬU KỲ · chỉ xem, không duyệt thay phim gốc');dlg.resize(1000,700);v=QVBoxLayout(dlg);choices=QComboBox();v.addWidget(choices);info=label('Chọn bản dựng');v.addWidget(info);player=Player();v.addWidget(player,1)
    for r in rows:choices.addItem(r['label']+' · '+str(r['duration_ms'])+' ms',r)
    def load():
        r=choices.currentData();player.pause();player.load('')
        if not r:return
        try:
            if file_sha256(r['path'])!=r['sha256']:raise ValueError('Hash bản dựng không khớp')
            info.setText('BẢN NHÁP · '+('Revision cũ · ' if st.store.project(pid)['revision']!=r['revision'] else '')+r['label']);player.load(r['path'])
        except (OSError,ValueError) as ex:info.setText(str(ex))
    button(v,'Nạp bản nháp đã chọn',load,True);button(v,'Đóng',dlg.accept);dlg.finished.connect(lambda *_:player.pause());dlg.exec()
