"""Simple R8 workspace. Only explicit Create actions authorize paid work."""
import threading, shutil, time
from pathlib import Path
from PySide6.QtCore import Qt,QTimer,QSize,QUrl,QThread,Signal,QObject,Slot
from PySide6.QtGui import QImageReader,QPixmap,QDesktopServices
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QComboBox,QListWidget,QListWidgetItem,QProgressBar,QSplitter,QScrollArea,QCheckBox,QInputDialog,QFileDialog,QDialog,QPlainTextEdit,QSpinBox
from . import r8_engine as eng, native, asset_reuse, pro_master, muse_pool
from .storage import Store
from .providers import MuseClient
from .canvas_actions import approve_master_image
from .canvas_direct import Plan
from .progress import clean_progress_detail
from .hf16_autonomous import RESUMABLE,WAIT_STATES
from .workspace_paths import pick_export_file

def shots_ready_for_status(store,pid):
    from .hf12_local import ready
    return ready(store,pid)

class Runner(QThread):
    changed=Signal(object);result=Signal(object);failure=Signal(str)
    def __init__(self,fn,parent):super().__init__(parent);self.fn=fn
    def run(self):
        try:self.result.emit(self.fn(self.changed.emit))
        except Exception as ex:self.failure.emit(clean_progress_detail(ex))

def button(layout,text,callback,primary=False):
    b=QPushButton(text);b.setProperty('primary',primary);b.setMinimumHeight(40 if primary else 30);b.clicked.connect(callback);layout.addWidget(b);return b

def text(layout,s=''):
    x=QLabel(s);x.setWordWrap(True);layout.addWidget(x);return x

class Workspace(QObject):
    def __init__(self,st,home,canvas):
        super().__init__(st);self.st=st;self.home=Path(home);self.canvas=canvas;self.runner=None;self.stop=None;self.snapshot={};self.last_key=None;self.last_gallery=None;self.last_preview=None;self.data_token=None;self.review_only=False;self.auto_queue={};self.active_pid='';self.auto_phase='';self.batch_ids=[]
        self.master=QWidget();mv=QVBoxLayout(self.master);text(mv,'01 · Tạo và duyệt hình ảnh nhân vật / bối cảnh. Ảnh gốc và bộ nhiều góc được dùng lại xuyên suốt phim. HF05: tự tạo trọn bộ nháp từ Prompt GPT, duyệt ảnh gốc rồi các bảng cùng phiên bản. Gói cũ giữ quy trình cũ.').setObjectName('workspaceTitle')
        self.master_scope=QComboBox();mv.addWidget(self.master_scope);button(mv,'Kho Master đạo cụ / ảnh native',lambda:self.st.safe(self.st.native_dialog))
        self.create_master=button(mv,'TẠO MASTER CÒN THIẾU',lambda:self.start('master',self.master_scope.currentData() or ''),True)
        split=QSplitter();mv.addWidget(split,1);self.owners=QListWidget();split.addWidget(self.owners)
        right=QWidget();rv=QVBoxLayout(right);split.addWidget(right);split.setSizes([330,650]);self.owner_title=text(rv,'Chọn nhân vật hoặc bối cảnh')
        self.candidates=QComboBox();rv.addWidget(self.candidates);self.preview=QLabel('Chưa có ảnh');self.preview.setAlignment(Qt.AlignCenter);self.preview.setMinimumHeight(250);self.preview.setObjectName('mediaPreview');rv.addWidget(self.preview,1)
        self.approve_master=button(rv,'DUYỆT MASTER ĐÃ CHỌN',self.approve_image,True);self.regen=button(rv,'Tạo lại ảnh chưa duyệt',self.regenerate);self.approve_all=button(rv,'DUYỆT TOÀN BỘ ẢNH NHÁP ĐANG CHỌN MỚI NHẤT',self.approve_all_master);self.regen_batch=button(rv,'Chọn nhiều Master chưa duyệt để tạo lại',self.regenerate_batch);self.master_msg=text(mv);mv.removeWidget(self.master_msg);mv.insertWidget(3,self.master_msg)
        self.owners.currentItemChanged.connect(lambda *_:self.show_owner());self.candidates.currentIndexChanged.connect(lambda *_:self.show_image());self.master_scope.currentIndexChanged.connect(lambda *_:self.refresh(True))
        self.production=QWidget();pv=QVBoxLayout(self.production);text(pv,'02 · Sản xuất phim tự động').setObjectName('workspaceTitle');row=QHBoxLayout();pv.addLayout(row);self.scope=QComboBox();row.addWidget(self.scope,1)
        self.create_film=button(row,'TẠO FULL FILM',lambda:self.start('film',self.scope.currentData() or ''),True);self.pause_btn=button(row,'Tạm dừng',self.pause);self.resume_btn=button(row,'Tiếp tục',self.resume);self.progress=QProgressBar();pv.addWidget(self.progress);quality=QHBoxLayout();pv.addLayout(quality);quality.addWidget(QLabel('Giới hạn an toàn mỗi tài nguyên (không phải mục tiêu tiết kiệm Muse)'));self.quality_attempts=QSpinBox();self.quality_attempts.setRange(1,30);self.quality_attempts.setValue(10);quality.addWidget(self.quality_attempts);self.production_msg=text(pv);self.activity_label=text(pv);self.live_run_label=text(pv,'ĐÃ DỪNG CỤC BỘ · chưa xác nhận Gateway');self.jobs_live=QListWidget();self.jobs_live.setMaximumHeight(135);pv.addWidget(self.jobs_live);direction_row=QHBoxLayout();pv.addLayout(direction_row);button(direction_row,'HF16 · Test chỉ đạo 1 Shot',self.test_direction);button(direction_row,'Xem Timeline / lỗi HF16',self.view_direction);button(pv,'AI · Chỉ đạo toàn bộ Shot (không render)',self.batch_direction);button(pv,'Xuất ZIP HF16 chi tiết (dự án hiện tại)',self.export_direction);button(pv,'Xuất ZIP kiểm tra nhanh',self.export_quick);self.legacy_media_btn=button(pv,'XỬ LÝ MEDIA JOB LỖI',self.review_legacy_media);tools=QHBoxLayout();pv.addLayout(tools);button(tools,'QC: Xem / kiểm tra lại video',self.review_qc);button(tools,'MUSE LIVE',self.muse_live);button(tools,'Mở Chrome xem tài khoản',lambda:self.st.safe(self.st.open_muse_monitor));self.batch_btn=button(tools,'Chạy song song dự án',self.start_factory);pv.addWidget(canvas,1)
        scope_row=QHBoxLayout();pv.insertLayout(2,scope_row)
        self.scene_run=button(scope_row,'SẢN XUẤT THEO SCENE',lambda:self.choose_shot_scope(True))
        self.shot_run=button(scope_row,'SẢN XUẤT SHOT ĐÃ CHỌN',lambda:self.choose_shot_scope(False),True)
        self.manage_muse_btn=button(scope_row,'QUẢN LÝ MUSE',lambda:self.st.safe(self.st.do_open_muse_dashboard))
        self.scope_summary=text(pv);pv.removeWidget(self.scope_summary);pv.insertWidget(3,self.scope_summary)
        self.final=QWidget();fv=QVBoxLayout(self.final);text(fv,'03 · Xem và duyệt phim hoàn chỉnh').setObjectName('workspaceTitle');self.final_list=QListWidget();fv.addWidget(self.final_list,1);self.final_msg=text(fv);self.burn_check=QCheckBox('Xuất thêm MP4 có phụ đề gắn sẵn (theo ngôn ngữ dự án)');fv.addWidget(self.burn_check);self.burn_check.toggled.connect(self.set_burn);self.local_btn=button(fv,'DỰNG TỪ SHOT ĐÃ QC — KHÔNG GỌI GATEWAY',lambda:self.local_assemble(self.scope.currentData() or ''),True);self.repair_btn=button(fv,'KHÔI PHỤC / XUẤT LẠI THÀNH PHẨM (không gọi Muse)',self.repair_final);r=QHBoxLayout();fv.addLayout(r);self.play_btn=button(r,'Xem phim',self.play);self.approve_film=button(r,'DUYỆT PHIM',self.approve_final,True);self.open_folder=button(r,'Mở thư mục phim',self.folder);button(fv,'Mở bộ xuất bản Skill (kiểm tra hash)',self.open_ufs_publication);self.music_btn=button(fv,'PHỐI NHẠC NỀN — XUẤT MP4 NHÁP RIÊNG',self.music_export);self.final_list.currentItemChanged.connect(lambda *_:self.show_final());button(fv,'Làm mới danh sách phim (không gọi AI)',lambda:self.st.safe(lambda:self.refresh(True)))
        self.timer=QTimer(st);self.timer.timeout.connect(self.periodic);self.timer.start(1800)
    def periodic(self):
        try:self.refresh();self.auto_tick()
        except Exception as ex:self.st.statusBar().showMessage('R8 chưa cập nhật được trạng thái: '+clean_progress_detail(ex),10000)
    def busy(self):return self.runner is not None
    def _scopes(self,pid):return [('Toàn bộ phim','')]+[(x,x) for x in dict.fromkeys(s['episode_id'] for s in self.st.store.scenes(pid))]
    def refill(self,combo,entries):
        old=combo.currentData();combo.blockSignals(True);combo.clear()
        for label,data in entries:combo.addItem(label,data)
        at=combo.findData(old);combo.setCurrentIndex(max(0,at));combo.blockSignals(False)
    def refresh(self,force=False):
        st=self.st;pid=st.pid;key=(pid,tuple(self._scopes(pid)))
        if key!=self.last_key:
            self._films=None;self._preview_rows={};self._final_signature=None;self.last_key=key;self.refill(self.scope,list(key[1]));self.refill(self.master_scope,list(key[1]));self.last_gallery=None
        from .hf16_fix01k import live_status
        self.live_run_label.setText(live_status(self.home,pid,self.busy(),bool(self.stop and self.stop.is_set())))
        from .production_control import output_options
        self.burn_check.blockSignals(True);self.burn_check.setChecked(output_options(st.store,pid)['burn'] if pid else False);self.burn_check.blockSignals(False);self.burn_check.setEnabled(bool(pid and not self.busy()))
        from .hf12_local import ready as local_ready
        self.local_btn.setEnabled(bool(pid and not self.busy() and local_ready(st.store,pid,self.scope.currentData() or '')))
        active=self.busy();state=self.snapshot if active and self.snapshot.get('project_id',self.active_pid)==pid else eng.read_json(eng.checkpoint(self.home,pid)) if pid else {}
        if state.get('status') in (WAIT_STATES|{'RUNNING'}) and not active:state=dict(state,status='PAUSED',message='Phiên trước bị gián đoạn. Bấm Tiếp tục để kiểm tra job và tiếp tục.')
        if pid and not active and state.get('mode')=='master':
            master_rows=[x for x in native.rows(st.store,pid) if asset_reuse.is_master(x) or pro_master.is_sheet(x)]
            masters=[x for x in master_rows if asset_reuse.is_master(x)];sheets=[x for x in master_rows if pro_master.is_sheet(x)]
            expected={(x['owner_type'],x['owner_id'],role) for x in masters for role in pro_master.ROLES.get(x['owner_type'],())}
            if masters and expected and expected=={(x['owner_type'],x['owner_id'],x['role']) for x in sheets} and all(x['selected_asset_id'] for x in master_rows):
                state=dict(state,message='Đã ghi nhận chọn đủ Master và bảng. Engine sẽ xác minh lại hash trước sản xuất.',errors=[])
        msg=state.get('message','Chọn dự án và phạm vi sản xuất')
        details='\n'.join(str(x) for x in state.get('errors',[])[:3]);msg+= ('\n'+details) if details else ''
        if state.get('pool_capacity') is not None:msg+=f"  |  Muse: giới hạn {state['pool_capacity']} job; tài khoản thấy được {state.get('pool_count') if state.get('pool_count') is not None else 'chưa xác minh'}"
        if state.get('budget'):msg+=f"  |  Lượt gửi Muse / giới hạn an toàn: {state.get('paid_submits',0)}/{state['budget']} (không phải số tài nguyên)"
        a=state.get('activity',{});self.activity_label.setText('Công đoạn gần nhất: '+str(a.get('stage','—'))+' · '+str(a.get('target',''))+' · '+str(a.get('profile',''))+(' · '+str(a['percent'])+'%' if a.get('percent') is not None else ''))
        if active and self.batch_ids:msg+='\n'+self.snapshot.get('message','Factory đang chạy')
        if state.get('last_qc'):msg+='\nQC lịch sử (không phải kết quả lượt đang chạy): '+str(state['last_qc'].get('shot_id',''))+' · '+str(state['last_qc'].get('decision',''))+' · '+', '.join(state['last_qc'].get('flags',[]))
        if not active and pid and shots_ready_for_status(st.store,pid):
            if state.get('status')=='BLOCKED':msg='Đủ Shot QC. Có thể dựng cục bộ hoặc kiểm tra bản phim; lỗi cũ xem trong ZIP chẩn đoán.'
        if pid and not active:
            from .hf16_ai_router import text_receipt_rows
            last=next((r for r in text_receipt_rows(self.home,pid) if r.get('task') in ('SHOT_DIRECTION','DIRECTION_FIX')),None)
            if last and last.get('semantic_state')=='REFUSED':
                msg+='\nMuse Direction gần nhất: REFUSED · Job '+last['id'][:12]+' · Xem Live Monitor/ZIP. Không tự gửi lại. Thông báo phía trên là checkpoint sản xuất cũ.'
        if not active and state.get('errors') and 'GPT FAILED' in msg and state.get('shot_ids') is None:
            msg='Checkpoint sản xuất cũ (không phải trạng thái AI hiện tại):\n'+msg
        if not active and state.get('status')=='COMPLETE' and state.get('shot_previews'):
            if 'Đã dựng preview Shot' not in msg:msg='Đã ghi nhận preview Shot. Mở Cinema Editor / Audio để kiểm tra file. Không phải phim hoàn chỉnh.\n'+msg.replace('Shot đã chọn đạt QC kỹ thuật; chưa dựng phim/chưa duyệt nghệ thuật','')
        for sid,route in state.get('scoped_post_route',{}).items():
            names={'REQUESTED':'Đang kiểm tra hậu kỳ','SMART_POST_EDL_READY':'Đã có EDL hậu kỳ (chưa duyệt nghệ thuật)','SMART_POST_NOTE':'Hậu kỳ có NOTE; chưa có EDL hợp lệ','QC_ONLY_OR_FALLBACK':'Chưa hoàn tất SMART POST; giữ bằng chứng cũ','SKIPPED_SETTINGS_OR_PERMISSION':'Bỏ qua hậu kỳ theo cài đặt/quyền gửi media'}
            msg+='\nSMART POST · '+sid+' · '+names.get(route.get('status'),str(route.get('status',''))) + ' · Hz: '+str(route.get('pitch_status','chưa đo'))
            if route.get('note'):msg+=' · '+str(route['note'])[:300]
        for episode,record in state.get('partial_previews',{}).items():
            msg+='\nPREVIEW THIẾU SHOT (không phải thành phẩm) · '+episode+' · thiếu '+', '.join(record.get('missing_shots',[]))+' · '+record.get('path','')
        for episode,record in state.get('shot_previews',{}).items():
            review=record.get('editor_review',{})
            if review:msg+='\nAI FINAL EDITOR · '+episode+' · '+str(review.get('status',''))+(' · '+str(review['reason'])[:300] if review.get('reason') else '')
        for sid,review in state.get('shot_editor_reviews',{}).items():
            msg+='\nAI FINAL EDITOR · '+sid+' · '+str(review.get('status','REVIEW_NOT_COMPLETED'))
        self.production_msg.setText(msg);self.master_msg.setText(msg if state.get('mode')=='master' else 'Chọn ảnh để duyệt. Tool sẽ chỉ tạo ảnh còn thiếu.')
        scenes=st.store.scenes(pid) if pid else [];ep=self.scope.currentData() or '';ids={s['id'] for s in scenes if not ep or s['episode_id']==ep};shots=[s for s in st.store.shots(pid) if s['scene_id'] in ids];done=sum(s['status']=='QC_PASS' for s in shots)
        if pid:
            rows=native.rows(st.store,pid);props=[s for s in rows if s['owner_type']=='prop'];jobs=st.store.jobs(pid);im=sum(j['kind']=='image' and j['status'].lower()=='downloaded' for j in jobs);vi=sum(j['kind']=='video' and j['status'].lower()=='downloaded' for j in jobs)
            self.activity_label.setText(self.activity_label.text()+f' | Slot ảnh đã chọn {sum(bool(x["selected_asset_id"]) for x in rows)}/{len(rows)} · Master đạo cụ đã khóa {sum(bool(x["selected_asset_id"]) for x in props)}/{len(props)} · Ảnh đã tải {im} · Video phiên bản đã tải {vi} · Scene Gate C {sum(bool(st.store.gates(x)["C"]) for x in scenes)}/{len(scenes)}')
        self.batch_btn.setEnabled(not active);self.approve_all.setEnabled(bool(pid and not active));self.regen_batch.setEnabled(bool(pid and not active))
        if state.get('shot_ids') is not None:
            shots=[x for x in st.store.shots(pid) if x['id'] in state['shot_ids']];done=sum(x['status']=='QC_PASS' for x in shots)
        from .hf16_shot_scope import history_states
        hs=history_states(self.home,pid) if pid else {}
        passed=sum(hs.get(x['id'])=='PASS' for x in shots);refused=sum(hs.get(x['id'])=='REFUSED' for x in shots);videos=sum(bool(x['media_path']) for x in shots)
        self.scope_summary.setText(('Phạm vi checkpoint: '+str(len(shots))+' Shot đã chọn · ' if state.get('shot_ids') is not None else 'Phạm vi phim/tập · ')+f'Direction PASS lịch sử {passed}/{len(shots)} (hash kiểm lại trước render) · REFUSED {refused} · Video gắn {videos}/{len(shots)} · Đủ điều kiện dựng {done}/{len(shots)} · Có NOTE {sum(x.get("qc_note", "").startswith("PASS_WITH_NOTE") for x in shots)}')
        self.scene_run.setEnabled(bool(pid and shots and not active));self.shot_run.setEnabled(bool(pid and shots and not active))
        self.progress.setRange(0,max(1,len(shots)));self.progress.setValue(done);self.progress.setFormat(f'{done}/{len(shots)} Shot đủ điều kiện QC/duyệt · không phải % thời gian')
        self.create_master.setEnabled(bool(pid and scenes and not active));self.create_film.setEnabled(bool(pid and scenes and not active));self.pause_btn.setEnabled(active and not self.review_only);self.resume_btn.setEnabled(not active and ((state.get('status') in RESUMABLE and state.get('mode') in ('master','film')) or (bool(pid) and self.auto_enabled(pid) and eng.read_json(self.auto_path(pid)).get('phase') not in ('done',))));self.scope.setEnabled(not active);self.master_scope.setEnabled(not active)
        if not pid:
            if self.owners.count():self.owners.clear()
            if self.final_list.count():self.final_list.clear()
            self.show_owner();self.show_final();return
        # Update gallery and film inventory only when database/scope/checkpoint changes.
        token=(pid,st.store.db.total_changes,st.store.db.execute('PRAGMA data_version').fetchone()[0],self.master_scope.currentData(),state.get('status'),state.get('updated_at'))
        if not force and token==self.data_token:
            self.update_master_buttons();self.show_final();return
        self.data_token=token
        from .production_control import identity
        lines=[]
        for j in sorted(st.store.jobs(pid),key=lambda j:j['status'].lower() not in eng.ACTIVE)[:100]:
            who=identity(st.store,j['id']);lines.append(who['profile_label']+' · '+j['shot_id']+' · '+j['kind']+' · '+j['status'])
        if lines!=getattr(self,'_job_lines',None):self._job_lines=lines;self.jobs_live.clear();self.jobs_live.addItems(lines)
        p=Plan(st.store,pid);_,_,slots=p.scope(self.master_scope.currentData() or '');owners={(s['owner_type'],s['owner_id']) for s in slots if asset_reuse.is_master(s)}
        rows=[]
        for typ,oid in sorted(owners):
            o=p.owners[oid];assets=[a for a in st.store.assets(pid,typ,oid) if a['role'] in ('master','muse_download','selected_master',*pro_master.LABELS) and Path(a['local_path']).is_file()]
            rows.append((typ,oid,o['name'],o['status'],tuple((a['asset_id'],a['local_path'],a['approved']) for a in assets),o['master_path']))
        sheet_inventory=pro_master.scoped_sheets(st.store,pid,slots)
        gallery=(pid,tuple(rows),tuple((s['slot_id'],s['selected_asset_id']) for s in sheet_inventory));
        if force or gallery!=self.last_gallery:
            self.last_gallery=gallery;old=self.owners.currentItem().data(Qt.UserRole) if self.owners.currentItem() else None;self.owners.blockSignals(True);self.owners.clear();idx=0
            for i,(typ,oid,name,status,assets,path) in enumerate(rows):
                sheetrows=[x for x in sheet_inventory if x['owner_id']==oid and x['owner_type']==typ];n=sum(bool(x['selected_asset_id']) for x in sheetrows);ready=('Master gốc đã khóa · bảng '+str(n)+'/2') if status=='APPROVED' else 'Chờ duyệt' if assets or path else 'Chưa tạo';item=QListWidgetItem(name+' · '+ready);item.setData(Qt.UserRole,(typ,oid));self.owners.addItem(item)
                if old and tuple(old)==(typ,oid):idx=i
            self.owners.setCurrentRow(idx if rows else -1);self.owners.blockSignals(False);self.show_owner()
        else:self.update_master_buttons()
        records=[(e,eng.verify_film(st.store,self.home,pid,e,check_hash=False,allow_settings_change=True)) for e in dict.fromkeys(s['episode_id'] for s in scenes)]
        films=tuple((e,r['path'],r.get('approved'),tuple(r.get('warnings',[]))) for e,r in records if r)
        from .cp07_output_collector import current_preview_rows
        preview_rows=current_preview_rows(self.home,pid,st.store.project(pid)['revision'],[s['episode_id'] for s in scenes])
        from .cp07_ufs_serial import read_receipt
        known={r['episode'] for r in preview_rows}
        for ep in sorted({s['episode_id'] for s in scenes}-known):
            try:
                rec=read_receipt(self.home,pid,ep)
                if rec is not None:preview_rows.extend(current_preview_rows(self.home,pid,rec['render_revision'],[ep]))
            except (OSError,ValueError,TypeError,KeyError):continue
        self._preview_rows={r['episode']:r for r in preview_rows}
        signature=(films,tuple((r['episode'],r['revision'],r['sha256'],r['has_notes'],r['path']) for r in preview_rows))
        if signature!=getattr(self,'_final_signature',None):
            self._films=films;self._final_signature=signature
            old=self.final_list.currentItem().data(Qt.UserRole) if self.final_list.currentItem() else ''
            self.final_list.blockSignals(True);self.final_list.clear();idx=0
            # CP07 previews remain separate from the legacy approval registry.
            for row in preview_rows:
                e=row['episode'];key='CP07:'+e
                li=QListWidgetItem(e+' · CP07 bản xem nội bộ'+(' · Có NOTE' if row['has_notes'] else '')+' · Kiểm định khi mở')
                li.setData(Qt.UserRole,key);self.final_list.addItem(li)
                if key==old:idx=self.final_list.count()-1
            for e,path,approved,warnings in films:
                li=QListWidgetItem(e+' · '+('Đã duyệt' if approved else 'Chờ duyệt phim')+(' · Cần kiểm tra thành phẩm' if warnings else ''));li.setData(Qt.UserRole,e);self.final_list.addItem(li)
                if e==old:idx=self.final_list.count()-1
            self.final_list.setCurrentRow(idx if self.final_list.count() else -1);self.final_list.blockSignals(False)
        self.show_final()
    def export_quick(self):
        def act():
            from .diagnostics import export
            from datetime import datetime
            pid=self.st.require_pid();root=self.home/'diagnostics';root.mkdir(parents=True,exist_ok=True)
            path=root/('PRODUCTION_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.zip')
            export(self.st.store,pid,path);QDesktopServices.openUrl(QUrl.fromLocalFile(str(root)));self.st.info('Đã xuất ZIP: '+str(path))
        self.st.safe(act)
    def selected_owner(self):
        item=self.owners.currentItem();return tuple(item.data(Qt.UserRole)) if item else None
    def show_owner(self):
        selection=self.selected_owner();pid=self.st.pid;old=self.candidates.currentData();self.candidates.blockSignals(True);self.candidates.clear();self.last_preview=None
        if selection and pid:
            typ,oid=selection;o=asset_reuse.owner(self.st.store,pid,typ,oid);self.owner_title.setText(o['name']+' · '+('Đã khóa Master' if o['status']=='APPROVED' else 'Chọn ảnh đẹp nhất để duyệt'))
            assets=[a for a in self.st.store.assets(pid,typ,oid) if a['role'] in ('master','muse_download','selected_master') and Path(a['local_path']).is_file()]
            for i,a in enumerate(assets,1):self.candidates.addItem(f'Ảnh gốc {i}'+(' · Đã duyệt' if a['approved'] else ''),(a['asset_id'],a['local_path'],''))
            if o['master_path'] and Path(o['master_path']).is_file() and not any(a['local_path']==o['master_path'] for a in assets):self.candidates.addItem('Ảnh Master hiện có',('',o['master_path'],''))
            for sheet in native.rows(self.st.store,pid):
                if not pro_master.is_sheet(sheet) or sheet['owner_id']!=oid or sheet['owner_type']!=typ:continue
                versions=pro_master.candidates(self.st.store,pid,sheet)
                for i,a in enumerate(versions):
                    if Path(a['local_path']).is_file():self.candidates.addItem(pro_master.LABELS[sheet['role']]+f' · V{len(versions)-i:02d}'+(' · Mới nhất' if i==0 else '')+(' · Đã duyệt' if sheet['selected_asset_id']==a['asset_id'] else ' · Chờ duyệt'),(a['asset_id'],a['local_path'],sheet['slot_id']))
            index=self.candidates.count()-1
            # HF14 creates draft sheets before anchor approval. Select an anchor
            # first for individual review; sheets cannot be approved before it.
            if o['status']!='APPROVED':
                anchors=[i for i in range(self.candidates.count()) if not self.candidates.itemData(i)[2]]
                if anchors:
                    index=next((i for i in anchors if old and tuple(old)==tuple(self.candidates.itemData(i))),anchors[0])
            else:
                for i in range(self.candidates.count()):
                    v=self.candidates.itemData(i);slot=native.get_slot(self.st.store,pid,v[2]) if v[2] else None
                    if slot and not slot['selected_asset_id']:index=i;break
                    if old and tuple(old)==tuple(v):index=i
            self.candidates.setCurrentIndex(index)
        else:self.owner_title.setText('Chưa có Master trong phạm vi này')
        self.candidates.blockSignals(False);self.show_image()
    def show_image(self):
        data=self.candidates.currentData();path=data[1] if data else ''
        self.preview.clear()
        if path:
            rd=QImageReader(path);rd.setAutoTransform(True);size=rd.size()
            if size.isValid():size.scale(QSize(650,520),Qt.KeepAspectRatio);rd.setScaledSize(size)
            im=rd.read()
            if not im.isNull():self.preview.setPixmap(QPixmap.fromImage(im))
            else:self.preview.setText('Không đọc được ảnh')
        else:self.preview.setText('Chưa có ảnh')
        self.update_master_buttons()
    def update_master_buttons(self):
        s=self.selected_owner();o=asset_reuse.owner(self.st.store,self.st.pid,*s) if s and self.st.pid else None;data=self.candidates.currentData();slot=native.get_slot(self.st.store,self.st.pid,data[2]) if data and data[2] else None;editable=bool(o and not self.busy() and (not slot['selected_asset_id'] if slot else o['status']!='APPROVED'))
        self.approve_master.setEnabled(editable and bool(self.candidates.currentData()) and (not slot or o['status']=='APPROVED'));self.regen.setVisible(editable and bool(self.candidates.currentData()));self.regen.setEnabled(editable)
    def approve_image(self):
        def act():
            if self.busy() or self.st.workers:return
            typ,oid=self.selected_owner();pid=self.st.pid;aid,path,sid=self.candidates.currentData();db=self.st.store.path
            def work(notify):
                local=Store(db,recover_progress=False)
                try:
                    if sid:pro_master.approve(local,pid,sid,aid)
                    else:approve_master_image(local,pid,native.KINDS[typ],oid,aid,path)
                    return {'message':'Đã duyệt Master','status':'COMPLETE','advance_pid':pid}
                finally:local.close()
            self.launch_worker(work,review=True)
        self.st.safe(act)
    def regenerate_batch(self):
        def act():
            if self.busy() or self.st.workers:return
            pid=self.st.require_pid();_,_,slots=Plan(self.st.store,pid).scope(self.master_scope.currentData() or '')
            dlg=QDialog(self.st);dlg.setWindowTitle('Chọn các bảng Master cần tạo lại');dlg.resize(640,460);v=QVBoxLayout(dlg);text(v,'Chỉ các bảng đã có ảnh nháp và chưa khóa. Giữ toàn bộ ảnh cũ; không tự xác nhận QC.');choices=[]
            for s in pro_master.scoped_sheets(self.st.store,pid,slots):
                if s['selected_asset_id'] or not pro_master.candidates(self.st.store,pid,s):continue
                o=asset_reuse.owner(self.st.store,pid,s['owner_type'],s['owner_id']);c=QCheckBox(o['name']+' / '+pro_master.LABELS[s['role']]);v.addWidget(c);choices.append((c,s['slot_id']))
            if not choices:raise ValueError('Không có bảng nháp phù hợp để tạo lại.')
            button(v,'Chọn tất cả',lambda:[c.setChecked(True) for c,_ in choices]);button(v,'Tiếp tục',dlg.accept,True);button(v,'Hủy',dlg.reject)
            if dlg.exec()!=QDialog.Accepted:return
            targets=[sid for c,sid in choices if c.isChecked()]
            if targets:self.start('master',self.master_scope.currentData() or '',regen=targets)
        self.st.safe(act)
    def regenerate(self):
        s=self.selected_owner()
        data=self.candidates.currentData()
        if s:self.start('master',self.master_scope.currentData() or '',regen=(data[2] if data and data[2] else s[1]))
    def review_legacy_media(self):
        def act():
            from .hf16_legacy_recovery import legacy,approve,response_for,evidence
            st=self.st;pid=st.require_pid()
            if self.busy() or st.workers:raise ValueError('Dừng tác vụ trước khi đối soát')
            rows=[];jobs=st.store.jobs(pid)
            for j in jobs:
                if j['status'].lower()!='failed' or any(k['shot_id']==j['shot_id'] and k['id']!=j['id'] and k['status'].lower() not in eng.FAILED for k in jobs) or not legacy(j,response_for(j)) or not evidence(self.home,pid,j):continue
                if j['kind']=='image':
                    slot=native.get_slot(st.store,pid,j['shot_id'])
                    if not slot or slot['selected_asset_id']:continue
                elif j['kind']=='video':
                    sh=st.store.shot(pid,j['shot_id'])
                    if not sh or sh['media_path']:continue
                rows.append(j)
            if not rows:raise ValueError('Không có Legacy Timeout đủ định danh và còn thiếu tài nguyên')
            labels=[j['shot_id']+' · '+j['id'] for j in rows]
            choice,ok=QInputDialog.getItem(self.production,'Đối soát Job cũ','Chọn đúng tài nguyên còn thiếu',labels,0,False)
            if not ok:return
            j=rows[labels.index(choice)];account=str(response_for(j).get('gateway_raw',{}).get('account') or 'chưa xác định')
            choices=['Đã kiểm tra: không có kết quả, không còn chạy','Đã kiểm tra: có kết quả hoàn tất nhưng không đạt QC']
            decision,ok=QInputDialog.getItem(self.production,'Kết luận đối soát Legacy','Chỉ chọn nếu đã xác minh đúng cuộc trò chuyện / tài khoản / prompt và không có từ chối hay hạn mức.',choices,0,False)
            if not ok:return
            rejected=decision==choices[1];reason=''
            if rejected:
                reason,ok=QInputDialog.getText(self.production,'Lý do QC','Ghi nhận lỗi QC thực tế của ảnh/video đã hoàn tất (từ AI hoặc người duyệt).')
                if not ok:return
            if not st.confirm('Xác nhận đã kiểm tra lịch sử đúng tài khoản '+account+' / Task '+j['provider_jobid']+', không còn đang chạy, không có từ chối hoặc hạn mức. '+decision+'. Cho phép một take mới theo chỉ đạo và nguồn đã khóa, có thể phát sinh lượt tạo. Không xóa Job cũ. Đây là xác nhận Legacy, không phải biên nhận Muse. Tiếp tục?'):return
            cl=MuseClient(st.muse_token.text().strip(),st.muse_url.text().strip(),timeout=5,admin_key=st.muse_admin_token.text().strip())
            try:
                remote=cl.job(j['provider_jobid'],j['kind'])
                if remote.get('status')=='completed':
                    st.info('Đã có kết quả cũ. Bấm Tiếp tục để tải, không tạo mới.');return
                approve(self.home,pid,j,remote,completed_rejected=rejected,reason=reason)
            finally:cl.session.close()
            st.info('Đã lưu xác nhận đúng Job. Bấm Tiếp tục để kiểm tra lại nguồn và tạo tài nguyên còn thiếu; nếu dữ liệu thay đổi Tool sẽ giữ chờ. Với kết quả cũ đã bị QC loại, take mới giữ nguyên chỉ đạo đã khóa.')
        self.st.safe(act)
    def choose_shot_scope(self,scene=False):
        def act():
            pid=self.st.require_pid();ep=self.scope.currentData() or '';p=Plan(self.st.store,pid)
            scenes,shots,_=p.scope(ep)
            if not shots:raise ValueError('Chưa có Shot')
            if scene:
                ids=[x['id'] for x in scenes];sid,ok=QInputDialog.getItem(self.st,'Sản xuất Scene','Chọn Scene (tạo/QC Shot và dựng preview; không xuất toàn phim)',ids,0,False)
                if not ok:return
                chosen=[x['id'] for x in shots if x['scene_id']==sid]
            else:
                dlg=QDialog(self.st);dlg.setWindowTitle('Chọn một hoặc nhiều Shot');dlg.resize(600,470);v=QVBoxLayout(dlg)
                text(v,'Chọn Shot cần sản xuất. Chỉ xử lý tài nguyên cần thiết; không tạo phim thiếu cảnh.')
                items=QListWidget();v.addWidget(items)
                from .hf16_shot_scope import history_states
                states=history_states(self.home,pid)
                for sh in shots:
                    sid=sh['id'];i=QListWidgetItem(sid+' · Direction lịch sử: '+states.get(sid,'CHƯA CÓ')+' · Video: '+sh['status']);i.setData(Qt.UserRole,sid);i.setFlags(i.flags()|Qt.ItemIsUserCheckable);i.setCheckState(Qt.Unchecked);items.addItem(i)
                button(v,'Chọn tất cả trong phạm vi',lambda:[items.item(i).setCheckState(Qt.Checked) for i in range(items.count())]);button(v,'XÁC NHẬN SHOT',dlg.accept,True);button(v,'Hủy',dlg.reject)
                if not dlg.exec():return
                chosen=[items.item(i).data(Qt.UserRole) for i in range(items.count()) if items.item(i).checkState()==Qt.Checked]
            if not chosen:raise ValueError('Chưa chọn Shot')
            refresh=False
            if any(x['id'] in chosen and x['status']=='QC_PASS' for x in shots):
                refresh=self.st.confirm('Tiếp tục QC/hậu kỳ video đã có? Nếu đã có báo cáo CP03 hợp lệ, chỉ yêu cầu Muse chỉ đạo cắt theo ASR thực tế, không lặp WAV. Không tạo lại video. No: dựng từ bằng chứng đã lưu.')
                if refresh and len(chosen)==1:
                    from . import hf16_fix01l_post as post, hf16_fix01j as jq, dialogue_r7 as dr
                    shot=self.st.store.shot(self.st.require_pid(),chosen[0]);rr=dr.report_for(self.st.store,self.st.require_pid(),shot) or {}
                    if rr.get('fix01k_p1',{}).get('contract') in ('FIX01L_SCOPED_QC_V2',post.CONTRACT):
                        lines=jq.approved_lines(self.st.store,self.st.require_pid(),shot)
                        ev=post.evidence(lines,rr,round(rr.get('duration_seconds',shot['duration_sec'])*1000))
                        if ev['complete_timing_candidates'] and any(x['text']!=y['text'] for x,y in zip(ev['caption_rows'],lines)) and not post.accepted_script(self.st.store,self.st.require_pid(),shot,lines):
                            if self.st.confirm('Tùy chọn: nếu đã nghe video và xác nhận nội dung đúng kịch bản, chọn Yes để dùng nguyên văn làm phụ đề dự thảo. Không xác nhận timecode hoặc QC. No: dùng nội dung ASR đồng thuận + NOTE, vẫn tiếp tục.\n\n'+'\n'.join(x['text'] for x in lines)):
                                post.accepted_script(self.st.store,self.st.require_pid(),shot,lines,write=True)
            self._start('film',ep,'',False,shot_ids=chosen,refresh_qc=refresh)
        self.st.safe(act)
    def start(self,mode,ep,regen='',resume=False,shot_ids=None):
        self.st.safe(lambda:self._start(mode,ep,regen,resume,shot_ids=shot_ids))
    def _start(self,mode,ep,regen,resume,authorized=False,shot_ids=None,refresh_qc=False):
        st=self.st;pid=st.require_pid()
        if self.busy():return
        from .cp07_ufs_auto import script_ready
        if (self.home/'hf14'/pid/'script_pending.json').exists() and not script_ready(st.store,pid):raise ValueError('Đọc và duyệt kịch bản trước khi gọi Muse.')
        if getattr(self.canvas,'_safe_mode',False):raise ValueError('Đang ở chế độ chẩn đoán; không gửi Muse')
        if st.workers or st.login_workers or st.muse_polling or st.muse_downloading or getattr(st,'audio_qc_busy',False):raise ValueError('Đang hoàn tất tác vụ cũ; thử lại sau khi tác vụ kết thúc')
        from .hf12_local import ready as local_ready
        from .hf16_fix01j import settings as p1_settings
        p1cfg=p1_settings(self.home,pid)
        from .cp07_studio_candidate import owner_path,authorize_production,verify_production_inputs
        runtime=None;local_plan=None;qc_changes={}
        if owner_path(self.home,pid).exists():
            runtime=st.gpt_panel.cp07_sessions.get(pid)
            if runtime is None:
                from .cp07_mega05_fix02b import restore_runtime
                runtime=restore_runtime(st.gpt_panel,pid)
            runtime=verify_production_inputs(st.store,pid,runtime,mode)
            if mode=='film':
                from .cp07_system_preflight import qc_patch
                qc_changes=qc_patch(p1cfg)
            else:authorize_production(st.store,pid,runtime,mode)
        if runtime is None and mode=='film' and shot_ids is None and not regen and not (p1cfg['enabled'] and p1cfg['auto_muse_qc'] and p1cfg['unattended']) and local_ready(st.store,pid,ep):
            self.local_assemble(ep);return
        if runtime is None:
            if not st.muse_token.text().strip():
                try:st.do_load_gateway_key()
                except Exception:pass
            if not st.muse_token.text().strip() or not st.muse_browser_confirm.isChecked():raise ValueError('Thiết lập Muse và xác nhận phiên thật một lần trong Cài đặt')
            if mode=='film' and not st.muse_video_ref_experiment.isChecked():raise ValueError('Cần bật cho phép video reference Muse trong Cài đặt một lần')
        from .hf16_shot_scope import scope
        p=Plan(st.store,pid);sc,sh,slots=scope(p,ep,shot_ids)
        if not sc or not sh or not slots:raise ValueError('Chưa nhập và áp dụng kịch bản V7')
        if mode=='film':
            if runtime is not None:
                from .cp07_system_preflight import inspect_local,studio_model_source
                local_plan=inspect_local(studio_model_source(Path(__file__).resolve().parents[1],self.home),st.r7_model.text(),p1cfg)
            else:
                if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):raise ValueError('Cần FFmpeg và FFprobe trong PATH trước khi sản xuất phim')
                if not Path(st.r7_model.text().strip()).joinpath('model.bin').is_file():raise ValueError('Cần cài model Audio QC local trong Cài đặt để tự kiểm tra thoại')
            # Engine blocks only affected scenes; independent work can proceed.
        old=eng.read_json(eng.checkpoint(self.home,pid));_,all_sh,all_slots=p.scope('');base_slots=[s for s in all_slots if not pro_master.is_sheet(s)];budget=max(1,3*(len(base_slots)+2*len({(s['owner_type'],s['owner_id']) for s in base_slots if asset_reuse.is_master(s)})+len(all_sh)))
        auto=shot_ids is None and self.auto_enabled(pid) and pro_master.gpt_ready(st.store,pid);draft_sheets=mode=='master' and pro_master.gpt_ready(st.store,pid)
        attempts=self.quality_attempts.value()
        from .cp07_ufs_batch_run import read_grant
        batch_grant=read_grant(st.store,pid) if runtime is not None else None
        if batch_grant is not None:attempts=batch_grant[1]['attempts']
        if auto and mode=='film' and not getattr(runtime,'studio_intelligence',False) and not pro_master.all_ready(st.store,pid):raise ValueError('Cần duyệt toàn bộ Master đúng phiên bản trước khi làm phim')
        budget=max(budget,attempts*(len(base_slots)+2*len({(s['owner_type'],s['owner_id']) for s in base_slots if asset_reuse.is_master(s)})+len(all_sh)))
        if not resume and not authorized and not st.confirm(f"{('Tạo Master' if mode=='master' else ('Sản xuất '+str(len(shot_ids))+' Shot đã chọn (dựng preview, không xuất toàn phim)' if shot_ids is not None else 'Tạo full film'))} bằng Muse thật?\nHF16 nhận chỉ đạo từ AI dự án, Tool kiểm định kỹ thuật trước khi tạo video. Lệnh này cho phép gửi ảnh tham chiếu và (với sản xuất phim) video của đúng dự án tới Muse để tạo media/QC. Chỉ tạo phần thiếu; tối đa {budget} lượt gửi tích lũy toàn dự án, tối đa {attempts} lần mỗi tài nguyên. Không tự gửi lại job chưa rõ kết quả." + ("\nTool sẽ tự bật QC Muse và Unattended bắt buộc của CP07; giữ nguyên các cài đặt khác." if qc_changes else "")):return
        # Resume/automatic continuation already carries production authorization.
        # A new explicit start uses the confirmation above. Do not write settings
        # until the worker holds the existing production lock and checks readiness.
        import os
        if os.environ.get('HUNGPV_DISABLE_AUTO_GATEWAYS')!='1' and st.muse_url.text().strip().rstrip('/') in ('http://127.0.0.1:18610','http://localhost:18610') and st.gateway_manager.installed() and not st.gateway_manager.port_busy():
            try:st.gateway_manager.start()
            except Exception as ex:st.statusBar().showMessage('Muse chưa khởi động: '+clean_progress_detail(ex),10000)
        direction_gpt=self.direction_client(pid) if mode=='film' and runtime is None else None
        if shot_ids is not None and self.auto_enabled(pid):self.set_auto(pid,'hold')
        self.active_pid=pid;self.auto_phase=mode if auto else ''
        if auto:self.set_auto(pid,'running_'+mode)
        client=runtime.muse_transport.client.fork() if runtime is not None else MuseClient(st.muse_token.text().strip(),st.muse_url.text().strip(),admin_key=st.muse_admin_token.text().strip())
        model=local_plan['model'] if local_plan is not None else st.r7_model.text().strip();allow=(mode=='film') if runtime is not None else st.muse_video_ref_experiment.isChecked();cap=min(10,st.gateway_concurrency.value(),muse_pool.gateway_limit(st.gateway_manager.directory) or st.gateway_concurrency.value());db=st.store.path;self.stop=threading.Event();stop=self.stop;home=self.home
        self.snapshot={'status':'RUNNING','message':'Đã nhận lệnh · chuẩn bị kiểm tra Muse','mode':mode,'episode':ep,'project_id':pid,'shot_ids':shot_ids};self.master_msg.setText(self.snapshot['message'])
        def work(notify):
            from filelock import FileLock
            with FileLock(str(home/'r8_production.lock'),timeout=0):
                local=Store(db,recover_progress=False)
                try:
                    local_report=None
                    if local_plan is not None:
                        from .cp07_system_preflight import verify_local,enable_authorized_qc
                        local_report=verify_local(local_plan)
                    if runtime is not None:
                        from .cp07_mega05_fix02 import preflight
                        report=preflight(client,cap)
                        notify({'message':'Muse: đã kiểm tra Gateway/pool; Gateway xác thực phiên thật khi cấp lease','muse_preflight':report})
                        if local_plan is not None:
                            verify_production_inputs(local,pid,runtime,mode)
                            if stop.is_set():return {'status':'PAUSED','project_id':pid,'message':'Đã dừng trước sản xuất'}
                            local_report['qc_settings_enabled']=enable_authorized_qc(home,pid,p1cfg)
                            notify({'message':'SMART PREFLIGHT · FFmpeg/FFprobe và model local sẵn sàng kiểm thử QC','system_preflight':local_report})
                        authorize_production(local,pid,runtime,mode)
                    engine=eng.Engine(local,home,pid,ep,mode,client,model,cap,stop,notify,budget=budget,allow_refs=allow,regen_owner=regen,resume=resume,professional=True,parallel=True,auto_draft=(auto or draft_sheets),max_attempts=attempts,direction_gpt=direction_gpt,shot_ids=shot_ids,autonomous=True,refresh_qc=refresh_qc,production_runtime=runtime)
                    if runtime is not None:engine.state['muse_preflight']=report
                    if local_report is not None:engine.state['system_preflight']=local_report
                    result=engine.run()
                    if batch_grant is not None and mode=='film' and not ep and shot_ids is None and result.get('status')=='COMPLETE' and not stop.is_set():
                        from .cp07_ufs_batch_run import complete
                        try:result['ufs_batch_result']=complete(local,pid)
                        except (OSError,ValueError,TypeError,KeyError) as ex:
                            result.update(status='REVIEW_REQUIRED',message='AUTO lô · Giữ phim; chưa đủ đầu ra: '+clean_progress_detail(ex))
                        eng.atomic_json(engine.path,result)
                    return result
                finally:
                    local.close();client.session.close()
        self.launch_worker(work)
    def direction_client(self,pid):
        from .cp07_studio_candidate import owner_path,authorize_production
        if owner_path(self.home,pid).exists():
            runtime=authorize_production(self.st.store,pid,self.st.gpt_panel.cp07_sessions.get(pid),'film')
            return runtime.production_direction(self.st.store) if getattr(runtime,'studio_intelligence',False) else runtime.direction()
        from .hf16_ai_router import from_studio
        return from_studio(self.st,pid,self.home/'hf16'/pid)
    def test_direction(self):
        def act():
            st=self.st;pid=st.require_pid()
            if self.busy() or st.workers:raise ValueError('Cần kết thúc tác vụ đang chạy')
            _,shots,_=Plan(st.store,pid).scope(self.scope.currentData() or '')
            if not shots:raise ValueError('Chưa có Shot từ kịch bản đã nhập')
            names=[x['id'] for x in shots];sid,ok=QInputDialog.getItem(st,'HF16 chỉ đạo Shot','Chọn Shot (chỉ văn bản, không render)',names,0,False)
            if not ok:return
            if not st.confirm('AI đã chọn cho dự án sẽ tạo chỉ đạo và sửa tối đa 5 lần nếu lỗi kỹ thuật. Không render, không sửa dữ liệu nguồn. Tiếp tục?'):return
            gpt=self.direction_client(pid);db=st.store.path;home=self.home
            def work(notify):
                from filelock import FileLock
                from .hf16_direction import prepare
                with FileLock(str(home/'r8_production.lock'),timeout=0):
                    local=Store(db,recover_progress=False)
                    try:
                        obj,prompt=prepare(local,pid,local.shot(pid,sid),gpt,lambda m:notify({'status':'RUNNING','message':m,'project_id':pid}))
                        return {'status':'COMPLETE','message':sid+' · HF16 Validator PASS (kịch bản, chưa QC video)','project_id':pid,'direction':obj}
                    finally:local.close()
            self.launch_worker(work,review=True)
        self.st.safe(act)
    def batch_direction(self):
        def act():
            st=self.st;pid=st.require_pid()
            if self.busy() or st.workers:raise ValueError('Cần kết thúc tác vụ đang chạy')
            _,shots,_=Plan(st.store,pid).scope(self.scope.currentData() or '')
            ids=[x['id'] for x in shots]
            if not ids:raise ValueError('Chưa có Shot')
            if not st.confirm(f'AI đã chọn sẽ chỉ đạo {len(ids)} Shot theo thứ tự, dùng kết quả hợp lệ đã lưu; tối đa 5 lần sửa mỗi input. Không render media. Tiếp tục?'):return
            gpt=self.direction_client(pid);db=st.store.path;home=self.home;stop=threading.Event()
            def work(notify):
                from filelock import FileLock
                from .hf16_direction import context_for,DirectionJournal,require_production_boundary
                with FileLock(str(home/'r8_production.lock'),timeout=0):
                    local=Store(db,recover_progress=False)
                    try:
                        for n,sid in enumerate(ids,1):
                            if stop.is_set():return {'status':'PAUSED','message':f'Dừng an toàn trước Shot {n}/{len(ids)}','project_id':pid}
                            ctx=context_for(local,pid,local.shot(pid,sid));require_production_boundary(ctx)
                            DirectionJournal(home).run(ctx,gpt,lambda m:notify({'status':'RUNNING','message':f'{n}/{len(ids)} · '+m,'project_id':pid}),stop.is_set)
                        return {'status':'COMPLETE','message':f'{len(ids)}/{len(ids)} chỉ đạo đạt validator kế hoạch; chưa QC media','project_id':pid}
                    finally:local.close()
            self.launch_worker(work,review=True);self.stop=stop
        self.st.safe(act)
    def export_direction(self):
        def act():
            from datetime import datetime
            pid=self.st.require_pid()
            if not self.st.confirm('ZIP chứa kịch bản, chỉ đạo AI, nguyên văn Prompt/Response Muse và lỗi của dự án hiện tại. Không gồm token, cookies, profile hoặc database tổng. Kiểm tra trước khi chia sẻ. Xuất?'):return
            root=self.home/'diagnostics';root.mkdir(parents=True,exist_ok=True)
            path=root/('HF16_DETAIL_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.zip')
            db=self.st.store.path;home=self.home
            def work():
                from .hf16_diagnostic import export
                local=Store(db,recover_progress=False)
                try:export(local,home,pid,path);return str(path)
                finally:local.close()
            def done(p):QDesktopServices.openUrl(QUrl.fromLocalFile(str(root)));self.st.info('Đã xuất ZIP: '+p)
            self.st.run_worker_custom(work,done,lambda e:self.st.error(str(e)))
        self.st.safe(act)
    def view_direction(self):
        def act():
            from .hf16_direction import context_for,DirectionJournal
            pid=self.st.require_pid();_,shots,_=Plan(self.st.store,pid).scope(self.scope.currentData() or '')
            names=[s['id'] for s in shots]
            if not names:raise ValueError('Chưa có Shot')
            sid,ok=QInputDialog.getItem(self.st,'HF16 Timeline','Chọn Shot',names,0,False)
            if not ok:return
            ctx=context_for(self.st.store,pid,self.st.store.shot(pid,sid));rows=DirectionJournal(self.home).rows(ctx['input_sha256'])
            dlg=QDialog(self.st);dlg.setWindowTitle('HF16 · '+sid);dlg.resize(960,650);v=QVBoxLayout(dlg);text(v,'Chỉ đạo dự kiến · từng mốc ms · '+str(len(rows))+' lượt kiểm định; chưa QC video')
            box=QPlainTextEdit();box.setReadOnly(True);v.addWidget(box,1)
            import json
            if rows:
                last=rows[-1];obj=json.loads(last['response']) if last['response'] else {};lines=['Trạng thái: '+last['state']+' | sửa '+str(last['attempt'])+'/5','Nối Shot: '+str(ctx.get('continuity_contract',{}).get('mode'))+' / '+str(ctx.get('continuity_contract',{}).get('status')),'Chỉ là kế hoạch, chưa QC video.']
                if last['state']=='PASS':
                    for aid,parts in obj.get('actors',{}).items():
                        lines.append('\n'+ctx['actors'].get(aid,{}).get('name',aid))
                        for part,segs in parts.items():lines.extend(f"  {x['s']}–{x['e']}ms  {part}: {x['v']}" for x in segs)
                lines.append('\nĐạo cụ / camera / thoại / lỗi:');lines.append(json.dumps({k:obj.get(k) for k in ('props','camera','dialogue')},ensure_ascii=False,indent=2));lines.append(last['findings'] or '')
                box.setPlainText('\n'.join(lines))
            else:box.setPlainText('Chưa có chỉ đạo HF16 FIX02 cho input hiện tại. Kết quả FIX01 được giữ trong lịch sử; tạo chỉ đạo mới để kiểm tra nối Shot.')
            button(v,'Đóng',dlg.accept);dlg.exec()
        self.st.safe(act)
    def launch_worker(self,work,review=False):
        st=self.st;self.review_only=review
        if review:self.snapshot={'status':'RUNNING','message':'Đang xác minh ảnh/phim đã chọn','mode':'review','project_id':st.pid};self.stop=None
        w=Runner(work,st);self.runner=w;w.changed.connect(self.changed,Qt.QueuedConnection);w.result.connect(self.changed,Qt.QueuedConnection);w.failure.connect(self.failed,Qt.QueuedConnection);w.finished.connect(self.finished,Qt.QueuedConnection)
        st.canvas.stop_auto();st.set_r8_busy(True);w.start();self.refresh()
    @Slot(object)
    def changed(self,data):
        self.snapshot.update(data);self.lab_direction_status(data.get('message'));self.production_msg.setText(str(self.snapshot.get('message','')));self.master_msg.setText(str(self.snapshot.get('message',''))) if self.snapshot.get('mode')=='master' else None
    def lab_direction_status(self,message):
        shell=getattr(self.st,'hf12_shell',None)
        if shell and shell.stack.currentIndex()==6 and message:shell.lab.result.setPlainText(str(message))
    @Slot(str)
    def failed(self,error):self.snapshot.update(status='BLOCKED',message=error);self.lab_direction_status(error);self.st.statusBar().showMessage(error,15000);self.st.error(error)
    @Slot()
    def finished(self):
        w=self.runner;self.runner=None;self.review_only=False;self.stop=None
        pid=self.active_pid;phase=self.auto_phase;self.active_pid='';self.auto_phase=''
        if self.snapshot.get('advance_pid') and self.snapshot.get('status')=='COMPLETE':
            target=self.snapshot['advance_pid']
            if self.auto_enabled(target):self.set_auto(target,'advance')
        if phase and pid and self.auto_enabled(pid):
            status=self.snapshot.get('status')
            self.set_auto(pid,('advance' if phase=='master' else 'done') if status=='COMPLETE' else 'hold')
        for target in self.batch_ids:
            outcome=self.snapshot.get('factory_summary',{}).get(target,{})
            self.set_auto(target,('advance' if outcome.get('mode')=='master' else 'done') if outcome.get('status')=='COMPLETE' else 'hold')
        self.batch_ids=[]
        if w:w.deleteLater()
        self.st.set_r8_busy(False);self.st.safe(self.st.refresh_all);self.st.safe(lambda:self.refresh(True))
        batch=self.snapshot.get('ufs_batch_result') or {}
        if phase=='film' and pid and self.snapshot.get('status')=='COMPLETE' and batch.get('next_project_id'):
            target=batch['next_project_id'];self.set_auto(target,'ufs_author')
            if self.st.pid==pid:self.st.safe(lambda:self.st.refresh_projects(select=target))
    def pause(self):
        # Pause queued automatic transitions too; retain checkpoints for explicit resume.
        for pid in set([self.st.pid,self.active_pid,*self.batch_ids,*self.auto_queue]):
            if pid and self.auto_enabled(pid):self.set_auto(pid,'hold')
        if self.stop:self.stop.set();self.production_msg.setText('Đang dừng an toàn sau tác vụ hiện tại…')
        self.auto_phase=''
        self.batch_ids=[]
    def resume(self):
        pid=self.st.pid;state=eng.read_json(eng.checkpoint(self.home,pid));auto=self.auto_state(pid)
        from .cp07_ufs_batch_run import read_grant,next_member
        try:
            got=read_grant(self.st.store,pid)
            if got is not None:
                target=next_member(self.st.store,*got)
                if target is None:self.st.statusBar().showMessage('AUTO lô · Đủ bộ đầu ra nội bộ đã xác minh.',15000);return
                self.set_auto(target,'ufs_author')
                if target!=pid:self.st.refresh_projects(select=target)
                return
        except (OSError,ValueError,KeyError,TypeError) as ex:self.st.error(ex);return
        from .cp07_studio_candidate import owner_path,read_owner
        from .cp07_ufs_auto import enabled,script_ready
        if owner_path(self.home,pid).is_file() and enabled(read_owner(self.home,pid)) and auto.get('enabled') and auto.get('phase') in ('ufs_import','importing','hold') and not script_ready(self.st.store,pid):
            self.set_auto(pid,'ufs_import');return
        if state.get('status') in RESUMABLE and state.get('mode') in ('master','film'):self.start(state['mode'],state['episode'],resume=True,shot_ids=state.get('shot_ids'))
        elif auto.get('enabled') and auto.get('phase') in ('master','film','advance','hold','review','running_master','running_film'):
            if self.st.confirm('Khôi phục AUTO của dự án này? Tool đối chiếu Job cũ trước khi gửi mới.'):self.set_auto(pid,'advance' if pro_master.all_ready(self.st.store,pid) else 'master')
    def selected_preview(self):
        i=self.final_list.currentItem();key=i.data(Qt.UserRole) if i else None
        return getattr(self,'_preview_rows',{}).get(key[5:]) if isinstance(key,str) and key.startswith('CP07:') else None
    def current_film(self,check=False):
        i=self.final_list.currentItem()
        if not i or self.selected_preview():return None
        key=i.data(Qt.UserRole)
        if not isinstance(key,str) or key.startswith('CP07:'):return None
        return eng.verify_film(self.st.store,self.home,self.st.pid,key,check_hash=check,allow_settings_change=True)
    def show_final(self):
        preview=self.selected_preview()
        if preview:
            self.music_btn.setEnabled(False);self.repair_btn.setEnabled(False);self.approve_film.setEnabled(False)
            self.play_btn.setEnabled(not self.busy());self.open_folder.setEnabled(not self.busy())
            self.final_msg.setText('CP07 · Bản xem nội bộ, chưa duyệt phát hành.\\nMP4 nguồn: '+preview['path']+'\\nTool kiểm tra lại revision, hash và chọn bản phối hợp lệ khi mở.')
            return
        r=self.current_film();ok=bool(r)
        self.music_btn.setEnabled(ok and not self.busy());self.play_btn.setEnabled(ok);self.open_folder.setEnabled(ok);self.repair_btn.setEnabled(ok and not self.busy());self.approve_film.setEnabled(ok and not self.busy() and not r.get('approved') and not r.get('warnings') and r.get('subtitles_setting')==self.st.store.project(self.st.pid)['subtitles'] if ok else False)
        self.final_msg.setText(('MP4: '+Path(r['path']).name+'\n'+('Đã duyệt' if r.get('approved') else 'Chưa duyệt nghệ thuật. Hãy xem/nghe toàn bộ phim.')+'\n'+('\n'.join(r.get('warnings',[])))) if r else 'Chưa có phim hoàn chỉnh trong dự án.')
    def set_burn(self,value):
        if not self.st.pid or self.busy():return
        from .production_control import set_output_options
        set_output_options(self.st.store,self.st.pid,value);self.refresh(True)
    def local_assemble(self,ep):
        def act():
            st=self.st;pid=st.require_pid()
            if self.busy() or st.workers or st.login_workers or st.muse_polling or st.muse_downloading:return
            from .cp07_studio_candidate import assert_legacy_allowed
            assert_legacy_allowed(self.home,pid)
            from .hf12_local import ready,assemble
            if not ready(st.store,pid,ep):raise ValueError('Chưa đủ Shot QC / Gate B')
            db=st.store.path;model=st.r7_model.text().strip();home=self.home;self.stop=threading.Event();stop=self.stop
            self.active_pid=pid;self.auto_phase='film' if self.auto_enabled(pid) else ''
            self.snapshot={'status':'RUNNING','message':'Dựng cục bộ','project_id':pid,'mode':'film','episode':ep}
            def work(notify):
                from filelock import FileLock
                with FileLock(str(home/'r8_production.lock'),timeout=0):
                    local=Store(db,recover_progress=False)
                    try:return assemble(local,home,pid,ep,model,notify,stop)
                    finally:local.close()
            self.launch_worker(work)
        self.st.safe(act)
    def repair_final(self):
        def act():
            r=self.current_film()
            if not r or self.busy() or self.st.workers:return
            pid=self.st.pid;ep=r['episode'];db=self.st.store.path;model=self.st.r7_model.text().strip()
            def work(notify):
                from filelock import FileLock
                with FileLock(str(self.home/'r8_production.lock'),timeout=0):
                    local=Store(db,recover_progress=False)
                    e=None
                    try:
                        current=eng.verify_film(local,self.home,pid,ep,allow_settings_change=True)
                        if not current:raise ValueError('MP4 hoặc nguồn đã thay đổi; cần dựng lại.')
                        setting=local.project(pid)['subtitles']
                        if setting!=current['subtitles_setting']:current.update(subtitles_setting=setting,subtitles={},approved=False,burned_subtitles={})
                        # No client or paid request. Local-only export recovery.
                        e=eng.Engine(local,self.home,pid,ep,'export',None,model=model,notify=notify)
                        from .asr_worker import ASRWorker
                        e.asr_worker=ASRWorker()
                        e.repair_exports(ep,[s for s in local.scenes(pid) if s['episode_id']==ep],current)
                        return {'message':'Đã kiểm tra/xuất lại thành phẩm' if not current['warnings'] else 'Còn lỗi xuất thành phẩm: '+'; '.join(current['warnings'])}
                    finally:
                        if e and e.asr_worker:e.asr_worker.close()
                        local.close()
            self.launch_worker(work,review=True)
        self.st.safe(act)
    def open_ufs_publication(self):
        def act():
            from .cp07_output_collector import open_current_preview
            from .cp07_ufs_publish import verified_publication_folder
            row=self.selected_preview()
            if not row:raise ValueError('Chọn bản xem CP07 đã dựng trước khi mở bộ xuất bản.')
            pid=self.st.require_pid()
            delivery=open_current_preview(self.st.store,self.home,pid,row['episode'],row['revision'],row['sha256'])
            root=verified_publication_folder(self.home,pid,row['episode'],row['revision'],delivery)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(root)))
        self.st.safe(act)

    def open_cp07_delivery(self,folder=False):
        def act():
            from .cp07_output_collector import open_current_preview
            row=self.selected_preview()
            if not row or self.busy():return
            delivery=open_current_preview(self.st.store,self.home,self.st.require_pid(),row['episode'],row['revision'],row['sha256'])
            path=delivery['primary']['path']
            self.final_msg.setText('MP4 đã xác minh: '+path+'\\n'+delivery['state']+' · Chưa duyệt phát hành\\n'+' · '.join(delivery['notes']))
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent) if folder else path))
        self.st.safe(act)
    def play(self):
        if self.selected_preview():self.open_cp07_delivery();return
        r=self.current_film(check=True)
        if r:QDesktopServices.openUrl(QUrl.fromLocalFile(r['path']))
    def folder(self):
        if self.selected_preview():self.open_cp07_delivery(folder=True);return
        r=self.current_film(check=True)
        if r:QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(r['path']).parent)))
    def approve_final(self):
        def act():
            if self.busy():return
            r=self.current_film()
            if not r:raise ValueError('Phim hoặc nguồn đã thay đổi; cần kiểm tra')
            if r.get('warnings'):raise ValueError('Còn cảnh báo xuất phim/phụ đề cần xử lý trước khi duyệt phim')
            if not self.st.confirm('Bạn đã xem và nghe toàn bộ phim, muốn duyệt bản này?'):return
            pid=self.st.pid;db=self.st.store.path;ep=r['episode'];digest=r['sha256']
            def work(notify):
                local=Store(db,recover_progress=False)
                try:
                    current=eng.verify_film(local,self.home,pid,ep)
                    if not current or current['sha256']!=digest or current.get('warnings'):raise ValueError('Phim đã đổi hoặc còn cảnh báo; không duyệt nhầm')
                    from .media import file_sha256
                    for track in current.get('editing_tracks',{}).values():
                        if not Path(track['path']).is_file() or file_sha256(track['path'])!=track['sha256']:raise ValueError('Bộ chỉnh sửa đã mất hoặc thay đổi; cần khôi phục')
                    current['approved']=True;eng.atomic_json(eng.outputs(self.home,pid)/(ep+'.json'),current);return {'message':'Đã duyệt phim '+ep}
                finally:local.close()
            self.launch_worker(work,review=True)
        self.st.safe(act)


    def auto_path(self,pid):return self.home/'r8'/pid/'auto_factory.json'
    def auto_state(self,pid):return eng.read_json(self.auto_path(pid))
    def auto_enabled(self,pid):return bool(self.auto_state(pid).get('enabled'))
    def set_auto(self,pid,phase):
        eng.atomic_json(self.auto_path(pid),{'enabled':True,'phase':phase})
        if phase in ('master','advance','film','ufs_import','ufs_author'):self.auto_queue[pid]=phase
        else:self.auto_queue.pop(pid,None)
    def auto_tick(self):
        if self.busy() or self.st.workers or self.st.login_workers or not self.st.pid:return
        pid=self.st.pid;phase=self.auto_queue.get(pid)
        if not phase:return
        self.auto_queue.pop(pid,None)
        try:
            if phase=='ufs_author':
                from .cp07_studio_ui import resume_batch
                resume_batch(self.st.gpt_panel,pid);return
            if phase=='ufs_import':
                from .cp07_studio_candidate import verified_draft
                from .cp07_ufs_auto import enabled,accept_import
                owner,rec=verified_draft(self.home,pid)
                if not enabled(owner):raise ValueError('AUTO A–Z chưa được cho phép')
                self.set_auto(pid,'importing')
                if rec['state']=='IMPORTED':
                    accept_import(self.st.store,pid);self.set_auto(pid,'film')
                else:self.st.gpt_panel.apply(rec,True,True)
                return
            if not pro_master.gpt_ready(self.st.store,pid):raise ValueError('Thiếu Prompt Master phụ GPT hoặc còn bảng legacy chưa khóa')
            if phase=='advance':
                if pro_master.all_ready(self.st.store,pid):phase='film'
                elif pro_master.needs_sheets(self.st.store,pid):phase='master'
                else:self.set_auto(pid,'review');return
            self._start(phase,'','',False,authorized=True)
            if not self.busy():self.set_auto(pid,'hold')
        except Exception as ex:
            self.set_auto(pid,'hold');self.st.statusBar().showMessage('AUTO tạm chờ: '+clean_progress_detail(ex),15000);self.st.error(ex)

    def approve_all_master(self):
        def act():
            if self.busy() or self.st.workers:return
            pid=self.st.require_pid();db=self.st.store.path
            from .cp07_studio_candidate import owner_path
            partial=owner_path(self.home,pid).exists()
            if not self.st.confirm('Bạn đã xem các ảnh gốc và bảng nháp hiện có cùng phiên bản? Duyệt ảnh hợp lệ đã xem; '+('ảnh thiếu vẫn chờ xử lý, không tự bỏ qua Gate hoặc gửi lại Job REFUSED.' if partial else 'nếu đủ, chế độ AUTO đã bật sẽ tự làm phim.')):return
            def work(notify):
                local=Store(db,recover_progress=False)
                try:
                    _,_,slots=Plan(local,pid).scope('')
                    roots={}
                    for s in slots:
                        if asset_reuse.is_master(s):roots.setdefault((s['owner_type'],s['owner_id']),s)
                    # Preflight all images before making any new approval.
                    choices=[];sheet_choices=[];missing=[];sheets=pro_master.scoped_sheets(local,pid,slots)
                    for (typ,oid),s in roots.items():
                        children=[x for x in sheets if (x['owner_type'],x['owner_id'])==(typ,oid)]
                        if len(children)!=2:raise ValueError('Chưa đủ bảng Master: '+oid)
                        parent,a=pro_master.draft_anchor(local,pid,children[0]);eng.technical_image(a['local_path'])
                        if not parent['selected_asset_id']:choices.append((parent['slot_id'],a['asset_id']))
                        for child in children:
                            if child['selected_asset_id']:native.resolve(local,pid,child['slot_id']);continue
                            peer,b=pro_master.draft_anchor(local,pid,child)
                            if b['asset_id']!=a['asset_id']:raise ValueError('Hai bảng dùng khác phiên bản ảnh gốc')
                            cand=pro_master.candidates(local,pid,child)
                            if not cand:
                                reason='Thiếu bảng đúng phiên bản: '+asset_reuse.owner(local,pid,typ,oid)['name']+' / '+pro_master.LABELS[child['role']]
                                if not partial:raise ValueError(reason+' — dùng Tạo Master còn thiếu, không duyệt cưỡng bức.')
                                missing.append(reason);continue
                            eng.technical_image(cand[0]['local_path']);sheet_choices.append((child['slot_id'],cand[0]['asset_id']))
                    if not roots:raise ValueError('Chưa có Master')
                    for sid,aid in choices+sheet_choices:native.select_candidate(local,pid,sid,aid)
                    if not pro_master.all_ready(local,pid):
                        if partial and missing:return {'message':'Đã duyệt các ảnh hợp lệ hiện có; còn thiếu bảng bắt buộc, không tự tạo lại Job từ chối.','status':'REVIEW_REQUIRED','errors':missing,'partial_master_approval':True}
                        raise ValueError('Một số Master chưa đủ; xem lại từng ảnh')
                    return {'message':'Đã duyệt đủ bộ Master','status':'COMPLETE','advance_pid':pid}
                finally:local.close()
            self.launch_worker(work,review=True)
        self.st.safe(act)

    def muse_live(self):
        from .hf11_muse_monitor import MuseMonitor
        self.st.safe(lambda:MuseMonitor(self.st,self.st.require_pid()).exec())

    def review_qc(self):
        def act():
            if self.busy() or self.st.workers:return
            st=self.st;pid=st.require_pid();shots=[s for s in st.store.shots(pid) if s['media_path'] and Path(s['media_path']).is_file()]
            if not shots:raise ValueError('Chưa có video đã tải')
            labels=[s['id']+' · '+s['status'] for s in shots];label,ok=QInputDialog.getItem(st,'Kiểm tra video','Chọn Shot',labels,0,False)
            if not ok:return
            sh=shots[labels.index(label)];from . import dialogue_r7
            report=dialogue_r7.report_for(st.store,pid,sh) or {}
            dlg=QDialog(st);dlg.setWindowTitle('QC '+sh['id']);dlg.resize(740,450);v=QVBoxLayout(dlg);t=QPlainTextEdit();t.setReadOnly(True);t.setPlainText('Trạng thái: '+sh['status']+'\n'+sh['qc_note']+'\n\nKỳ vọng: '+str(report.get('expected','Chưa có ASR'))+'\nNhận diện: '+str(report.get('observed',''))+'\nFlags: '+str(report.get('flags',[]))+'\nASR không chắc chắn: '+str(report.get('asr_uncertain',False))+'\nĐộ khớp token: '+str(report.get('text_similarity','—')));v.addWidget(t)
            button(v,'Xem video nguồn',lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(sh['media_path'])))
            from .hf11_qc import manual_accept
            def approve_video():
                note,ok=QInputDialog.getText(dlg,'Duyệt chất lượng','Tôi đã xem/nghe đầy đủ, xác nhận đúng thoại, đúng nhân vật, diễn xuất, hình ảnh và tính liên tục. Ghi lý do duyệt:')
                if not ok or not note.strip():return
                def apply():
                    manual_accept(st.store,pid,sh['id'],sh['media_hash'],note.strip())
                    dlg.accept();st.refresh_all();self.refresh(force=True)
                st.safe(apply)
            accept_btn=button(v,'DUYỆT CHẤT LƯỢNG — TIẾP TỤC',approve_video,True);accept_btn.setEnabled(sh['status']!='QC_PASS')
            def export_fix():
                path=pick_export_file(dlg,st.store.path.parent,'Xuất gói sửa Shot',sh['id']+'_REPAIR_REQUEST.zip','ZIP (*.zip)')
                if not path:return
                if not st.confirm('Đánh dấu video cần quay lại và xuất yêu cầu sửa riêng Shot này? Giữ video nguồn.'):return
                def apply():
                    if dialogue_r7.unresolved(st.store,pid,sh['id']):raise ValueError('Shot còn Job chưa rõ kết quả')
                    st.store.mark_shot_qc(pid,sh['id'],False,'Người dùng yêu cầu GPT sửa prompt')
                    guide=(Path(__file__).resolve().parents[1]/'workflows'/'V7'/'REPAIR.md').read_text(encoding='utf-8')
                    db=st.store.path;dlg.accept()
                    def work(report):
                        local=Store(db,recover_progress=False)
                        try:return dialogue_r7.export_repair(local,pid,sh['id'],path,guide)
                        finally:local.close()
                    st.tracked_worker('REPAIR_EXPORT','Xuất gói sửa Shot',sh['id'],work,lambda _:st.info('Đã xuất ZIP sửa Shot. Dùng ChatGPT để phân tích và trả REPAIR_RESULT; không tự gọi Gateway text-only.'))
                    st.refresh_all();self.refresh(force=True)
                st.safe(apply)
            button(v,'XUẤT ZIP SỬA PROMPT RIÊNG SHOT (thủ công)',lambda:st.safe(export_fix))
            button(v,'NHẬP ZIP SỬA SHOT',lambda:st.safe(st.r7_repair_import))
            do_recheck=[False]
            def retry():do_recheck[0]=True;dlg.accept()
            button(v,'KIỂM TRA LẠI VIDEO NÀY — KHÔNG GỬI MUSE',retry,True);dlg.exec()
            if not do_recheck[0]:return
            db=st.store.path;model=st.r7_model.text().strip()
            def work(notify):
                local=Store(db,recover_progress=False);e=None
                try:
                    from .asr_worker import ASRWorker
                    e=eng.Engine(local,self.home,pid,'','export',None,model=model,notify=notify);e.asr_worker=ASRWorker()
                    current=local.shot(pid,sh['id'])
                    if current['media_hash']!=sh['media_hash']:raise ValueError('Video đã thay đổi')
                    r=e.analyze(current);dialogue_r7.record(local,pid,sh['id'],r);e.qc_rechecks.add(sh['id']);e._qc(current)
                    return {'message':'Đã kiểm tra lại video hiện có; chưa duyệt nghệ thuật','status':'COMPLETE'}
                finally:
                    if e and e.asr_worker:e.asr_worker.close()
                    local.close()
            self.launch_worker(work,review=True)
        self.st.safe(act)

    def music_export(self):
        def act():
            r=self.current_film(check=True)
            if not r or self.busy() or self.st.workers:return
            source,_=QFileDialog.getOpenFileName(self.st,'Chọn nhạc có quyền sử dụng','','Audio (*.mp3 *.wav *.m4a *.aac *.flac *.ogg)')
            if not source:return
            volume,ok=QInputDialog.getInt(self.st,'Nhạc nền','Âm lượng nhạc (% so với track nguồn)',18,0,100,1)
            if not ok:return
            if not self.st.confirm('Phối nhạc xuyên suốt, tự giảm khi âm thanh gốc lớn. Xuất MP4 nháp riêng; không gọi Muse, không thay bản đã duyệt.'):return
            from .postproduction import mix_episode_music
            import uuid
            dest=Path(r['path']).with_name(Path(r['path']).stem+'_MUSIC_'+uuid.uuid4().hex[:8]+'.mp4')
            def work(notify):
                mix_episode_music(r['path'],r['sha256'],source,dest,volume/100)
                return {'message':'Đã xuất bản nhạc nền nháp: '+str(dest),'status':'COMPLETE'}
            self.launch_worker(work,review=True)
        self.st.safe(act)


    def start_factory(self):
        def act():
            st=self.st
            if self.busy() or st.workers or st.login_workers or st.muse_polling or st.muse_downloading:raise ValueError('Cần chờ tác vụ đang chạy')
            if getattr(self.canvas,'_safe_mode',False):raise ValueError('Đang ở chế độ chẩn đoán')
            if not st.muse_token.text().strip():st.do_load_gateway_key()
            if not st.muse_token.text().strip() or not st.muse_browser_confirm.isChecked():raise ValueError('Thiết lập Muse trước')
            dlg=QDialog(st);dlg.setWindowTitle('Factory — chọn các dự án đã nhập HF05');dlg.resize(650,420);v=QVBoxLayout(dlg);checks=[]
            for pr in st.store.projects():
                pid=pr['id']
                if not pro_master.gpt_ready(st.store,pid):continue
                mode='film' if pro_master.all_ready(st.store,pid) else 'master'
                b=QCheckBox(pr['title']+' · '+('Tạo phim' if mode=='film' else 'Tạo Master nháp'));v.addWidget(b);checks.append((b,pid,mode))
            if not checks:raise ValueError('Chưa có dự án với Prompt Master GPT HF05')
            text(v,'Chọn các dự án đã nhập trước. Muse dùng chung giới hạn toàn hệ thống; không khóa cứng account theo Scene. Duyệt Master sau khi lô kết thúc.')
            button(v,'CHẠY CÁC DỰ ÁN ĐÃ CHỌN',dlg.accept,True)
            if not dlg.exec():return
            projects=[(pid,mode) for b,pid,mode in checks if b.isChecked()]
            if not projects:return
            if any(mode=='film' for pid,mode in projects):
                if not st.muse_video_ref_experiment.isChecked() or not shutil.which('ffmpeg') or not shutil.which('ffprobe') or not Path(st.r7_model.text().strip()).joinpath('model.bin').is_file():raise ValueError('Cần video reference, FFmpeg và Audio QC local')
            if not st.confirm('Chạy Muse thật cho '+str(len(projects))+' dự án đã chọn, tối đa 10 lần mỗi tài nguyên?'):return
            client=MuseClient(st.muse_token.text().strip(),st.muse_url.text().strip(),admin_key=st.muse_admin_token.text().strip());cap=min(10,st.gateway_concurrency.value(),muse_pool.gateway_limit(st.gateway_manager.directory) or st.gateway_concurrency.value());model=st.r7_model.text().strip();allow=st.muse_video_ref_experiment.isChecked();db=st.store.path;home=self.home;self.stop=threading.Event();stop=self.stop
            direction_clients={pid:self.direction_client(pid) for pid,mode in projects if mode=='film'}
            self.batch_ids=[pid for pid,mode in projects];self.active_pid='';self.auto_phase='';self.snapshot={'status':'RUNNING','project_id':'','message':'Factory đang chuẩn bị'}
            for pid,mode in projects:self.set_auto(pid,'running_'+mode)
            def work(notify):
                from filelock import FileLock
                from .factory import run_batch
                with FileLock(str(home/'r8_production.lock'),timeout=0):
                    local=Store(db,recover_progress=False)
                    try:return run_batch(local,home,projects,client,model,cap,stop,notify,allow,direction_clients=direction_clients,autonomous=True)
                    finally:local.close()
            self.launch_worker(work)
        self.st.safe(act)
