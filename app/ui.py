"""PySide6 Windows desktop GUI for real ZIP/project/approval/Muse tasks."""
from __future__ import annotations
from pathlib import Path
import json
import os
import shutil
import time
import sqlite3
import sys
import traceback
import uuid
from . import native, dialogue_r7, github_docs
from .canvas_actions import approve_master_image,master_record
from PySide6.QtCore import Qt,QThread,Signal,QTimer,QSize
from PySide6.QtGui import QDesktopServices,QPixmap,QIcon,QImageReader
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import (
    QApplication,QMainWindow,QWidget,QTabWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QGroupBox,
    QPushButton,QLabel,QLineEdit,QTextEdit,QPlainTextEdit,QComboBox,QSpinBox,QTableWidget,QProgressBar,
    QTableWidgetItem,QHeaderView,QFileDialog,QMessageBox,QCheckBox,QSplitter,QInputDialog,QScrollArea,QListWidget,QListWidgetItem,QListView,QDialog,QDialogButtonBox,
)
from .storage import Store
from .bridge import export_request,import_result,proposal_preview,request_payload
from .contracts import TASK_TYPES
from .providers import GeminiClient,MuseClient,verify_response_job
from .muse2api_manager import GatewayManager, install_gateway, read_proxy_csv, RELEASE
from .media import probe_media,file_sha256,render_clips,export_subtitles
from .project_options import VISUAL_STYLES,DIALOGUE_LANGUAGES,SUBTITLE_OPTIONS,suggest_visual_style
from .login_manager import (run_login, save_proxy_password, read_proxy_password,
                            remove_proxy_password, normalize_http_proxy,read_login_slots_csv)
from .proxy_sync import find_login_slot, resolve_pool_proxy
from .proxy_status import reconcile_account
from .progress import project_milestones, remote_percent, units_percent, STATE_LABELS

from .workspace_paths import episode_output_folder, configure_launch, pick_export_file, media_directory
from .d_storage import check_output
if __name__ == '__main__':
    configure_launch(Path(__file__).resolve().parents[1])

APP_HOME=Path(os.environ.get('HUNGPV_MOVIE_HOME') or (Path.home()/'Documents'/'HungPV_AI_Movie_Studio_R1'))

def _backup_on_first_r4_open(home):
    '''Back up existing SQLite R1–R3 before R4 migrations. No silent overwrite.'''
    source=home/'studio.db'
    marker=home/'R4_UPGRADE_BACKUP_DONE.txt'
    if not source.is_file() or marker.exists():return
    from datetime import datetime,timezone
    target_dir=home/'backups'/'before_upgrade_r4'
    target_dir.mkdir(parents=True,exist_ok=True)
    name='BEFORE_R4_'+datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f')+'.sqlite3'
    dest_path=target_dir/name
    src=sqlite3.connect(source)
    dst=sqlite3.connect(dest_path)
    try:src.backup(dst)
    finally:src.close();dst.close()
    marker.write_text(str(dest_path)+'\n',encoding='utf-8')

def _backup_on_first_r41_open(home):
    """Safe non-destructive snapshot before adding proxy diagnostics schema."""
    source=home/'studio.db'
    marker=home/'R4_1_UPGRADE_BACKUP_DONE.txt'
    if not source.is_file() or marker.exists():
        return
    from datetime import datetime,timezone
    folder=home/'backups'/'before_upgrade_r4_1'
    folder.mkdir(parents=True,exist_ok=True)
    dest=folder/('BEFORE_R4_1_'+datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f')+'.sqlite3')
    src=sqlite3.connect(source);dst=sqlite3.connect(dest)
    try:src.backup(dst)
    finally:src.close();dst.close()
    marker.write_text(str(dest)+'\n',encoding='utf-8')

def _backup_on_first_r5_open(home):
    source=home/'studio.db'
    marker=home/'R5_UPGRADE_BACKUP_DONE.txt'
    if not source.is_file() or marker.exists():return
    from datetime import datetime,timezone
    folder=home/'backups'/'before_upgrade_r5'
    folder.mkdir(parents=True,exist_ok=True)
    destination=folder/('BEFORE_R5_'+datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f')+'.sqlite3')
    src=sqlite3.connect(source);dest=sqlite3.connect(destination)
    try:src.backup(dest)
    finally:src.close();dest.close()
    marker.write_text(str(destination)+'\n',encoding='utf-8')

def _backup_on_first_r6_open(home):
    source=home/'studio.db'
    marker=home/'R6_UPGRADE_BACKUP_DONE.txt'
    if not source.is_file() or marker.exists():return
    from datetime import datetime,timezone
    folder=home/'backups'/'before_upgrade_r6'
    folder.mkdir(parents=True,exist_ok=True)
    destination=folder/('BEFORE_R6_'+datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f')+'.sqlite3')
    src=sqlite3.connect(source);dest=sqlite3.connect(destination)
    try:src.backup(dest)
    finally:src.close();dest.close()
    marker.write_text(str(destination)+'\n',encoding='utf-8')

def _backup_on_first_r7_open(home):
    source=home/'studio.db'
    marker=home/'R7_UPGRADE_BACKUP_DONE.txt'
    if not source.is_file() or marker.exists():return
    from datetime import datetime,timezone
    folder=home/'backups'/'before_upgrade_r7'
    folder.mkdir(parents=True,exist_ok=True)
    destination=folder/('BEFORE_R7_'+datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f')+'.sqlite3')
    src=sqlite3.connect(source);dest=sqlite3.connect(destination)
    try:src.backup(dest)
    finally:src.close();dest.close()
    marker.write_text(str(destination)+'\n',encoding='utf-8')

MUSES=native.MODES

def _backup_on_first_canvas_open(home):
    source=home/'studio.db';marker=home/'R7_CANVAS_BACKUP_DONE.txt'
    if not source.is_file() or marker.exists():return
    folder=home/'backups'/'before_canvas';folder.mkdir(parents=True,exist_ok=True)
    target=folder/('BEFORE_CANVAS_'+uuid.uuid4().hex+'.sqlite3')
    src=sqlite3.connect(source);dst=sqlite3.connect(target)
    try:src.backup(dst)
    finally:src.close();dst.close()
    marker.write_text(str(target)+'\n',encoding='utf-8')

class Worker(QThread):
    done=Signal(object)
    failed=Signal(str)
    changed=Signal(object)
    def __init__(self,fun,parent=None):super().__init__(parent);self.fun=fun
    def run(self):
        try:self.done.emit(self.fun())
        except Exception as ex:self.failed.emit(str(ex))

def row(*widgets):
    l=QHBoxLayout()
    for w in widgets:l.addWidget(w)
    return l

def label(msg):
    x=QLabel(msg);x.setWordWrap(True);return x

def combo(values):
    c=QComboBox();c.addItems(values);return c

def table(headers):
    t=QTableWidget(0,len(headers));t.setHorizontalHeaderLabels(headers)
    t.setSelectionBehavior(QTableWidget.SelectRows);t.setSelectionMode(QTableWidget.SingleSelection)
    t.setEditTriggers(QTableWidget.NoEditTriggers)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    t.setAlternatingRowColors(True)
    return t

def fill_table(t,rows,cols):
    t.setRowCount(len(rows))
    for i,r in enumerate(rows):
        for j,key in enumerate(cols):
            value=r.get(key,'')
            if isinstance(value,(dict,list)):value=json.dumps(value,ensure_ascii=False)
            cell=QTableWidgetItem(str(value) if value is not None else '')
            t.setItem(i,j,cell)
    t.resizeRowsToContents()

def selected_id(t):
    items=t.selectedItems()
    return items[0].text() if items else None

def choose_file(parent,caption='Chọn file',flt='All Files (*)'):
    p,_=QFileDialog.getOpenFileName(parent,caption,str(APP_HOME),flt)
    return p

class LoginWorker(QThread):
    """Keep the login browser alive on a worker thread until user signs in."""
    completed=Signal(object)
    failed=Signal(str)
    stage=Signal(str)
    def __init__(self,profile,password,home,client,parent=None):
        super().__init__(parent)
        self.profile,self.password,self.home,self.client=profile,password,home,client
    def run(self):
        try:
            res=run_login(self.profile,self.password,self.home,self.client,progress=self.stage.emit)
            self.completed.emit(res)
        except Exception as ex:
            # Prevent unexpected upstream error messages from disclosing secrets.
            self.failed.emit('Không thể hoàn tất đăng nhập Muse qua proxy. '
                             'Kiểm tra Chrome, gateway và Proxy trong Dashboard. '
                             + (str(ex) if type(ex).__name__=='LoginError' else 'Chi tiết kỹ thuật đã được ẩn để bảo vệ tài khoản.'))
        finally:
            self.password=''

class Studio(QMainWindow):
    def __init__(self,legacy_workspace=False):
        super().__init__()
        from .release_identity import release_label
        self.setWindowTitle('AI MOVIE FACTORY V1 — '+release_label())
        self.legacy_workspace=legacy_workspace;self.r8=None
        self.resize(1340,850)
        APP_HOME.mkdir(parents=True,exist_ok=True)
        _backup_on_first_r4_open(APP_HOME)
        _backup_on_first_r41_open(APP_HOME)
        _backup_on_first_r5_open(APP_HOME)
        _backup_on_first_r6_open(APP_HOME)
        _backup_on_first_r7_open(APP_HOME)
        _backup_on_first_canvas_open(APP_HOME)
        self.store=Store(APP_HOME/'studio.db')
        self.pid=''
        self.workers=set()
        self.asset_cache={}
        self.galleries={}
        self.muse_polling=set()
        self.muse_downloading=set()
        from .cp07_mega05_fix02b import configured_root
        self.gateway_manager=GatewayManager(configured_root('HUNGPV_MUSE_GATEWAY_HOME',APP_HOME))
        self.login_workers=set();self.monitor_workers={}
        self.tabs=QTabWidget()
        # Always-visible, compact top progress panel for all ten tabs.
        shell=QWidget();shell_layout=QVBoxLayout(shell)
        shell_layout.setContentsMargins(8,6,8,6)
        self.project_progress_label=QLabel('Tiến độ dự án: chưa có hạng mục')
        self.project_progress_bar=QProgressBar();self.project_progress_bar.setFixedHeight(18)
        self.project_progress_bar.setRange(0,100);self.project_progress_bar.setValue(0)
        self.live_progress_label=QLabel('Tác vụ hiện tại: chưa có')
        self.live_progress_label.setWordWrap(True)
        self.live_progress_bar=QProgressBar();self.live_progress_bar.setFixedHeight(18)
        self.live_progress_bar.setRange(0,100);self.live_progress_bar.setValue(0)
        self.live_progress_bar.setFormat('Chưa có tác vụ')
        shell_layout.addLayout(row(self.project_progress_label,self.project_progress_bar))
        shell_layout.addLayout(row(self.live_progress_label,self.live_progress_bar))
        shell_layout.addWidget(self.tabs,1)
        from PySide6.QtWidgets import QScrollArea
        self.workspace_scroll=QScrollArea() if legacy_workspace else None
        if legacy_workspace:
            self.workspace_scroll.setWidgetResizable(True);self.workspace_scroll.setWidget(shell);self.setCentralWidget(self.workspace_scroll)
        else:self.setCentralWidget(shell)
        self.make_projects()
        self.make_script()
        self.make_master('characters','03. NHÂN VẬT')
        self.make_master('environments','04. BỐI CẢNH')
        self.make_director()
        self.make_muse()
        self.make_qc()
        self.make_editor()
        self.make_final()
        self.make_settings()
        self.install_canvas_workspace() if legacy_workspace else self.install_r8_workspace()
        if not legacy_workspace:
            from .hf13_ui import Shell
            shell_layout.removeWidget(self.tabs);self.hf12_shell=Shell(self,self.tabs);shell_layout.addWidget(self.hf12_shell,1)
            self.tabs.tabBar().hide()

        from . import hf14_policy as _hp
        self.refresh_projects(_hp.read(APP_HOME/'hf16_ui_session.json').get('project_id'))
        if self.r8:self.r8.refresh(True)
        self.global_tasks=QLabel('LIVE TASKS · Chưa có tác vụ');self.global_tasks.setTextFormat(Qt.TextFormat.PlainText);self.global_tasks.setWordWrap(True);self.global_tasks.setMaximumWidth(430);self.global_tasks.setMaximumHeight(22);self.statusBar().addPermanentWidget(self.global_tasks,1)
        self.global_tasks_toggle=QPushButton('LIVE ▾');self.global_tasks_toggle.setCheckable(True);self.global_tasks_toggle.setChecked(False);self.global_tasks.hide();self.global_tasks_toggle.toggled.connect(self.global_tasks.setVisible);self.statusBar().addPermanentWidget(self.global_tasks_toggle)
        self.statusBar().showMessage(release_label()+' • Python 3.12 • ZIP 7.0 / Workflow V8.6')
        self.auto_timer=QTimer(self)
        self.auto_timer.timeout.connect(self.auto_collect_tick)
        self.auto_timer.timeout.connect(lambda:self.safe(self.r7_auto_tick))
        self.auto_timer.start(18000)
        self.progress_timer=QTimer(self)
        self.progress_timer.timeout.connect(self.refresh_progress)
        self.progress_timer.start(2000)
        self.review_timer=QTimer(self)
        self.review_timer.timeout.connect(self.review_tick)
        self.review_timer.start(30000)
        self._review_thread=None
        self.review_tick()
        self.skill_timer=QTimer(self);self.skill_timer.timeout.connect(lambda:self.safe(self.skill_resume_tick));self.skill_timer.start(15000)
        self.refresh_progress()
    def install_canvas_workspace(self):
        from .canvas_ui import Canvas
        self.legacy_pages=[self.tabs.widget(i) for i in range(self.tabs.count())]
        names=[self.tabs.tabText(i) for i in range(self.tabs.count())]
        while self.tabs.count():self.tabs.removeTab(0)
        project=QTabWidget();project.addTab(self.legacy_pages[0],'Thông tin phim');project.addTab(self.legacy_pages[1],'Kịch bản & ZIP')
        production=QTabWidget();self.canvas=Canvas(self);production.addTab(self.canvas,'Canvas trực quan')
        advanced=QTabWidget()
        for i in range(2,7):advanced.addTab(self.legacy_pages[i],names[i].split('. ',1)[-1])
        production.addTab(advanced,'Chi tiết kỹ thuật')
        editor=QTabWidget();editor.addTab(self.legacy_pages[7],'Dựng cảnh');editor.addTab(self.legacy_pages[8],'Xuất tập & phụ đề')
        self.workspace_groups=(project,production,advanced,editor)
        self.tabs.addTab(project,'01. DỰ ÁN');self.tabs.addTab(production,'02. CANVAS STUDIO');self.tabs.addTab(editor,'03. DỰNG PHIM');self.tabs.addTab(self.legacy_pages[9],'04. CÀI ĐẶT')
        self.tabs.currentChanged.connect(lambda _:self.safe(self.canvas.refresh))
        from .studio_theme import apply_theme
        apply_theme(self,'dark')
        production.currentChanged.connect(lambda i:self.safe(self.canvas.refresh) if i==0 else None)
        self.canvas_timer=QTimer(self);self.canvas_timer.timeout.connect(self.canvas_periodic_refresh);self.canvas_timer.start(5000)
    def install_r8_workspace(self):
        from .canvas_ui import Canvas
        from .r8_ui import Workspace
        self.legacy_pages=[self.tabs.widget(i) for i in range(self.tabs.count())]
        names=[self.tabs.tabText(i) for i in range(self.tabs.count())]
        while self.tabs.count():self.tabs.removeTab(0)
        project=QTabWidget();project.addTab(self.legacy_pages[0],'Thông tin phim')
        simple=QWidget();layout=QVBoxLayout(simple)
        layout.addWidget(label('Xuất yêu cầu cho ChatGPT Workflow V8.6 Cinema Intelligence Pro. Nhập ZIP kết quả để Tool tự kiểm tra và áp dụng kịch bản.'))
        def export():
            self.task_type.setCurrentText('PRODUCTION_PACKAGE');self.task_note.setText(self.r8_note.text());self.do_export_request()
        a=QPushButton('XUẤT REQUEST CHO GPT');a.setProperty('primary',True);a.clicked.connect(lambda:self.safe(export));layout.addWidget(a)
        self.r8_note=QLineEdit();self.r8_note.setPlaceholderText('Ghi chú kịch bản (lưu theo dự án / REV)');layout.addWidget(self.r8_note)
        self.r8_note.editingFinished.connect(lambda:self.safe(self.save_creative_note))
        from .character_design_ui import open_dialog
        design_btn=QPushButton('THIẾT KẾ NHÂN VẬT — TRANG PHỤC / GIỌNG (Hz)');design_btn.clicked.connect(lambda:self.safe(lambda:open_dialog(self,APP_HOME)));layout.addWidget(design_btn)
        b=QPushButton('NHẬP KỊCH BẢN ZIP');b.setProperty('primary',True);b.clicked.connect(lambda:self.safe(self.r8_import));layout.addWidget(b)
        self.r8_auto_import=QCheckBox('Sau DUYỆT KỊCH BẢN → tự tạo Master → duyệt đủ → tự sản xuất phim');self.r8_auto_import.setChecked(False);layout.addWidget(self.r8_auto_import)
        self.r8_script_status=label('Chưa có kịch bản');layout.addWidget(self.r8_script_status)
        from .gpt_gateway_ui import GatewayPanel
        self.gpt_panel=GatewayPanel(self,APP_HOME);layout.addWidget(self.gpt_panel);layout.addStretch()
        from .hf16_adaptive_ui import ResearchPanel,ProjectReadout
        pg=QWidget();pgl=QVBoxLayout(pg);pgl.setContentsMargins(8,8,8,8)
        sp=QSplitter(Qt.Horizontal);sp.setChildrenCollapsible(False);pgl.addWidget(sp,1)
        left=QScrollArea();left.setWidgetResizable(True);left.setWidget(simple);sp.addWidget(left)
        right=QWidget();rl=QVBoxLayout(right);rl.setContentsMargins(4,0,4,0);self.p3_gateway_readout=ProjectReadout(self);rl.addWidget(self.p3_gateway_readout);self.p3_gateway_research=ResearchPanel(self);rl.addWidget(self.p3_gateway_research,1);sp.addWidget(right);sp.setStretchFactor(0,2);sp.setStretchFactor(1,3);sp.setSizes([520,780]);project.addTab(pg,'Kịch bản GPT / Gateway')
        from .hf14_ui import Screenplay
        self.hf14_screenplay=Screenplay(self)
        project.addTab(self.hf14_screenplay,'ĐỌC & DUYỆT KỊCH BẢN')
        project.currentChanged.connect(lambda *_:self.hf14_screenplay.refresh())
        self.canvas=Canvas(self);self.canvas.set_simple(True)
        self.r8=Workspace(self,APP_HOME,self.canvas)
        advanced=QTabWidget();advanced.addTab(self.legacy_pages[1],'Kịch bản nâng cao')
        for i in range(2,9):advanced.addTab(self.legacy_pages[i],names[i].split('. ',1)[-1])
        settings=QTabWidget();settings.addTab(self.legacy_pages[9],'Kết nối & cài đặt');settings.addTab(advanced,'Kỹ thuật nâng cao')
        from .gateway_control_ui import ControlPanel
        self.gateway_control=ControlPanel(self,APP_HOME)
        self.r8_settings=settings;self.r8_advanced=advanced
        for page,name in [(project,'01. DỰ ÁN'),(self.r8.master,'02. MASTER'),(self.r8.production,'03. SẢN XUẤT'),(self.r8.final,'04. PHIM HOÀN CHỈNH'),(settings,'05. CÀI ĐẶT'),(self.gateway_control,'06. GPT2API')]:self.tabs.addTab(page,name)
        self.workspace_groups=(project,None,advanced,None)
        from .studio_theme import apply_theme
        apply_theme(self,'dark')
        self.tabs.currentChanged.connect(lambda _:self.safe(self.r8_refresh))
        self.canvas_timer=QTimer(self);self.canvas_timer.timeout.connect(self.canvas_periodic_refresh);self.canvas_timer.start(5000)
        self.live_progress_label.hide();self.live_progress_bar.hide()
    def r8_refresh(self):
        if not self.r8:return
        self.r8.refresh();self.canvas.refresh()
        if hasattr(self,'hf14_screenplay'):self.hf14_screenplay.refresh()
        self.r8_script_status.setText(f'Đã có {len(self.store.scenes(self.pid))} cảnh · {len(self.store.shots(self.pid))} Shot' if self.pid else 'Chưa chọn dự án')
    def r8_import(self,path=None,auto_override=None,authorized=False,on_applied=None,source='CHATGPT_WEB',on_rejected=None):
        pid=self.require_pid()
        if self.r8.busy() or self.workers:raise ValueError('Đang có tác vụ; chưa nhập kịch bản mới')
        path=path or choose_file(self,'Chọn PRODUCTION_PACKAGE.zip','ZIP (*.zip)')
        if not path:return
        auto=self.r8_auto_import.isChecked() if auto_override is None else bool(auto_override)
        if auto and not authorized and not self.confirm('Sau import hợp lệ, chờ bạn duyệt kịch bản; sau đó tự gửi Muse tạo Master nháp; khi duyệt đủ sẽ tự tạo phim. Tối đa 10 lần tạo mỗi tài nguyên; không gửi lại job chưa rõ kết quả. Bạn đồng ý?'):return
        from .cp07_studio_candidate import owner_path
        candidate=owner_path(self.store.path.parent,pid).exists()
        allow_local_repair=False if candidate else (bool(getattr(self,'gpt_panel',None) and self.gpt_panel.auto_repair.isChecked()) if source in ('GPT2API','MUSE2API') else self.confirm('Cho phép tự sửa cấu trúc Master nếu xác định chắc chắn? Không gọi GPT, không sửa sáng tạo.'))
        def work(report):
            local=Store(self.store.path,recover_progress=False)
            from .production_control import audit_plan,report_zip
            from .production import inspect_production_zip
            from .media import file_sha256
            rows=[];digest='';actual=path
            try:
                if allow_local_repair:
                    from .hf11_repair import prepare_import
                    actual=prepare_import(local,pid,path,source,report)
                digest=file_sha256(actual)
                inspect_production_zip(actual,progress=report,audit=lambda m,p,r:rows.extend(audit_plan(local,pid,m,p,r)))
                if any(x['status']=='FAIL' for x in rows):raise ValueError('Checklist độc lập chưa đạt')
                prop=import_result(local,actual,source,progress=report,expected_pid=pid,repair_episode=True)
                staged=local.one('SELECT data FROM proposals WHERE id=? AND project_id=?',(prop,pid));data=json.loads(staged['data'])
                if data.get('workflow_version')!='7.0' or data.get('_production_source',{}).get('version')!='3.0':raise ValueError('R8 yêu cầu PRODUCTION_PACKAGE V7 schema 3.0')
                local.apply_proposal(pid,prop)
                rows.append({'code':'STRICT_VALIDATOR','status':'PASS','detail':'Native validation and apply completed'})
            except Exception as ex:
                dest=report_zip(local,pid,rows,'REJECTED',digest,str(ex),source_path=actual)
                from .progress import clean_progress_detail
                with local.transaction():local._event(pid,'HF11_IMPORT_ERROR',clean_progress_detail(ex))
                raise ValueError('IMPORT chưa đạt. Gửi ZIP báo cáo cho GPT: '+str(dest)) from ex
            else:
                try:return str(report_zip(local,pid,rows,'APPLIED',digest,source_path=actual))
                except OSError:return 'Đã áp dụng; chưa ghi được ZIP báo cáo (kiểm tra ổ đĩa/quyền ghi).'
            finally:local.close()
        def done(out):
            if on_applied:on_applied()
            self.refresh_all();self.r8_refresh()
            from . import hf14_policy as hp
            hp.write(APP_HOME/'hf14'/pid/'script_pending.json',{'auto_after_review':bool(auto)})
            self.r8.auto_queue.pop(pid,None)
            from .r8_engine import atomic_json
            from .cp07_ufs_auto import enabled,accept_import
            from .cp07_studio_candidate import owner_path,read_owner
            if authorized and auto and owner_path(self.store.path.parent,pid).is_file() and enabled(read_owner(self.store.path.parent,pid)):
                accept_import(self.store,pid)
                phase=self.r8.auto_state(pid).get('phase')
                if phase=='importing':
                    self.r8.set_auto(pid,'film')
                    self.statusBar().showMessage('AUTO A–Z · Kịch bản qua kiểm định; tiếp tục sản xuất.',15000)
                else:
                    self.r8.set_auto(pid,'hold')
                    self.statusBar().showMessage('AUTO A–Z · Kịch bản đã nhập; giữ trạng thái tạm dừng.',15000)
                return
            atomic_json(self.r8.auto_path(pid),{'enabled':False,'phase':'script_review'})
            self.hf14_screenplay.refresh(True);self.workspace_groups[0].setCurrentWidget(self.hf14_screenplay)
            self.info('Đã nhập hợp lệ. Đọc và duyệt kịch bản trước khi tạo Master.\nBáo cáo: '+out)
        self.tracked_worker('ZIP_APPLY','Nhập và kiểm tra kịch bản',pid,work,done,fail=on_rejected)
    def set_r8_busy(self,busy):
        if not self.r8:return
        # Project edits / legacy manual Muse calls cannot race the production worker.
        for i in (0,4):self.tabs.setTabEnabled(i,not busy)
        if busy and self.tabs.currentIndex() in (0,4):self.tabs.setCurrentIndex(2)
    def r8_busy(self):return bool(self.r8 and self.r8.busy())
    def canvas_periodic_refresh(self):
        if self.legacy_workspace:
            if self.tabs.currentIndex()!=1 or self.workspace_groups[1].currentIndex()!=0:return
        elif self.tabs.currentIndex()!=2:return
        try:self.canvas.refresh()
        except Exception as ex:
            from . import crash_trace
            crash_trace.record('periodic_refresh_error',error_type=type(ex).__name__)
            self.statusBar().showMessage('Canvas chưa làm mới được; xem chẩn đoán hoặc bấm Làm mới',10000)
    def open_legacy(self,i):
        if not self.legacy_workspace:
            if self.r8_busy():return
            if i==0:self.tabs.setCurrentIndex(0);self.workspace_groups[0].setCurrentIndex(0)
            elif i==9:self.tabs.setCurrentIndex(4);self.r8_settings.setCurrentIndex(0)
            else:self.tabs.setCurrentIndex(4);self.r8_settings.setCurrentIndex(1);self.r8_advanced.setCurrentIndex(i-1)
            return
        project,production,advanced,editor=self.workspace_groups
        if i<2:self.tabs.setCurrentIndex(0);project.setCurrentIndex(i)
        elif i<7:self.tabs.setCurrentIndex(1);production.setCurrentIndex(1);advanced.setCurrentIndex(i-2)
        elif i<9:self.tabs.setCurrentIndex(2);editor.setCurrentIndex(i-7)
        else:self.tabs.setCurrentIndex(3)
    def progress_begin(self,category,label,item_id='',account_id='',work_id=None):
        existing=self.store.one('SELECT work_id FROM workflow_progress WHERE work_id=?',(work_id,)) if work_id else None
        if existing:
            wid=work_id
        else:
            wid=self.store.start_progress(self.pid or '',category,label,item_id,account_id,work_id=work_id)
        self.store.set_progress(wid,stage='Khởi tạo',state='RUNNING',clear_percent=True)
        self.refresh_progress()
        return wid

    def progress_update(self,wid,stage,state='RUNNING',done=None,total=None,detail=None,clear_percent=False):
        kwargs={'stage':stage,'state':state,'detail':detail,'clear_percent':clear_percent}
        if done is not None and total is not None:kwargs.update(done=done,total=total)
        self.store.set_progress(wid,**kwargs)
        self.refresh_progress()

    def progress_done(self,wid,stage='Đã hoàn thành'):
        self.store.set_progress(wid,stage=stage,state='DONE')
        self.refresh_progress()

    def progress_failed(self,wid,reason,unknown=False):
        # Network timeouts after sending a Muse request are UNKNOWN, not safe to retry.
        status='INTERRUPTED' if unknown else 'FAILED'
        self.store.set_progress(wid,stage='Chưa rõ kết quả' if unknown else 'Gặp lỗi',
                                state=status,detail=str(reason)[:350])
        self.refresh_progress()

    def tracked_worker(self,category,label,item_id,fun,done,fail=None,account_id='',work_id=None,finish_mode='done'):
        """Background work must never use the UI's SQLite connection off-thread.

        fun(report) calls report(stage, processed, total, detail) on the worker thread.
        Qt queued signals bring progress updates back to the main UI thread.
        """
        if work_id and not self.store.one('SELECT work_id FROM workflow_progress WHERE work_id=?',(work_id,)):
            job=self.store.one('SELECT project_id FROM muse_jobs WHERE id=?',(work_id,))
            if job:self.store.start_progress(job['project_id'],category,label,item_id,account_id,work_id=work_id)
        wid=self.progress_begin(category,label,item_id,account_id,work_id=work_id)
        w=None
        def work():
            previous={'stage':'','pct':None,'sent':0.0}
            def report(stage,completed=None,total=None,detail=None):
                # Reduce SQLite/UI writes during large media downloads.
                # Still emit stage boundaries and the terminal event.
                pct=units_percent(completed,total) if total else None
                now=time.monotonic()
                if (stage==previous['stage'] and pct==previous['pct'] and
                        now-previous['sent']<0.9 and pct!=100):
                    return
                previous.update(stage=stage,pct=pct,sent=now)
                w.changed.emit({'stage':stage,'done':completed,'total':total,'detail':detail})
            return fun(report)
        w=Worker(work,self)
        self.workers.add(w)
        def update(msg):
            try:self.progress_update(wid,msg['stage'],done=msg['done'],total=msg['total'],detail=msg['detail'])
            except Exception as ex:self.statusBar().showMessage('Lỗi ghi tiến độ: '+str(ex)[:100])
        def ok(result):
            try:
                done(result)
                if finish_mode=='remote':
                    self.progress_update(wid,'Muse2API đã nhận yêu cầu; chờ Muse xử lý',
                                         state='WAITING_REMOTE',detail='API không cung cấp % thời gian tạo',clear_percent=True)
                elif category=='GPT2API' and isinstance(result,dict) and result.get('state')=='RESEARCH_BLOCKED':
                    self.progress_update(wid,'Chặn biên kịch — thiếu bằng chứng',state='FAILED',detail='RESEARCH_INSUFFICIENT',clear_percent=True)
                else:self.progress_done(wid)
            except Exception as ex:
                self.progress_failed(wid,ex)
                self.error(ex)
        def failed(message):
            self.progress_failed(wid,message,unknown=category in ('MUSE_SUBMIT','MUSE_IMAGE'))
            if fail:
                try:fail(message)
                except Exception as ex:self.error(ex)
            else:self.error(message)
        w.changed.connect(update)
        w.done.connect(ok)
        w.failed.connect(failed)
        w.finished.connect(lambda worker=w:self.workers.discard(worker))
        w.start()
        return wid

    def refresh_progress(self):
        try:
            metrics=project_milestones(self.store,self.pid)
            pct=metrics['percent']
            self.project_progress_label.setText('DỰ ÁN • '+metrics['detail'])
            self.project_progress_bar.setValue(pct if pct is not None else 0)
            self.project_progress_bar.setFormat((str(pct)+'% mốc hoàn tất') if pct is not None else 'Chưa có dữ liệu')
            if hasattr(self,'global_tasks'):
                from .hf16_fix01 import active_tasks
                allrows,total=active_tasks(self.store)
                lines=[f"{r['category']} · {r['label']} · {r['stage']}"+(f" · Muse {r['account_id']}" if r.get('account_id') else '') for r in allrows]
                if hasattr(self,'gpt_panel') and self.gpt_panel.active and not self.gpt_panel.inflight:
                    rec=self.gpt_panel.record(self.gpt_panel.active) or {}
                    if rec.get('state') in ('QUEUED','RUNNING','SUBMIT_PENDING','REPAIR_SUBMIT_PENDING'):
                        lines.insert(0,'GPT · '+str(rec.get('model',''))+' · '+str(rec.get('effort',''))+' · '+rec['state']+' (checkpoint)')
                lines=[x[:150] for x in lines[:3]];txt='LIVE TASKS · '+str(total)+' đang chạy/chờ · Chi tiết: Live Monitor';self.global_tasks.setToolTip('\n'.join(lines))
                if self.global_tasks.text()!=txt:self.global_tasks.setText(txt)
            rows=self.store.progress_rows(self.pid or '',50)
            active=next((r for r in rows if r['state'] in ('RUNNING','WAITING_REMOTE','WAITING_APPROVAL','QUEUED')),None)
            current=active or (rows[0] if rows else None)
            show_hf15=bool(active and active['category']=='HF15_AUTO')
            self.live_progress_label.setVisible(show_hf15);self.live_progress_bar.setVisible(show_hf15)
            if not current:
                self.live_progress_bar.setRange(0,100);self.live_progress_bar.setValue(0)
                self.live_progress_bar.setFormat('Chưa có tác vụ')
                self.live_progress_label.setText('Tác vụ hiện tại: chưa có')
            else:
                self.live_progress_label.setText(
                    f"{current['label']} • {current['item_id']} • {current['stage']} • {STATE_LABELS.get(current['state'],current['state'])}"+
                    (f" • Muse: {current['account_id']}" if current['account_id'] else '')+
                    (f" • {current['detail']}" if current['detail'] else ''))
                if current['percent'] is None:
                    if current['state'] in ('RUNNING','WAITING_REMOTE'):
                        self.live_progress_bar.setRange(0,0)
                    else:self.live_progress_bar.setRange(0,100);self.live_progress_bar.setValue(0)
                    self.live_progress_bar.setFormat('Chưa có % đo được')
                else:
                    self.live_progress_bar.setRange(0,100)
                    self.live_progress_bar.setValue(current['percent'])
                    self.live_progress_bar.setFormat('%p% • '+('theo tệp/mốc' if current['total_units'] else 'đo từ công việc'))
            if hasattr(self,'progress_table'):
                items=[]
                for x in rows:
                    items.append({'label':x['label'],'item':x['item_id'],'account':x['account_id'],
                                  'stage':x['stage'],'state':STATE_LABELS.get(x['state'],x['state']),
                                  'percent':(str(x['percent'])+'%' if x['percent'] is not None else '—'),
                                  'count':(str(x['done_units'])+'/'+str(x['total_units']) if x['total_units'] else '—'),
                                  'updated':__import__('app.hf16_adaptive_ui',fromlist=['vn_time']).vn_time(x['updated_at'])})
                if getattr(self,'_p3_progress_rows',None)!=items:
                    self._p3_progress_rows=items;scroll=self.progress_table.verticalScrollBar();pos=scroll.value()
                    fill_table(self.progress_table,items,['label','item','account','stage','state','percent','count','updated']);scroll.setValue(pos)
            for attr in ('p3_project_readout','p3_gateway_readout','p3_project_research','p3_gateway_research'):
                widget=getattr(self,attr,None)
                if widget:widget.refresh()
        except Exception as ex:
            self.statusBar().showMessage('Không cập nhật được tiến độ: '+str(ex)[:140],8000)

    def run_worker(self,fun,on_success):
        """Track legacy background actions that have no measurable percentage.

        Never invent a numeric percent for Gemini/Gateway/Proxy requests.
        """
        import inspect
        caller=inspect.currentframe().f_back.f_code.co_name
        labels={
            'do_gemini':('GEMINI','Gemini biên kịch'),
            'do_refresh_accounts':('ACCOUNT_POOL','Tải danh sách Muse Account Pool'),
            'do_proxy_test':('PROXY_TEST','Kiểm tra Proxy HTTP/IP'),
            'do_proxy_save':('PROXY_SAVE','Lưu proxy Muse'),
            'do_account_test':('MUSE_SESSION','Kiểm tra phiên Muse'),
            'do_verify_muse':('MUSE_GATEWAY','Kiểm tra Muse2API gateway'),
            'do_import_proxy_csv':('PROXY_IMPORT','Nhập proxy hàng loạt'),
        }
        category,label=labels.get(caller,('BACKGROUND_TASK','Tác vụ nền '+caller))
        return self.tracked_worker(category,label,caller,lambda report:fun(),on_success)
    def review_tick(self):
        # Read existing ledgers in an independent read-only SQLite connection.
        # Never share a GUI-thread Store with the review worker.
        from . import ai_review_sync as review
        import threading
        if review._current is None or (self._review_thread and self._review_thread.is_alive()):return
        ctx=review._current;db=self.store.path
        def collect():
            try:ctx.collect(db)
            except Exception as ex:
                from . import crash_trace
                crash_trace.record('review_collection_unavailable',error_type=type(ex).__name__)
        self._review_thread=threading.Thread(target=collect,name='AIReviewCollector',daemon=True)
        self._review_thread.start()
    def error(self,ex):
        from .ai_review_sync import record_exception
        record_exception(ex)
        QMessageBox.critical(self,'Không thể thực hiện',str(ex)[:1200])
        self.statusBar().showMessage('Lỗi: '+str(ex)[:120],12000)
    def safe(self,fn):
        try:return fn()
        except Exception as ex:self.error(ex)
    def info(self,msg):QMessageBox.information(self,'HungPV Movie Studio',str(msg))
    def confirm(self,msg):return QMessageBox.question(self,'Xác nhận',msg,QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes
    def require_pid(self):
        if not self.pid:raise ValueError('Hãy tạo/chọn dự án ở Tab 01')
        return self.pid
    def choose_path(self,suggested,filter='ZIP (*.zip)'):
        kind='backups' if filter.startswith('SQLite') else 'logs' if any(x in suggested.casefold() for x in ('diagnostic','log')) else 'exports'
        return pick_export_file(self,self.store.path.parent,'Lưu file',suggested,filter,kind)
    def make_projects(self):
        w=QWidget();v=QVBoxLayout(w)
        v.addWidget(label('CẤU HÌNH TẠO PHIM MỚI — không thay đổi dự án đang chọn.'))
        self.project_selector=combo([])
        self.project_selector.currentIndexChanged.connect(self.change_project)
        
        from .cp07_ufs_setup_ui import SkillFirst
        self.ufs_first=SkillFirst(self,home=self.store.path.parent,store=self.store);skill_group=QGroupBox('00  •  CHỌN SKILL TRƯỚC KHI NHẬP Ý TƯỞNG');sv=QVBoxLayout(skill_group);sv.addWidget(self.ufs_first);v.addWidget(skill_group)
        self.ufs_first.setEnabled(not self.legacy_workspace)
        f=QFormLayout();self.project_title=QLineEdit();self.project_title.setPlaceholderText('Tên phim mới')
        self.project_idea=QPlainTextEdit();self.project_idea.setPlaceholderText('Kể ý tưởng phim của bạn. Có thể chỉ một câu.');self.project_idea.setMinimumHeight(140)
        self.input_source=QComboBox()
        for title,key in [('Ý tưởng','IDEA'),('Truyện / tiểu thuyết','STORY'),('Kịch bản','SCRIPT')]:self.input_source.addItem(title,key)
        f.addRow('Nguồn nội dung',self.input_source)
        import_doc=QPushButton('Nhập một hoặc nhiều tài liệu TXT / MD / DOCX / PDF')
        def load_doc():
            from .hf16_fix01l_input import read_documents
            from PySide6.QtWidgets import QFileDialog
            paths,_=QFileDialog.getOpenFileNames(self,'Chọn tài liệu (thứ tự tên chương)','','Documents (*.txt *.md *.docx *.pdf)')
            if not paths:return
            text=read_documents(paths)
            if self.project_idea.toPlainText().strip() and not self.confirm('Thay nội dung đang nhập bằng tài liệu đã chọn? Dự án đã lưu không thay đổi.'):return
            self.project_idea.setPlainText(text)
        import_doc.clicked.connect(lambda:self.safe(load_doc));f.addRow(import_doc)
        f.addRow(label('Nhiều file được xếp theo tên chương, xem/sửa lại thứ tự trong ô nội dung. Tổng tối đa 200.000 ký tự; chưa tự chia truyện dài.'))
        from .hf16_genres import choices
        self.project_genre=QComboBox()
        for title,key in choices():self.project_genre.addItem(title,key)
        f.addRow('Thể loại nội dung',self.project_genre)
        self.project_mode=combo(MUSES);self.project_mode.setCurrentText('ANIMATED_REELS')
        self.project_style=combo(VISUAL_STYLES)
        self.project_style.setEditable(True)
        self.project_style.setCurrentText('Hoạt hình 3D điện ảnh')
        self.project_lang=QComboBox()
        for name,code in DIALOGUE_LANGUAGES:self.project_lang.addItem(f'{name} ({code})',code)
        self.project_lang.setCurrentIndex(0)
        self.dialogue_mode=QComboBox()
        for text,value in [('Ưu tiên nhiều thoại — linh hoạt','rich'),('Tự động theo nội dung — khuyến nghị','auto'),('Cân bằng thoại và hình ảnh','normal'),('Thuyết minh / AFF','narration'),('Không thoại','silent')]:self.dialogue_mode.addItem(text,value)
        self.dialogue_mode.setCurrentIndex(self.dialogue_mode.findData('auto'))
        self.project_sub=QComboBox()
        for name,code in SUBTITLE_OPTIONS:self.project_sub.addItem(name,code)
        self.project_aspect=combo(['9:16','16:9','1:1','2.39:1'])
        self.project_ep=QSpinBox();self.project_ep.setRange(1,1000);self.project_ep.setValue(1)
        self.project_dur=QSpinBox();self.project_dur.setRange(10,20000);self.project_dur.setValue(60);self.project_dur.setSuffix(' giây/tập')
        for name,widget in [('Tên phim',self.project_title),('Nội dung nguồn',self.project_idea),('Sản phẩm phim / video',self.project_mode),
                            ('Phong cách',self.project_style),('Ngôn ngữ thoại',self.project_lang),('Chế độ thoại',self.dialogue_mode),('Phụ đề',self.project_sub),
                            ('Tỷ lệ khung hình',self.project_aspect),('Số tập',self.project_ep),('Thời lượng mỗi tập',self.project_dur)]:f.addRow(name,widget)
        group=QGroupBox('01  •  Ý TƯỞNG & ĐỊNH DẠNG PHIM');group.setLayout(f);v.addWidget(group)
        self.hf12_buffer=QSpinBox();self.hf12_buffer.setRange(0,100);self.hf12_buffer.setValue(33);self.hf12_buffer.setSuffix(' %');self.hf12_duration=label('');f.addRow('Dự phòng quay nguồn — chỉ luồng cũ',self.hf12_buffer);f.addRow('Thời lượng dự kiến',self.hf12_duration)
        def buffer_preview(*_):
            from .hf12_director import duration_plan
            d=duration_plan(self.project_dur.value(),100/3 if self.hf12_buffer.value()==33 else self.hf12_buffer.value());self.hf12_duration.setText(f"CP07 Smart: mục tiêu {d['target_seconds']}s, AI quyết định nguồn. Luồng cũ: nguồn dự kiến {d['source_seconds']}s, dư {d['reserve_seconds']}s.")
        self.project_dur.valueChanged.connect(buffer_preview);self.hf12_buffer.valueChanged.connect(buffer_preview);buffer_preview()
        self.director_options=QGroupBox('02  •  ĐẠO DIỄN NÂNG CAO (tùy chọn)');self.director_options.setCheckable(True);self.director_options.setChecked(False);df=QFormLayout(self.director_options)
        self.director_emotion=QComboBox();self.director_emotion.addItems(['AUTO','Cảm động','Hồi hộp','Kịch tính','Hài hước','Bí ẩn','Truyền cảm hứng']);df.addRow('Cảm xúc',self.director_emotion)
        self.director_ending=QComboBox();self.director_ending.addItems(['AUTO','Bất ngờ','Có hậu','Bi kịch','Kết thúc mở','Gợi mở tập sau']);df.addRow('Kết thúc',self.director_ending)
        self.director_freedom=QComboBox();self.director_freedom.addItems(['Tự do sáng tạo','Phát triển có kiểm soát','Bám sát ý tưởng']);df.addRow('Quyền sáng tạo',self.director_freedom)
        self.director_extra=QPlainTextEdit();self.director_extra.setPlaceholderText('Bối cảnh, giọng vùng miền, yêu cầu đặc biệt...');self.director_extra.setMaximumHeight(90);df.addRow('Yêu cầu',self.director_extra);v.addWidget(self.director_options)
        def show_advanced(checked):
            for i in range(df.count()):
                widget=df.itemAt(i).widget()
                if widget:widget.setVisible(checked)
        self.director_options.toggled.connect(show_advanced);show_advanced(False)
        v.addWidget(label('GPT tự thiết kế nhân vật, cảnh, Shot, thoại và prompt. Tỷ lệ thoại là định hướng nghệ thuật. GPT2API V7: tiếng Việt, Anh Mỹ hoặc không thoại.'))
        b=QPushButton('TẠO DỰ ÁN');b.clicked.connect(lambda:self.safe(self.create_project))
        suggest=QPushButton('GỢI Ý PHONG CÁCH THEO CHỦ ĐỀ (QUY TẮC CỤC BỘ)')
        suggest.clicked.connect(lambda:self.safe(self.do_suggest_style))
        v.addLayout(row(b,suggest))
        v.addStretch()
        form_scroll=QScrollArea();form_scroll.setWidgetResizable(True);form_scroll.setWidget(w)
        from .hf16_adaptive_ui import ProjectReadout,ResearchPanel
        main=QWidget();outer=QVBoxLayout(main);outer.setContentsMargins(8,8,8,8)
        top=QHBoxLayout();top.addWidget(label('DỰ ÁN ĐANG LÀM'));top.addWidget(self.project_selector,1);outer.addLayout(top)
        split=QSplitter(Qt.Horizontal);split.setChildrenCollapsible(False);outer.addWidget(split,1);split.addWidget(form_scroll)
        right=QWidget();rv=QVBoxLayout(right);rv.setContentsMargins(4,0,4,0)
        self.project_summary=label('');rv.addWidget(self.project_summary)
        self.p3_project_readout=ProjectReadout(self);rv.addWidget(self.p3_project_readout)
        edit=QPushButton('Cấu hình thoại');edit.clicked.connect(lambda:self.safe(self.r7_change_policy))
        speech=QPushButton('Thống kê thoại');speech.clicked.connect(lambda:self.safe(self.r7_coverage_report))
        delete_btn=QPushButton('Xóa dự án…');delete_btn.setToolTip('Xóa bản ghi sau hai lần xác nhận, có sao lưu.');delete_btn.clicked.connect(lambda:self.safe(self.do_delete_project))
        rv.addLayout(row(edit,speech,delete_btn));self.r7_policy_label=label('');rv.addWidget(self.r7_policy_label)
        vertical=QSplitter(Qt.Vertical);vertical.setChildrenCollapsible(False);rv.addWidget(vertical,1)
        self.p3_project_research=ResearchPanel(self);vertical.addWidget(self.p3_project_research)
        log=QWidget();lv=QVBoxLayout(log);lv.setContentsMargins(0,0,0,0);lv.addWidget(label('NHẬT KÝ TIẾN ĐỘ · giờ Việt Nam · không ước đoán %'))
        self.progress_table=table(['Công việc','Đối tượng','Muse','Bước đang làm','Trạng thái','%','Đã xử lý','Cập nhật']);self.progress_table.setMinimumHeight(90);lv.addWidget(self.progress_table,1)
        vertical.addWidget(log);vertical.setStretchFactor(0,2);vertical.setStretchFactor(1,2)
        split.addWidget(right);split.setStretchFactor(0,2);split.setStretchFactor(1,3);split.setSizes([480,720]);self.tabs.addTab(main,'01. DỰ ÁN')
    def create_project(self,*,skill_first=None):
        idea=self.project_idea.toPlainText().strip()
        if not idea:raise ValueError('Nhập ý tưởng phim trước')
        from .hf16_fix01l_input import project_input
        idea=project_input(self.input_source.currentData(),idea)
        from .hf16_genres import annotate
        idea=annotate(idea,self.project_genre.currentData())
        title=self.project_title.text().strip() or 'Phim mới '+uuid.uuid4().hex[:6].upper()
        if self.director_options.isChecked():
            idea+='\n\nĐỊNH HƯỚNG ĐẠO DIỄN: '+self.director_emotion.currentText()+'; kết thúc: '+self.director_ending.currentText()+'; sáng tạo: '+self.director_freedom.currentText()+'; '+self.director_extra.toPlainText().strip()
        first=skill_first if skill_first is not None else self.ufs_first
        prepared=first.prepare(self.store.path.parent) if not self.legacy_workspace else None
        from .cp07_ufs_batch import count
        if prepared is not None and count(prepared['recipe_inputs'])>1:
            rows=first.batch_rows(prepared,title,idea,self.project_ep.value())
            if rows is None:return
            batch=self.store.create_project_batch(rows,prepared,self.project_mode.currentText(),self.project_style.currentText().strip(),
                self.project_lang.currentData(),self.project_sub.currentData(),self.project_aspect.currentText(),self.project_dur.value(),
                dialogue_mode=self.dialogue_mode.currentData(),buffer_percent=100/3 if self.hf12_buffer.value()==33 else self.hf12_buffer.value())
            self.refresh_projects(select=batch['members'][0]['project_id'])
            self.info('Đã tạo lô '+batch['batch_id']+' · '+str(len(batch['members']))+' bộ / '+str(batch['total_episodes'])+' tập. Chưa gửi AI.')
            return batch['members'][0]['project_id']
        pid=self.store.create_project(title,idea,self.project_mode.currentText(),
              self.project_style.currentText().strip(),self.project_lang.currentData(),self.project_sub.currentData(),self.project_aspect.currentText(),
              self.project_ep.value(),self.project_dur.value(),**({'ufs_setup':prepared} if prepared is not None else {}))
        dialogue_r7.set_policy(self.store,pid,self.dialogue_mode.currentData(),allow_exception=True)
        if not self.legacy_workspace:
            from .hf12_director import configure
            configure(self.store,pid,100/3 if self.hf12_buffer.value()==33 else self.hf12_buffer.value())
            if self.hf12_buffer.value()==100:
                from .hf16_fix01j import configure as configure_j
                configure_j(self.store.path.parent,pid,{'enabled':True,'shot_expansion':True})
        self.refresh_projects(select=pid)
        self.info('Đã tạo dự án '+pid)
        return pid
    def r7_change_policy(self):
        pid=self.require_pid();pol=dialogue_r7.policy(self.store,pid);modes=list(dialogue_r7.MODES)
        dlg=QDialog(self);dlg.setWindowTitle('Chính sách thoại cho REQUEST mới');form=QFormLayout(dlg)
        mode=QComboBox()
        for title,value in zip(['Nhiều thoại','Tự động','Vừa phải','Thuyết minh','Không thoại'],modes):mode.addItem(title,value)
        mode.setCurrentIndex(modes.index(pol['mode']));lo=QSpinBox();hi=QSpinBox()
        for sp in (lo,hi):sp.setRange(0,100);sp.setSuffix('%')
        lo.setValue(pol['target_percent'][0]);hi.setValue(pol['target_percent'][1]);exc=QCheckBox('Cho phép linh hoạt theo nội dung (khuyến nghị); GPT giải thích ngoại lệ');exc.setChecked(pol['allow_coverage_exception'])
        form.addRow('Chế độ',mode);form.addRow('Tối thiểu',lo);form.addRow('Tối đa',hi);form.addRow(exc)
        form.addRow(label('Áp dụng cho REQUEST mới. Đổi cấu hình tăng revision, cần xuất REQUEST mới. Không thay lời thoại đã khóa. Auto = 0–100%; silent = 0%.'))
        def update_mode(reset=True):
            value=mode.currentData();fixed=value in ('auto','silent')
            if reset:
                a,b=dialogue_r7.MODES[value];lo.setValue(a);hi.setValue(b);exc.setChecked(value not in ('auto','silent'))
            for x in (lo,hi,exc):x.setEnabled(not fixed)
        mode.currentIndexChanged.connect(lambda _:update_mode());update_mode(False)
        if pol['language']=='none':mode.setEnabled(False)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel);form.addRow(buttons)
        def accept():
            if lo.value()>hi.value():QMessageBox.warning(dlg,'Tỷ lệ sai','Min không được lớn hơn max.');return
            dlg.accept()
        buttons.accepted.connect(accept);buttons.rejected.connect(dlg.reject)
        if dlg.exec()==QDialog.DialogCode.Accepted:
            dialogue_r7.set_policy(self.store,pid,mode.currentData(),lo.value(),hi.value(),exc.isChecked());self.refresh_all()
    def r7_coverage_report(self):
        pid=self.require_pid();scenes=self.store.scenes(pid);shots=self.store.shots(pid)
        reports=self.store.many('SELECT shot_id,media_hash,prompt_hash,report FROM r7_audio WHERE project_id=?',(pid,))
        def done(rows):
            if self.pid!=pid:return
            dlg=QDialog(self);dlg.setWindowTitle('Thống kê thoại — '+pid);dlg.resize(850,600);v=QVBoxLayout(dlg)
            v.addWidget(label('Dự kiến theo lượng lời ≠ thời gian khai báo ≠ ASR span đo từ video. Chỉ tính video có báo cáo đúng hash. ASR là ước tính, không tự duyệt.'))
            text=QPlainTextEdit();text.setReadOnly(True);parts=[]
            for r in rows:
                fmt=lambda n:'Chưa có' if n is None else f'{n:.2f}%'
                parts.append(f"{r['episode_id']} | Shot V7: {r['planned_known']}/{r['shots']} | Dự kiến: {fmt(r['estimated_percent'])} | Khai báo: {fmt(r['declared_percent'])}\nASR: {fmt(r['asr_percent'])} trên {r['qc_count']}/{r['shots']} Shot ({r['qc_duration']:.1f}s video đã QC)\n"+'Cảnh: '+', '.join(f'{k}: {val:.2f}%' for k,val in r['scene_percent'].items())+'\nMục tiêu lúc nhập: '+(', '.join(f'{a}–{b}%' for a,b in r['target_ranges']) or 'Legacy / không lưu')+'\nShot có timecode dài hơn lượng lời >1s: '+(', '.join(r['short_shots']) or 'Không'))
            text.setPlainText('\n\n'.join(parts) or 'Chưa có Shot.');v.addWidget(text);dlg.exec()
        self.tracked_worker('DIALOGUE_REPORT','Thống kê thoại theo tập/cảnh',pid,lambda report:dialogue_r7.project_coverage(scenes,shots,reports),done)

    def do_suggest_style(self):
        style=suggest_visual_style(self.project_idea.toPlainText())
        self.project_style.setCurrentText(style)
        self.statusBar().showMessage('Gợi ý dựa trên từ khóa, không gọi Gemini/ChatGPT. Bạn có thể đổi.',9000)

    def do_delete_project(self):
        pid=self.require_pid()
        if any(w.isRunning() for w in self.workers) or any(w.isRunning() for w in self.login_workers):
            raise ValueError('Đang có worker hoạt động. Hãy kết thúc trước khi xóa dự án.')
        p=self.store.project(pid)
        if not p:raise ValueError('Không tìm thấy dự án cần xóa')
        message=(f'XÓA DỰ ÁN: {p["title"]}\nID: {pid}\n\n'
                 'Tool sẽ sao lưu SQLite TRƯỚC, rồi xóa dự án, kịch bản, Scene/Shot, '
                 'job, bảng duyệt, ZIP requests trong cơ sở dữ liệu.\n'
                 'KHÔNG xóa ảnh/video/ZIP đã lưu ngoài ổ đĩa.\n'
                 'Không được xóa khi có Muse job còn đang xử lý. Tiếp tục?')
        if not self.confirm(message):return
        typed,ok=QInputDialog.getText(self,'XÁC NHẬN XÓA DỰ ÁN',
            f'Gõ CHÍNH XÁC mã dự án {pid} để xác nhận lần 2:')
        if not ok:return
        if typed.strip()!=pid:
            raise ValueError('Mã xác nhận không khớp. Không xóa dữ liệu.')
        result=self.store.delete_project(pid,APP_HOME/'backups'/'before_project_delete')
        self.refresh_projects()
        self.info('Đã xóa dự án '+pid+' trong SQLite.\n'
                  'Đã sao lưu đầy đủ SQLite tại:\n'+result['database_backup']+'\n'
                  'Không xóa file ảnh, video, ZIP trên ổ đĩa.')

    def refresh_projects(self,select=None):
        items=self.store.projects()
        self.project_selector.blockSignals(True)
        self.project_selector.clear()
        for p in items:self.project_selector.addItem(p['title']+' ('+p['id']+')',p['id'])
        if select:
            idx=self.project_selector.findData(select)
            if idx>=0:self.project_selector.setCurrentIndex(idx)
        self.project_selector.blockSignals(False)
        self.change_project()
    def save_creative_note(self):
        identity=getattr(self,'_creative_note_identity',None)
        if identity and hasattr(self,'r8_note'):
            from .hf16_fix01 import save_note
            save_note(APP_HOME,*identity,self.r8_note.text())
    def change_project(self,*_):
        self.save_creative_note()
        self.pid=self.project_selector.currentData() or ''
        p=self.store.project(self.pid) if self.pid else None
        if hasattr(self,'r8_note'):
            from .hf16_fix01 import read_note
            self._creative_note_identity=(p['id'],p['revision']) if p else None
            self.r8_note.setText(read_note(APP_HOME,*self._creative_note_identity) if p else '')
        self.project_summary.setText((f"ID: {p['id']}  |  {p['mode']}  |  {p['episodes']} tập × {p['target_sec']} giây  |  REV {p['revision']}" if p else 'Chưa có dự án'))
        if self.pid:self.refresh_all()
        else:
            self.r7_policy_label.setText('');self.clear_project_views()
        self.refresh_progress()
        if hasattr(self,'canvas'):self.canvas.refresh()
        if self.r8:self.r8_refresh()

    def clear_project_views(self):
        """Do not leave details of a deleted project visible after selecting none."""
        for name in ('proposal_table','scene_table','shot_table','jobs_table',
                     'qc_table','accounts_table'):
            widget=getattr(self,name,None)
            if widget is not None:widget.setRowCount(0)
        for _kind,items in getattr(self,'masters',{}).items():
            items[0].setRowCount(0)
        for name in ('direct_scene','muse_shot_select','final_episode'):
            widget=getattr(self,name,None)
            if widget is not None:widget.clear()
        for name in ('proposal_text','final_output','logs'):
            widget=getattr(self,name,None)
            if widget is not None:widget.clear()

    def refresh_all(self):
        if not self.pid:return
        for m in ('refresh_script','refresh_masters','refresh_director','refresh_muse','refresh_qc','refresh_editor','refresh_final','refresh_settings'):
            if hasattr(self,m):
                try:getattr(self,m)()
                except Exception as ex:self.statusBar().showMessage(f'{m}: {ex}')
        p=self.store.project(self.pid)
        if p and hasattr(self,'r8_note') and getattr(self,'_creative_note_identity',None)!=(p['id'],p['revision']):
            from .hf16_fix01 import read_note
            self.save_creative_note();self._creative_note_identity=(p['id'],p['revision']);self.r8_note.setText(read_note(APP_HOME,*self._creative_note_identity))
        if p:self.project_summary.setText(f"ID: {p['id']}  |  {p['mode']}  |  {p['episodes']} tập × {p['target_sec']} giây  |  REV {p['revision']}")
        if p:
            pol=dialogue_r7.policy(self.store,self.pid);lo,hi=pol['target_percent']
            self.r7_policy_label.setText(f"REQUEST mới: {pol['mode']} | Mục tiêu {lo}–{hi}% | Ngoại lệ: {'cho phép' if pol['allow_coverage_exception'] else 'không'}")
        self.refresh_progress()
        if hasattr(self,'canvas'):self.canvas.refresh()
        if self.r8:self.r8_refresh()
    def make_script(self):
        w=QWidget();v=QVBoxLayout(w)
        v.addWidget(label('ChatGPT Web: chọn PRODUCTION_PACKAGE để xuất REQUEST.ZIP v3 → Workflow V7 chuẩn bị kịch bản và prompt Muse → Import ZIP → Duyệt. Gemini chỉ hỗ trợ gói JSON văn bản.'))
        top=QHBoxLayout();self.task_type=combo(sorted(TASK_TYPES));self.task_type.setCurrentText('PRODUCTION_PACKAGE');self.gemini_key=QLineEdit();self.gemini_key.setEchoMode(QLineEdit.Password);self.gemini_key.setPlaceholderText('Gemini API key (chỉ trong RAM)')
        self.gemini_model=QLineEdit('gemini-2.5-flash')
        for x in (self.task_type,self.gemini_model,self.gemini_key):top.addWidget(x)
        v.addLayout(top)
        self.task_note=QLineEdit();self.task_note.setPlaceholderText('Ghi chú nhiệm vụ hoặc Scene ID cần sửa (tùy chọn)');v.addWidget(self.task_note)
        a=QPushButton('XUẤT REQUEST.ZIP CHO CHATGPT');a.clicked.connect(lambda:self.safe(self.do_export_request))
        b=QPushButton('IMPORT RESULT.ZIP');b.clicked.connect(lambda:self.safe(self.do_import_result))
        c=QPushButton('GỌI GEMINI API (có thể tính phí)');c.clicked.connect(lambda:self.safe(self.do_gemini))
        v.addLayout(row(a,b,c))
        self.proposal_table=table(['Proposal ID','Request ID','Nguồn','Trạng thái','Ngày'])
        self.proposal_table.itemSelectionChanged.connect(self.preview_proposal)
        v.addWidget(label('ĐỀ XUẤT AI (luôn là bản nháp)'));v.addWidget(self.proposal_table)
        self.proposal_text=QPlainTextEdit();self.proposal_text.setReadOnly(True);v.addWidget(self.proposal_text)
        apply=QPushButton('KIỂM TRA VÀ ÁP DỤNG DỮ LIỆU NHÁP');apply.clicked.connect(lambda:self.safe(self.do_apply_proposal))
        open_docs=QPushButton('MỞ TÀI LIỆU STORY BIBLE / QC / SKILL REPORT')
        open_docs.clicked.connect(lambda:self.safe(self.do_open_package_documents))
        v.addLayout(row(apply,open_docs))
        self.package_doc_select=combo(['script/story_bible.md','script/screenplay.md',
                                       'script/continuity.md','script/audio_plan.md',
                                       'qc/checklist.json','skills/skill_report.json'])
        view_doc=QPushButton('XEM NỘI DUNG TÀI LIỆU ĐÃ NHẬP')
        view_doc.clicked.connect(lambda:self.safe(self.do_view_package_document))
        v.addLayout(row(self.package_doc_select,view_doc))
        self.scene_table=table(['Scene ID','Episode','Tên cảnh','Giây','Gate A/B/C'])
        self.scene_table.itemSelectionChanged.connect(self.show_scene)
        v.addWidget(label('KỊCH BẢN / SCENES'));v.addWidget(self.scene_table)
        self.scene_title=QLineEdit();self.scene_script=QPlainTextEdit();self.scene_script.setFixedHeight(100)
        v.addWidget(self.scene_title);v.addWidget(self.scene_script)
        r=QHBoxLayout();self.scene_episode=QLineEdit('S01E01');self.scene_duration=QSpinBox();self.scene_duration.setRange(1,10800);self.scene_duration.setValue(30)
        r.addWidget(label('Episode:'));r.addWidget(self.scene_episode);r.addWidget(label('Thời lượng giây:'));r.addWidget(self.scene_duration);v.addLayout(r)
        add=QPushButton('Tạo Scene thủ công');add.clicked.connect(lambda:self.safe(self.do_scene_add))
        save=QPushButton('Lưu sửa Scene (thu hồi Gate)');save.clicked.connect(lambda:self.safe(self.do_scene_revise))
        gate=QPushButton('DUYỆT GATE A — KỊCH BẢN');gate.clicked.connect(lambda:self.safe(lambda:self.do_approve('A',self.scene_table)))
        v.addLayout(row(add,save,gate));self.tabs.addTab(w,'02. AI BIÊN KỊCH')
    def refresh_script(self):
        p=self.require_pid()
        props=self.store.proposals(p)
        fill_table(self.proposal_table,props,['id','request_id','source','status','created_at'])
        scenes=self.store.scenes(p)
        rows=[{'id':s['id'],'episode_id':s['episode_id'],'title':s['title'],'duration_sec':s['duration_sec'],
               'gates':'/'.join(x if self.store.gates(s)[x] else '—' for x in ('A','B','C'))} for s in scenes]
        fill_table(self.scene_table,rows,['id','episode_id','title','duration_sec','gates'])
    def do_export_request(self):
        pid=self.require_pid();task=self.task_type.currentText()
        path=self.choose_path(f'{pid}_{task}_REQUEST.zip')
        if not path:return
        user_note=self.task_note.text()
        workflow='V7' if self.store.project(pid)['language'] in ('vi-VN','en-US','none') else 'V6'
        def work(report):
            report('Đóng gói nội dung dự án và ảnh tham chiếu')
            # SQLite instance owned by this worker; UI remains responsive.
            local=Store(self.store.path,recover_progress=False)
            try:return (native.export_request(local,pid,path,user_note,workflow=workflow,skill_v8=(workflow=='V7')) if task=='PRODUCTION_PACKAGE' else export_request(local,pid,task,path,user_note=user_note))
            finally:local.close()
        def done(req):
            wait=self.store.start_progress(pid,'WORKFLOW_WEB','Chờ ChatGPT Workflow trả một ZIP',req)
            self.store.set_progress(wait,stage='REQUEST đã xuất; chờ nhập PRODUCTION_PACKAGE.zip',
                                    state='WAITING_APPROVAL',detail='Không thể đo % tiến độ trong ChatGPT Web')
            self.refresh_all()
            self.info(f'Đã xuất REQUEST.ZIP\n{path}\nMã yêu cầu: {req}\n'
                      f'Nếu chọn PRODUCTION_PACKAGE: chỉ tải ZIP lên ChatGPT Project dùng Workflow {workflow} và gửi. '
                      'Muse sẽ tạo ảnh sau khi import; không cần lời dẫn.')
        self.tracked_worker('ZIP_EXPORT','Xuất REQUEST.ZIP cho Workflow',pid,work,done)
    def do_import_result(self):
        self.require_pid()
        path=choose_file(self,'Chọn RESULT.ZIP / PRODUCTION_PACKAGE.zip','ZIP (*.zip)')
        if not path:return
        pid=self.pid
        repair=self.confirm('Cho phép sửa an toàn EP01 thành S01E01 nếu đây là dự án mới, không có xung đột? Không sửa SHA sai hoặc dữ liệu khác. Chọn Không để nhập kiểm tra nghiêm ngặt.')
        def work(report):
            # Dedicated SQLite connection belongs exclusively to worker thread.
            local=Store(self.store.path,recover_progress=False)
            try:return import_result(local,path,'CHATGPT_WEB',progress=report,expected_pid=pid,repair_episode=repair)
            finally:local.close()
        def done(proposal):
            row=self.store.one('SELECT request_id FROM proposals WHERE id=?',(proposal,))
            reqid=row['request_id'] if row else ''
            waiting=self.store.one('SELECT work_id FROM workflow_progress WHERE category=? AND item_id=? '
                                   'AND state=? ORDER BY created_at DESC LIMIT 1',
                                   ('WORKFLOW_WEB',reqid,'WAITING_APPROVAL'))
            if waiting:self.progress_done(waiting['work_id'],'Đã nhận PRODUCTION_PACKAGE.zip từ Workflow')
            self.refresh_all()
            self.info('Đã nhập nháp '+proposal+'\nChưa cập nhật kịch bản cho tới khi bạn bấm ÁP DỤNG.')
        self.tracked_worker('ZIP_IMPORT','Nhập Workflow Production ZIP',pid,work,done)
    def do_gemini(self):
        pid=self.require_pid();token=self.gemini_key.text().strip(); model=self.gemini_model.text().strip()
        if self.task_type.currentText()=='PRODUCTION_PACKAGE':raise ValueError('Production V7 dùng ChatGPT Web; Gemini giữ luồng văn bản cũ.')
        task,context=request_payload(self.store,pid,self.task_type.currentText(),user_note=self.task_note.text())
        if not self.confirm('Gọi Gemini API có thể phát sinh chi phí. Kết quả chỉ lưu bản nháp. Đồng ý gửi nội dung dự án?'):return
        def work():return GeminiClient(token,model).generate_result(task,context)
        def done(res):
            prop=self.store.stage(pid,task['request_id'],task['base_revision'],res,'GEMINI_API')
            self.refresh_all();self.info('Gemini trả JSON hợp lệ; đã lưu bản nháp '+prop)
        self.run_worker(work,done)
    def preview_proposal(self):
        prop=selected_id(self.proposal_table)
        if prop:self.safe(lambda:self.proposal_text.setPlainText(proposal_preview(self.store,self.require_pid(),prop)))
    def do_view_package_document(self):
        prop=selected_id(self.proposal_table)
        row=self.store.one('SELECT data FROM proposals WHERE project_id=? AND id=?',(self.require_pid(),prop)) if prop else None
        if not row:raise ValueError('Chọn đề xuất nhập từ PRODUCTION_PACKAGE trước')
        src=json.loads(row['data']).get('_production_source') or {}
        root=Path(src.get('staging_dir') or '')
        allowed=(self.store.path.parent/'packages'/'incoming'/self.pid).resolve()
        if not root.is_dir() or allowed not in root.resolve().parents:
            raise ValueError('Không có Production Documents trong workspace này')
        selected=self.package_doc_select.currentText()
        if selected not in ('script/story_bible.md','script/screenplay.md','script/continuity.md',
                            'script/audio_plan.md','qc/checklist.json','skills/skill_report.json'):
            raise ValueError('Tài liệu ngoài danh sách cho phép')
        doc=(root/selected).resolve()
        if root.resolve() not in doc.parents or not doc.is_file() or doc.stat().st_size>3*1024*1024:
            raise ValueError('Tài liệu thiếu/quá lớn hoặc không an toàn')
        self.proposal_text.setPlainText('TÀI LIỆU: '+selected+'\n\n'+doc.read_text(encoding='utf-8')[:150000])

    def do_open_package_documents(self):
        prop=selected_id(self.proposal_table)
        row=self.store.one('SELECT data FROM proposals WHERE project_id=? AND id=?',(self.require_pid(),prop)) if prop else None
        if not row:raise ValueError('Chọn proposal trước')
        src=json.loads(row['data']).get('_production_source') or {}
        root=Path(src.get('staging_dir') or '')
        if not root.is_dir():raise ValueError('Proposal này không có bộ tài liệu PRODUCTION_PACKAGE trên đĩa')
        allowed=(self.store.path.parent/'packages'/'incoming'/self.pid).resolve()
        if allowed not in root.resolve().parents:raise ValueError('Đường dẫn package nằm ngoài workspace')
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(root.resolve())))

    def do_apply_proposal(self):
        prop=selected_id(self.proposal_table)
        if not prop:raise ValueError('Hãy chọn đề xuất')
        pid=self.require_pid()
        from .package_guard import repair_staged
        staged=self.store.one('SELECT data FROM proposals WHERE id=? AND project_id=?',(prop,pid))
        is_native=bool(staged and json.loads(staged['data']).get('_production_source',{}).get('version')=='3.0')
        changes=repair_staged(self.store,pid,prop) if is_native else []
        if changes:
            if not self.confirm(f'Sửa {len(changes)} mã EP01 thành S01E01 trong bản nháp? Giữ nguyên ZIP gốc và nội dung phim.'):return
            repair_staged(self.store,pid,prop,confirm=True)
        self.proposal_text.setPlainText(proposal_preview(self.store,pid,prop))
        if not self.confirm('Áp dụng nội dung đề xuất này vào DRAFT? Dữ liệu đã duyệt được bảo vệ, kết quả không tự duyệt A/B/C.'):return
        def work(report):
            report('Ghi Character, Environment, Scene, Shot vào SQLite')
            local=Store(self.store.path,recover_progress=False)
            try:return local.apply_proposal(pid,prop)
            finally:local.close()
        def done(out):
            self.refresh_all()
            self.info('Đã áp dụng DRAFT: '+str(out))
        self.tracked_worker('ZIP_APPLY','Áp dụng Production Package vào DRAFT',prop,work,done)
    def show_scene(self):
        sid=selected_id(self.scene_table)
        s=self.store.scene(self.pid,sid) if sid else None
        if not s:return
        self.scene_title.setText(s['title']);self.scene_script.setPlainText(s['script']);self.scene_episode.setText(s['episode_id']);self.scene_duration.setValue(s['duration_sec'])
    def do_scene_add(self):
        sid=self.store.add_scene(self.require_pid(),self.scene_episode.text().strip(),self.scene_title.text(),self.scene_script.toPlainText(),self.scene_duration.value())
        self.refresh_all();self.info('Đã thêm '+sid)
    def do_scene_revise(self):
        sid=selected_id(self.scene_table)
        if not sid:raise ValueError('Chọn Scene cần sửa')
        if not self.confirm('Sửa kịch bản có thể thu hồi Gate A/B/C của Scene. Tiếp tục?'):return
        self.store.revise_scene(self.require_pid(),sid,self.scene_title.text(),self.scene_script.toPlainText(),self.scene_duration.value())
        self.refresh_all()
    def do_approve(self,gate,t):
        sid=selected_id(t)
        if not sid:raise ValueError('Hãy chọn Scene')
        message={'A':'Tôi đã đọc và duyệt kịch bản, thoại và thời lượng Scene.',
                 'B':'Tôi đã kiểm tra storyboard/Shot, góc máy, Master nhân vật/bối cảnh.',
                 'C':'Tôi đã XEM và NGHE Scene MP4 hoàn chỉnh, kiểm tra thoại/nhân vật/chuyển động.'}[gate]
        if not self.confirm(message+'\n\nĐồng ý duyệt '+sid+' Gate '+gate+'?'):return
        self.store.approve(self.require_pid(),sid,gate,message)
        self.refresh_all();self.info('Đã duyệt '+sid+' Gate '+gate)
    def make_master(self,kind,tab_name):
        w=QWidget();v=QVBoxLayout(w)
        v.addWidget(label('Đề xuất từ kịch bản/RESULT.ZIP → Muse tạo hình qua API hoặc chọn ảnh Master thực có → Bạn duyệt. Không tự hứa khóa mặt bằng prompt.'))
        tbl=table(['ID','Tên','Trạng thái','Ảnh Master']);v.addWidget(tbl)
        name=QLineEdit();description=QPlainTextEdit();description.setFixedHeight(130)
        master=QLineEdit();master.setPlaceholderText('Đường dẫn ảnh Master đã kiểm tra')
        browse=QPushButton('Chọn ảnh')
        v.addWidget(name);v.addWidget(description);v.addLayout(row(master,browse))
        v.addWidget(label('GALLERY ẢNH — ảnh nhận từ Workflow ZIP hoặc Muse2API (nhấp ảnh để xem lớn)'))
        gallery=QListWidget();gallery.setViewMode(QListView.IconMode)
        gallery.setIconSize(QSize(180,126));gallery.setGridSize(QSize(204,164))
        gallery.setMinimumHeight(180);gallery.setMaximumHeight(220)
        gallery.setResizeMode(QListView.Adjust)
        large=QLabel('Chọn ảnh để xem preview');large.setAlignment(Qt.AlignCenter)
        large.setMinimumHeight(190);large.setMaximumHeight(350)
        large.setStyleSheet('QLabel { border: 1px solid #888; border-radius: 5px; }')
        large.setScaledContents(False)
        metadata=QLabel('Ảnh chưa có / chưa chọn');metadata.setWordWrap(True)
        use=QPushButton('CHỌN ẢNH LÀM MASTER');additional=QPushButton('DUYỆT THÊM ẢNH THAM CHIẾU')
        open_img=QPushButton('MỞ ẢNH LỚN NGOÀI TOOL')
        v.addWidget(gallery);v.addWidget(large);v.addWidget(metadata)
        v.addLayout(row(use,additional,open_img))
        add=QPushButton('THÊM BẢN NHÁP');approve=QPushButton('DUYỆT MASTER ĐÃ CHỌN')
        v.addLayout(row(add,approve));v.addStretch()
        self.tabs.addTab(w,tab_name)
        muse_btn=QPushButton('TẠO ẢNH MASTER BẰNG MUSE (MUSE2API CỤC BỘ)')
        v.insertWidget(v.count()-1,muse_btn)
        muse_btn.clicked.connect(lambda:self.safe(lambda:self.do_master_image(kind,tbl,description)))
        if not hasattr(self,'masters'):self.masters={}
        self.masters[kind]=(tbl,name,description,master)
        self.galleries[kind]={'list':gallery,'large':large,'metadata':metadata,'master':master,'scope':None,'asset_key':None,'refreshing':False}
        def selected_gallery_asset():
            item=gallery.currentItem()
            if not item:return None
            data=item.data(Qt.UserRole)
            return data if isinstance(data,dict) else None
        def preview_gallery():
            if self.galleries[kind]['refreshing']:return
            item=selected_gallery_asset()
            if not item:return
            self.galleries[kind]['asset_key']=item.get('asset_id') or item['local_path']
            filename=Path(item['local_path'])
            self.show_gallery_pixmap(large,filename)
            metadata.setText(f"{item['role']} | {filename.name} | "
                             f"{'ĐÃ DUYỆT' if item.get('approved') else 'CHỜ DUYỆT'} | SHA256 {item.get('sha256','')[:14]}…")
        gallery.itemSelectionChanged.connect(preview_gallery)
        def browse_master():
            p=choose_file(self,'Chọn ảnh Master','Images (*.png *.jpg *.jpeg *.webp)')
            if p:
                gallery.setCurrentRow(-1);self.galleries[kind]['asset_key']=None;master.setText(p);self.show_gallery_pixmap(large,p);metadata.setText('Ảnh chọn thủ công: '+Path(p).name)
        browse.clicked.connect(lambda:self.safe(browse_master))
        master.textEdited.connect(lambda _:(gallery.setCurrentRow(-1),self.galleries[kind].update(asset_key=None)))
        gallery.itemDoubleClicked.connect(lambda *_:self.safe(lambda:open_gallery_file()))
        def open_gallery_file():
            item=selected_gallery_asset()
            if item:QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(item['local_path']).resolve())))
        open_img.clicked.connect(lambda:self.safe(open_gallery_file))
        def use_gallery():
            item=selected_gallery_asset()
            if not item:raise ValueError('Chọn ảnh trong Gallery')
            sid=selected_id(tbl)
            if not sid:raise ValueError('Chọn nhân vật/bối cảnh trước')
            if item['owner_id']!=sid:raise ValueError('Ảnh không thuộc đúng nhân vật/bối cảnh')
            _,_,chosen=master_record(self.store,self.require_pid(),kind,sid,item.get('asset_id',''),item['local_path'])
            if not self.confirm('Chuyển ảnh này thành Master DRAFT? Nếu Master cũ đã duyệt thì Gate B/C liên quan sẽ thu hồi.'):return
            locked=[s for s in native.rows(self.store,self.require_pid()) if s['owner_id']==sid and s['owner_type']==('character' if kind=='characters' else 'environment') and s['role']=='master' and s['selected_asset_id']]
            if locked:raise ValueError('Master V7 đã khóa; cần sửa kế hoạch thay vì đổi ảnh trực tiếp')
            self.store.set_master_image(self.require_pid(),kind,sid,chosen)
            master.setText(chosen);self.refresh_all()
        use.clicked.connect(lambda:self.safe(use_gallery))
        def approve_secondary():
            item=selected_gallery_asset()
            if not item or not item.get('asset_id'):raise ValueError('Chọn ảnh trong Gallery')
            if not self.confirm('Đã kiểm tra ảnh tham chiếu này và chấp thuận gửi Muse trong Shot?'):return
            self.store.approve_gallery_asset(self.require_pid(),item['asset_id'])
            self.refresh_gallery(kind)
        additional.clicked.connect(lambda:self.safe(approve_secondary))
        def show():
            sid=selected_id(tbl)
            obj=self.store.one(f'SELECT * FROM {kind} WHERE project_id=? AND id=?',(self.pid,sid)) if sid and self.pid else None
            if obj:name.setText(obj['name']);description.setPlainText(obj['description']);master.setText(obj['master_path'])
            else:name.clear();description.clear();master.clear()
            self.refresh_gallery(kind)
        tbl.itemSelectionChanged.connect(show)
        def create():
            pid=self.require_pid()
            if not name.text().strip():raise ValueError('Tên không được để trống')
            if kind=='characters':self.store.add_character(pid,name.text(),description.toPlainText(),master.text())
            else:self.store.add_environment(pid,name.text(),description.toPlainText(),master.text())
            self.refresh_all()
        def accept():
            sid=selected_id(tbl)
            if not sid:raise ValueError('Chọn dòng Master')
            item=selected_gallery_asset()
            if item and item['owner_id']!=sid:raise ValueError('Ảnh không thuộc đúng nhân vật/bối cảnh')
            aid=item.get('asset_id','') if item else ''
            path=item['local_path'] if item else master.text()
            _,_,chosen=master_record(self.store,self.require_pid(),kind,sid,aid,path)
            if not self.confirm('Duyệt ảnh '+Path(chosen).name+' làm Master? Các Gate hình ảnh/video liên quan có thể cần duyệt lại.'):return
            result=approve_master_image(self.store,self.require_pid(),kind,sid,aid,chosen)
            self.refresh_all()
            if result=='legacy_unlocked':self.info('Đã duyệt Master nhưng chưa thể liên kết an toàn. Kiểm tra khóa cũ, job đang chạy hoặc SHA-256; không tạo lại.')
        add.clicked.connect(lambda:self.safe(create));approve.clicked.connect(lambda:self.safe(accept))
    def do_master_image(self,kind,tbl,description):
        pid=self.require_pid();itemid=selected_id(tbl)
        if not itemid:raise ValueError('Chọn nhân vật/bối cảnh cần tạo ảnh')
        item=self.store.one(f'SELECT * FROM {kind} WHERE project_id=? AND id=?',(pid,itemid))
        if item and item['status']=='APPROVED':raise ValueError('Master đã duyệt; dùng lại ảnh hiện có. Muốn đổi phiên bản phải lập kế hoạch riêng.')
        typ='character' if kind=='characters' else 'environment'
        if any(s['owner_type']==typ and s['owner_id']==itemid and s['role']=='master' for s in native.rows(self.store,pid)):
            raise ValueError('Master đã có Slot V7. Dùng nút trên Canvas hoặc Hàng đợi ảnh để tránh tạo trùng.')
        email='AUTO_POOL'
        token=self.muse_token.text().strip()
        if not self.muse_browser_confirm.isChecked():raise ValueError('Chưa xác nhận gateway Muse2API chạy driver browser thật')
        if not token or not email:raise ValueError('Cấu hình Muse2API client key và xác nhận gateway browser ở Tab 10 trước')
        p=self.store.project(pid)
        prompt=(f"Professional {p['style']} movie reference image. Project: {p['title']}. "
                + ('CHARACTER MODEL SHEET. Identity: ' if kind=='characters' else 'ENVIRONMENT CONCEPT MASTER. Location: ')
                +item['name']+'. '+item['description']
                +'. Stable visual identity, clear structure, no unrelated text, high detail. Aspect ratio '+p['aspect'])
        if len(prompt)>5000:raise ValueError('Prompt Muse >5000 ký tự')
        if not self.confirm(f'Tạo 1 ảnh Muse2API cho {itemid} qua AUTO_POOL? Có thể tiêu hạn mức Muse. Kết quả DRAFT, chưa tự duyệt.'):return
        active=self.store.one("SELECT COUNT(*) n FROM muse_jobs WHERE LOWER(status) IN ('submitting','unknown','started','queued','pending','running','processing','in_progress','completed')")['n']
        if active>=self.gateway_concurrency.value():raise ValueError('Đã hết suất Muse')
        old=self.store.active_job_for_shot(pid,itemid)
        if old:raise ValueError('Master đã có job chưa giải quyết: '+old['id'])
        client=self.muse_client()
        localid=self.store.save_job(pid,itemid,email,'image')
        def work():
            result=client.image(prompt, size=p['aspect'], idempotency_key=localid)
            return verify_response_job(result),result
        def done(data):
            providerid,result=data
            assets=(result.get('result') or {}).get('assets') or []
            asset=next((x.get('assetId') for x in assets if x.get('type')=='image'),None)
            self.store.update_job(localid,result.get('status','started'),provider_jobid=providerid,asset_id=asset or '',raw=result)
            self.refresh_all();self.info('Muse2API image task đã nhận: '+providerid+'; vào Tab 06 để Poll và Download.')
        def failed(ex):
            self.store.update_job(localid,'UNKNOWN',error=str(ex))
            self.refresh_all();self.error('Không rõ job có được nhận hay chưa; không tự gửi lại. '+str(ex))
        self.tracked_worker('MUSE_IMAGE','Muse tạo ảnh '+item['name'],itemid,
                            lambda report:work(),done,failed,account_id=email,
                            work_id=localid,finish_mode='remote')
    def run_worker_custom(self,fun,done,fail):
        w=Worker(fun,self);self.workers.add(w)
        w.done.connect(done);w.failed.connect(fail)
        w.finished.connect(lambda ww=w:self.workers.discard(ww));w.start()
    @staticmethod
    def show_gallery_pixmap(widget,filename):
        filename=Path(filename)
        if not filename.is_file():
            widget.clear()
            widget.setText('File ảnh không còn tồn tại')
            return
        reader=QImageReader(str(filename))
        reader.setAutoTransform(True)
        sz=reader.size();sz.scale(QSize(800,500),Qt.KeepAspectRatio);reader.setScaledSize(sz)
        img=reader.read()
        if img.isNull():
            widget.setText('Không thể giải mã ảnh: '+reader.errorString())
            return
        pix=QPixmap.fromImage(img)
        widget.setPixmap(pix.scaled(660,325,Qt.KeepAspectRatio,Qt.SmoothTransformation))

    def refresh_gallery(self,kind):
        if kind not in self.galleries:return
        ui=self.galleries[kind];gallery=ui['list'];sid=selected_id(self.masters[kind][0]);scope=(self.pid,sid)
        old=ui.get('asset_key') if ui.get('scope')==scope else None
        ui['scope']=scope;ui['refreshing']=True;gallery.blockSignals(True)
        try:
            gallery.clear();ui['large'].clear();ui['large'].setText('Chọn ảnh để xem preview')
            if not self.pid or not sid:ui['asset_key']=None;ui['metadata'].setText('Chọn nhân vật/bối cảnh');return
            owner='character' if kind=='characters' else 'environment';records=self.store.assets(self.pid,owner,sid)
            known={x['local_path'] for x in records};obj=self.store.one(f'SELECT master_path FROM {kind} WHERE project_id=? AND id=?',(self.pid,sid))
            master_path=obj.get('master_path','') if obj else ''
            if master_path and master_path not in known:records.append({'asset_id':'','owner_id':sid,'local_path':master_path,'role':'legacy_master','sha256':'','approved':0})
            idx=-1;match=-1
            for i,rec in enumerate(records):
                image=Path(rec['local_path']);text=rec['role']+(' ✓' if rec.get('approved') else '');item=QListWidgetItem(text);item.setData(Qt.UserRole,rec)
                if image.is_file():
                    reader=QImageReader(str(image));reader.setAutoTransform(True);sz=reader.size();sz.scale(QSize(180,130),Qt.KeepAspectRatio);reader.setScaledSize(sz);im=reader.read()
                    if not im.isNull():item.setIcon(QIcon(QPixmap.fromImage(im)))
                gallery.addItem(item)
                if (rec.get('asset_id') or rec['local_path'])==old:idx=i
                if rec['local_path']==master_path:match=i
            if idx<0:idx=match if match>=0 else len(records)-1
            gallery.setCurrentRow(idx)
            item=gallery.currentItem();rec=item.data(Qt.UserRole) if item else None
            if rec:
                ui['asset_key']=rec.get('asset_id') or rec['local_path'];self.show_gallery_pixmap(ui['large'],rec['local_path']);ui['metadata'].setText(rec['role']+' | '+Path(rec['local_path']).name+' | '+('ĐÃ DUYỆT' if rec.get('approved') else 'CHỜ DUYỆT'))
            else:ui['asset_key']=None;ui['metadata'].setText('Chưa có ảnh')
        finally:gallery.blockSignals(False);ui['refreshing']=False

    def refresh_masters(self):
        for kind,(tbl,name,desc,master) in self.masters.items():
            old=selected_id(tbl);scope=self.galleries[kind].get('scope');same=scope and scope[0]==self.pid
            tbl.blockSignals(True)
            try:
                records=getattr(self.store,kind)(self.pid);fill_table(tbl,records,['id','name','status','master_path']);tbl.clearSelection()
                if same and old:
                    for i,obj in enumerate(records):
                        if obj['id']==old:tbl.selectRow(i);break
            finally:tbl.blockSignals(False)
            sid=selected_id(tbl);obj=next((x for x in records if x['id']==sid),None)
            if obj:name.setText(obj['name']);desc.setPlainText(obj['description']);master.setText(obj['master_path'])
            else:name.clear();desc.clear();master.clear()
            self.refresh_gallery(kind)
    def make_director(self):
        w=QWidget();v=QVBoxLayout(w)
        v.addWidget(label('Mỗi Scene chia thành nhiều Shot. Gate B chỉ duyệt sau Gate A, có Shot và Master tham chiếu đã duyệt.'))
        self.direct_scene=combo([]);self.direct_scene.currentIndexChanged.connect(self.refresh_shot_list);v.addWidget(self.direct_scene)
        self.shot_table=table(['Shot ID','Scene','Vị trí','Giây','Trạng thái']);v.addWidget(self.shot_table)
        self.shot_table.itemSelectionChanged.connect(self.show_shot_package)
        self.shot_prompt=QPlainTextEdit();self.shot_prompt.setPlaceholderText('Muse cinematic prompt cho Shot; reference lấy từ Master đã duyệt, không dùng assetId cũ.');self.shot_prompt.setFixedHeight(130);v.addWidget(self.shot_prompt)
        self.shot_details=QPlainTextEdit();self.shot_details.setReadOnly(True);self.shot_details.setMaximumHeight(160)
        self.shot_details.setPlaceholderText('Chọn Shot để xem camera, action, lighting, audio và reference theo đúng thứ tự')
        v.addWidget(self.shot_details)
        v.addWidget(label('ẢNH THAM CHIẾU THEO THỨ TỰ GỬI MUSE (chọn để xem):'))
        self.shot_image_gallery=QListWidget()
        self.shot_image_gallery.setViewMode(QListView.IconMode)
        self.shot_image_gallery.setIconSize(QSize(100,76))
        self.shot_image_gallery.setGridSize(QSize(126,112))
        self.shot_image_gallery.setMaximumHeight(132)
        v.addWidget(self.shot_image_gallery)
        self.shot_image_preview=QLabel('Chọn reference để xem')
        self.shot_image_preview.setAlignment(Qt.AlignCenter)
        self.shot_image_preview.setMinimumHeight(140)
        self.shot_image_preview.setMaximumHeight(220)
        v.addWidget(self.shot_image_preview)
        def on_shot_image():
            item=self.shot_image_gallery.currentItem()
            if item:self.show_gallery_pixmap(self.shot_image_preview,item.data(Qt.UserRole))
        self.shot_image_gallery.itemSelectionChanged.connect(on_shot_image)
        self.storyboard_file=QLineEdit();self.storyboard_file.setPlaceholderText('Ảnh/PDF/MP4 storyboard hoặc animatic đã tạo và kiểm tra')
        storyboard_browse=QPushButton('Chọn storyboard');storyboard_browse.clicked.connect(lambda:self.storyboard_file.setText(choose_file(self,'Chọn storyboard','Storyboard (*.png *.jpg *.jpeg *.webp *.pdf *.mp4)')))
        storyboard_save=QPushButton('GẮN VÀO SCENE');storyboard_save.clicked.connect(lambda:self.safe(self.do_storyboard_save))
        v.addLayout(row(self.storyboard_file,storyboard_browse,storyboard_save))
        self.storyboard_preview=QLabel('Storyboard preview')
        self.storyboard_preview.setAlignment(Qt.AlignCenter)
        self.storyboard_preview.setMinimumHeight(140);self.storyboard_preview.setMaximumHeight(220)
        v.addWidget(self.storyboard_preview)
        self.shot_duration=QSpinBox();self.shot_duration.setRange(1,180);self.shot_duration.setValue(10)
        add=QPushButton('THÊM SHOT VÀO SCENE');add.clicked.connect(lambda:self.safe(self.do_shot_add))
        gate=QPushButton('DUYỆT GATE B — STORYBOARD/SHOT');gate.clicked.connect(lambda:self.safe(self.do_gate_b))
        v.addLayout(row(self.shot_duration,add,gate));v.addStretch();self.tabs.addTab(w,'05. SCENE DIRECTOR')
    def refresh_director(self):
        if not self.pid:return
        old=self.direct_scene.currentData()
        self.direct_scene.blockSignals(True);self.direct_scene.clear()
        for s in self.store.scenes(self.pid):self.direct_scene.addItem(s['id']+' • '+s['title'],s['id'])
        idx=self.direct_scene.findData(old)
        if idx>=0:self.direct_scene.setCurrentIndex(idx)
        self.direct_scene.blockSignals(False);self.refresh_shot_list()
    def refresh_shot_list(self,*_):
        sid=self.direct_scene.currentData()
        if self.pid and sid:
            fill_table(self.shot_table,self.store.shots(self.pid,sid),['id','scene_id','position','duration_sec','status'])
            scene=self.store.scene(self.pid,sid)
            self.storyboard_file.setText(scene.get('storyboard_path','') if scene else '')
            if scene and scene.get('storyboard_path') and Path(scene['storyboard_path']).is_file():
                self.show_gallery_pixmap(self.storyboard_preview,scene['storyboard_path'])
            else:
                self.storyboard_preview.setPixmap(QPixmap())
                self.storyboard_preview.setText('Chưa có storyboard được nhập')
        else:
            self.shot_table.setRowCount(0)
            self.storyboard_file.clear()
    def show_shot_package(self):
        if not self.pid:return
        shotid=selected_id(self.shot_table)
        shot=self.store.shot(self.pid,shotid) if shotid else None
        if not shot:return
        self.shot_prompt.setPlainText(shot['prompt'])
        refs=[]
        for aid in json.loads(shot.get('reference_asset_ids') or '[]'):
            a=self.store.asset(self.pid,aid)
            refs.append((aid+' | '+a['owner_type']+' | '+a['role']+' | '+a['local_path']) if a else aid+' [MISSING]')
        detail=json.loads(shot.get('production_json') or '{}')
        self.shot_details.setPlainText('ẢNH REFERENCE (THỨ TỰ GỬI MUSE):\n'+'\n'.join(refs)+
                                       '\n\nĐẠO DIỄN / ÂM THANH:\n'+json.dumps(detail,ensure_ascii=False,indent=2))
        self.shot_image_gallery.clear()
        for i,aid in enumerate(json.loads(shot.get('reference_asset_ids') or '[]'),1):
            a=self.store.asset(self.pid,aid)
            if not a:continue
            image=Path(a['local_path'])
            item=QListWidgetItem(str(i)+'. '+a['role'])
            item.setData(Qt.UserRole,str(image))
            if image.is_file():
                reader=QImageReader(str(image));reader.setScaledSize(QSize(112,75))
                im=reader.read()
                if not im.isNull():item.setIcon(QIcon(QPixmap.fromImage(im)))
            self.shot_image_gallery.addItem(item)

    def do_storyboard_save(self):
        sid=self.direct_scene.currentData()
        if not sid:raise ValueError('Chưa chọn Scene')
        self.store.set_storyboard(self.require_pid(),sid,self.storyboard_file.text())
        self.refresh_all();self.info('Đã gắn storyboard. Bạn cần tự mở/xem trước khi duyệt Gate B.')
    def do_shot_add(self):
        sid=self.direct_scene.currentData()
        if not sid:raise ValueError('Chưa có Scene')
        self.store.add_shot(self.require_pid(),sid,self.shot_prompt.toPlainText(),self.shot_duration.value())
        self.refresh_all()
    def do_gate_b(self):
        sid=self.direct_scene.currentData()
        if not sid:raise ValueError('Chưa chọn Scene')
        if not self.confirm('Tôi đã duyệt storyboard/shot + Master tham chiếu của '+sid+'?'):return
        self.store.approve(self.pid,sid,'B','Đã duyệt storyboard và kiểm tra Master, shot list')
        self.refresh_all()
    def make_muse(self):
        w=QWidget();v=QVBoxLayout(w)
        v.addWidget(label('Muse2API (czg86389-hub/muse2api v1.6.12) chạy CỤC BỘ. '
                          'Tool tự tải/cài gateway khi bạn xác nhận, không cần Git. '
                          '10–20 tài khoản có Chrome Profile tự tạo và proxy HTTP user/password riêng. '
                          'Đây là gateway cộng đồng; tài khoản Muse thật vẫn cần nghiệm thu.'))
        setup=QGroupBox('MUSE2API AUTO INSTALL / LOCAL SERVICE (không cần cài Git)')
        sg=QVBoxLayout(setup)
        self.gateway_state=label('Chưa kiểm tra cài đặt Muse2API')
        sg.addWidget(self.gateway_state)
        self.gateway_concurrency=QSpinBox();self.gateway_concurrency.setRange(1,20);self.gateway_concurrency.setValue(10)
        self.gateway_accounts_target=QSpinBox();self.gateway_accounts_target.setRange(1,20);self.gateway_accounts_target.setValue(20)
        sg.addLayout(row(label('Giới hạn job đồng thời:'),self.gateway_concurrency,
                         label('Tài khoản dự kiến:'),self.gateway_accounts_target))
        install=QPushButton('CÀI MUSE2API TỰ ĐỘNG — KHÔNG CẦN GIT')
        install.clicked.connect(lambda:self.safe(self.do_install_gateway))
        start=QPushButton('KHỞI ĐỘNG GATEWAY')
        start.clicked.connect(lambda:self.safe(self.do_start_gateway))
        stop=QPushButton('DỪNG GATEWAY DO TOOL KHỞI ĐỘNG')
        stop.clicked.connect(lambda:self.safe(self.do_stop_gateway))
        sg.addLayout(row(install,start,stop))
        set_limit=QPushButton('LƯU GIỚI HẠN JOB (CẦN KHỞI ĐỘNG LẠI)')
        set_limit.clicked.connect(lambda:self.safe(self.do_gateway_set_concurrency))
        sg.addWidget(set_limit)
        load_key=QPushButton('NẠP KEY MUSE ĐÃ LƯU')
        load_key.clicked.connect(lambda:self.safe(self.do_load_gateway_key))
        account_dashboard=QPushButton('MỞ QUẢN LÝ ACCOUNT + PROXY TRÊN DASHBOARD')
        account_dashboard.clicked.connect(lambda:self.safe(self.do_open_muse_dashboard))
        sg.addLayout(row(load_key,account_dashboard))
        extension_btn=QPushButton('MỞ THƯ MỤC CHROME EXTENSION CỦA MUSE2API')
        extension_btn.clicked.connect(lambda:self.safe(self.do_open_extension))
        sg.addWidget(extension_btn)
        self.muse_setup=setup
        login_box=QGroupBox('ĐĂNG NHẬP MUSE — NHẤP ĐÚP TÀI KHOẢN, CHROME TỰ ĐI PROXY')
        lg=QVBoxLayout(login_box)
        lg.addWidget(label('Tạo slot Muse với HTTP proxy có user/password. Mật khẩu lưu vào Windows Credential Manager. '
                           'Nhấp đúp slot sẽ kiểm tra IP qua proxy, tự mở Chrome Profile độc lập để BẠN đăng nhập, '
                           'sau đó tool thử đồng bộ cookie Muse vào Muse2API cục bộ và gán cùng proxy. '
                           'Phiên nhập tự động là tính năng Preview cần nghiệm thu trên Muse thật.'))
        self.login_slots=table(['Profile ID','Tên Muse','Proxy HTTP','Proxy username','Gateway Account','IP proxy','Trạng thái'])
        self.login_slots.setMinimumHeight(180)
        self.login_slots.setMaximumHeight(250)
        self.login_slots.cellDoubleClicked.connect(lambda *_:self.safe(self.do_doubleclick_login))
        lg.addWidget(self.login_slots)
        self.slot_label=QLineEdit();self.slot_label.setPlaceholderText('MUSE 01')
        self.slot_server=QLineEdit();self.slot_server.setPlaceholderText('http://host:port')
        self.slot_user=QLineEdit();self.slot_user.setPlaceholderText('Proxy username')
        self.slot_password=QLineEdit();self.slot_password.setEchoMode(QLineEdit.Password)
        self.slot_password.setPlaceholderText('Proxy password — lưu Windows Credential Manager')
        lg.addLayout(row(label('Tên:'),self.slot_label,label('Proxy:'),self.slot_server))
        lg.addLayout(row(label('Proxy user:'),self.slot_user,label('Proxy password:'),self.slot_password))
        self.login_cookie_consent=QCheckBox('Tôi cho phép tool đọc riêng cookie phiên muse.ai sau khi tự đăng nhập '
                                           'và đồng bộ vào Muse2API tại 127.0.0.1 (không gửi bên ngoài).')
        lg.addWidget(self.login_cookie_consent)
        btn_slot=QPushButton('THÊM MUSE + PROXY (CHƯA ĐĂNG NHẬP)')
        btn_slot.clicked.connect(lambda:self.safe(self.do_add_login_slot))
        btn_login=QPushButton('MỞ CHROME ĐĂNG NHẬP CHO SLOT ĐANG CHỌN')
        btn_login.clicked.connect(lambda:self.safe(self.do_doubleclick_login))
        btn_remove=QPushButton('GỠ SLOT KHỎI DANH SÁCH (GIỮ PROFILE TRÊN ĐĨA)')
        btn_remove.clicked.connect(lambda:self.safe(self.do_remove_login_slot))
        lg.addLayout(row(btn_slot,btn_login,btn_remove))
        btn_monitor=QPushButton('MỞ CHROME XEM TÀI KHOẢN MUSE (KHÔNG ĐỒNG BỘ LOGIN)');btn_monitor.clicked.connect(lambda:self.safe(lambda:self.open_muse_monitor(self._selected_login_slot()['id'])));lg.addWidget(btn_monitor)
        btn_csv=QPushButton('NHẬP 10–20 MUSE + HTTP PROXY TỪ CSV (TRƯỚC KHI ĐĂNG NHẬP)')
        btn_csv.clicked.connect(lambda:self.safe(self.do_import_login_slots_csv))
        lg.addWidget(btn_csv)
        self.login_status=label('Chưa có cửa sổ đăng nhập đang chạy.')
        lg.addWidget(self.login_status)
        self.muse_login_box=login_box
        self.refresh_login_slots()
        proxy_group=QGroupBox('ACCOUNT POOL + PROXY RIÊNG MỖI MUSE (20 tài khoản)')
        pg=QVBoxLayout(proxy_group)
        pg.addWidget(label('Tài khoản Muse đã đăng nhập ở khung trên được tự liên kết Account Pool. '
                           'Proxy username hiện ở bảng; mật khẩu tự lấy từ Windows Credential Manager khi TEST/LƯU. '
                           'Không cần nhập lại; mật khẩu không hiển thị hay đi vào ZIP.'))
        self.proxy_accounts=table(['Account ID','Tên','Bật','Proxy','IP/Trạng thái','Tình trạng','Kiểm tra lúc'])
        self.proxy_accounts.setMinimumHeight(200);self.proxy_accounts.setMaximumHeight(265)
        self.proxy_accounts.itemSelectionChanged.connect(self.proxy_selected)
        pg.addWidget(self.proxy_accounts)
        self.proxy_server=QLineEdit();self.proxy_server.setPlaceholderText('http://host:port hoặc socks5://host:port')
        self.proxy_user=QLineEdit();self.proxy_user.setPlaceholderText('Proxy username (nếu có)')
        self.proxy_password=QLineEdit();self.proxy_password.setEchoMode(QLineEdit.Password)
        self.proxy_password.setPlaceholderText('Proxy password — chỉ RAM, không hiển thị lại')
        pg.addLayout(row(label('Proxy:'),self.proxy_server,label('User:'),self.proxy_user))
        pg.addWidget(self.proxy_password)
        self.pool_secret_hint=label('Chọn Muse trong Account Pool: nếu đã liên kết Muse Login, '
                                    'username và mật khẩu proxy được dùng lại tự động.')
        pg.addWidget(self.pool_secret_hint)
        refresh=QPushButton('LẤY DANH SÁCH MUSE')
        refresh.clicked.connect(lambda:self.safe(self.do_refresh_accounts))
        test=QPushButton('TEST PROXY (CHƯA LƯU)')
        test.clicked.connect(lambda:self.safe(self.do_proxy_test))
        save=QPushButton('LƯU PROXY CHO ACCOUNT')
        save.clicked.connect(lambda:self.safe(self.do_proxy_save))
        check_account=QPushButton('TEST PHIÊN MUSE')
        check_account.clicked.connect(lambda:self.safe(self.do_account_test))
        pg.addLayout(row(refresh,test,save,check_account))
        import_csv=QPushButton('NHẬP PROXY HÀNG LOẠT TỪ CSV (10–20 MUSE)')
        import_csv.clicked.connect(lambda:self.safe(self.do_import_proxy_csv))
        pg.addWidget(import_csv)
        self.muse_proxy_group=proxy_group
        settings_box=QGroupBox('KẾT NỐI VÀ XÁC NHẬN MUSE'); settings_layout=QVBoxLayout(settings_box)
        self.muse_connection_box=settings_box
        self.muse_url=QLineEdit('http://127.0.0.1:18610')
        self.muse_url.setPlaceholderText('Muse2API loopback URL')
        self.muse_token=QLineEdit();self.muse_token.setEchoMode(QLineEdit.Password)
        self.muse_token.setPlaceholderText('Muse2API CLIENT API key — tự đọc cấu hình cục bộ')
        self.muse_admin_token=QLineEdit();self.muse_admin_token.setEchoMode(QLineEdit.Password)
        self.muse_admin_token.setPlaceholderText('Muse2API ADMIN key (tùy chọn, để xem pool)')
        settings_layout.addWidget(label('Base URL:'));settings_layout.addWidget(self.muse_url)
        settings_layout.addWidget(self.muse_token);settings_layout.addWidget(self.muse_admin_token)
        save_muse=QPushButton('LƯU KEY MUSE NGOÀI (DPAPI Windows; chỉ cổng 18610)');save_muse.clicked.connect(lambda:self.safe(self.save_local_muse_keys));settings_layout.addWidget(save_muse)
        self.load_local_muse_keys()
        check=QPushButton('KIỂM TRA GATEWAY / READY / POOL')
        check.clicked.connect(lambda:self.safe(self.do_verify_muse))
        dashboard=QPushButton('MỞ DASHBOARD MUSE2API (TRÌNH DUYỆT)')
        dashboard.clicked.connect(lambda:self.safe(self.do_open_muse_dashboard))
        settings_layout.addLayout(row(check,dashboard))
        self.muse_browser_confirm=QCheckBox('TÔI XÁC NHẬN: Muse2API đã có account đăng nhập hợp lệ và đã TEST phiên thật (không chỉ cài thành công)')
        settings_layout.addWidget(self.muse_browser_confirm)
        self.muse_video_ref_experiment=QCheckBox('CHO PHÉP THỬ video có ảnh reference (fork có trường images; cần duyệt QC video thật)')
        settings_layout.addWidget(self.muse_video_ref_experiment)
        from . import hf14_policy as hp
        self._muse_pref_path=APP_HOME/'hf14_muse_policy.json'
        self._restore_muse_policy()
        for check in (self.muse_browser_confirm,self.muse_video_ref_experiment):
            check.toggled.connect(lambda *_:self.safe(self._save_muse_policy))
        for field in (self.muse_url,self.muse_token):field.textChanged.connect(lambda *_:self._restore_muse_policy())
        settings_layout.addWidget(label('HF14: lưu quyền đã xác nhận cho đúng key gateway cục bộ; không lưu token trong file quyền. Engine vẫn kiểm tra kết nối và pool thật trước khi gửi.'))
        settings_btn=QPushButton('MỞ CÀI ĐẶT MUSE / PROXY / ACCOUNT POOL');settings_btn.clicked.connect(lambda:self.open_legacy(9));v.addWidget(settings_btn)
        v.addWidget(label('MUSE AUTO_POOL chọn tài khoản đủ điều kiện. Tool quản lý tối đa 20 tài khoản trên giao diện, '
                          'không ép tạo 20 job cùng lúc. Tăng số job đồng thời sau khi thử thực tế.'))
        self.accounts_table=table(['Gateway','Chế độ','Tình trạng'])
        v.addWidget(self.accounts_table)
        self.muse_shot_select=combo([]);self.muse_account_select=combo([])
        self.muse_batch=QSpinBox();self.muse_batch.setRange(1,20);self.muse_batch.setValue(2)
        v.addLayout(row(label('Shot:'),self.muse_shot_select,label('Điều phối:'),self.muse_account_select))
        send=QPushButton('GỬI SHOT QUA MUSE2API — CÓ THỂ TIÊU HẠN MỨC')
        send.clicked.connect(lambda:self.safe(self.do_send_shot))
        batch=QPushButton('GỬI LÔ QUA AUTO_POOL (CẦN XÁC NHẬN)')
        batch.clicked.connect(lambda:self.safe(self.do_batch))
        v.addLayout(row(send,self.muse_batch,batch))
        self.jobs_table=table(['Job local','Shot','Pool','Gateway Task ID','Trạng thái','Tiến độ','Bước','Media URL'])
        v.addWidget(label('MUSE NATIVE V6 — ẢNH THEO KẾ HOẠCH (sau Gate A)'))
        native_btn=QPushButton('MỞ HÀNG ĐỢI ẢNH / DUYỆT CANDIDATE')
        native_btn.clicked.connect(lambda:self.safe(self.native_dialog));v.addWidget(native_btn)
        v.addWidget(label('MUSE2API JOBS'));v.addWidget(self.jobs_table)
        poll=QPushButton('POLL JOB ĐÃ CHỌN');poll.clicked.connect(lambda:self.safe(self.do_poll_job))
        download=QPushButton('TẢI MEDIA JOB ĐÃ HOÀN THÀNH');download.clicked.connect(lambda:self.safe(self.do_download_job))
        v.addLayout(row(poll,download))
        self.muse_auto=QCheckBox('Tự poll và tải job đã gửi (không tự tạo job mới)')
        self.muse_auto.setChecked(True);v.addWidget(self.muse_auto)
        viewport=QScrollArea()
        viewport.setWidgetResizable(True)
        viewport.setWidget(w)
        self.tabs.addTab(viewport,'06. MUSE PRODUCTION')
        self.show_gateway_state()

    def muse_profile_rows(self):
        from .cp07_live_profile_bridge import rows
        return rows(self.store)
    def muse_profile(self,pid):
        from .cp07_live_profile_bridge import profile
        return profile(self.store,pid)
    def refresh_login_slots(self):
        rows=[]
        for p in self.muse_profile_rows():
            rows.append({'id':p['id'],'label':p['label'],'server':p['proxy_server'],
                         'username':p['proxy_username'],'account':p['gateway_account_id'] or 'Chưa nhập',
                         'ip':p['last_exit_ip'] or 'Chưa thử','state':p['last_state']})
        fill_table(self.login_slots,rows,['id','label','server','username','account','ip','state'])

    def do_add_login_slot(self):
        from .cp07_live_profile_bridge import require_local
        require_local(self.store)
        import os
        if os.name!='nt':raise ValueError('Windows Credential Manager chỉ hỗ trợ trên Windows.')
        if not self.slot_password.text():raise ValueError('Vui lòng nhập password của HTTP proxy')
        pid=self.store.add_login_profile(self.slot_label.text() or f'MUSE {len(self.store.login_profiles())+1:02d}',
                                         self.slot_server.text(),self.slot_user.text())
        try:save_proxy_password(pid,self.slot_password.text())
        except Exception:
            self.store.remove_login_profile(pid)
            raise
        finally:self.slot_password.clear()
        self.refresh_login_slots()
        self.statusBar().showMessage('Đã thêm Muse slot '+pid+'. Nhấp đúp để mở Chrome đúng proxy.',12000)

    def do_import_login_slots_csv(self):
        from .cp07_live_profile_bridge import require_local
        require_local(self.store)
        import os
        if os.name!='nt':raise ValueError('Chức năng yêu cầu Windows Credential Manager.')
        path=choose_file(self,'Chọn CSV slot Muse + HTTP proxy (chứa mật khẩu)','CSV (*.csv)')
        if not path:return
        rows=read_login_slots_csv(path,len(self.store.login_profiles()))
        if not self.confirm('Import '+str(len(rows))+' tài khoản Muse trước đăng nhập?\n'
                            'CSV chứa mật khẩu proxy dạng rõ. Mật khẩu sẽ chuyển sang '
                            'Windows Credential Manager; cần tự xóa CSV nguồn sau nhập.\n'
                            'Không nhập vào ZIP ChatGPT. Tiếp tục?'):
            return
        saved=[]
        try:
            for name,server,user,pwd in rows:
                slot_id=self.store.add_login_profile(name,server,user)
                try:save_proxy_password(slot_id,pwd)
                except Exception:
                    self.store.remove_login_profile(slot_id)
                    raise
                saved.append(slot_id)
        finally:self.refresh_login_slots()
        self.info('Đã thêm '+str(len(saved))+' Muse slot với proxy HTTP.\n'
                  'Nhấp đúp lần lượt từng tài khoản để đăng nhập.\n'
                  'Hãy tự xóa file CSV chứa mật khẩu sau khi dùng.')

    def _selected_login_slot(self):
        pid=selected_id(self.login_slots)
        if not pid:raise ValueError('Chọn tài khoản Muse trước khi mở Chrome.')
        profile=self.muse_profile(pid)
        if not profile:raise ValueError('Muse Profile không tồn tại.')
        return profile

    def open_muse_monitor(self,profile_id=None):
        from .r8_ui import Runner
        import threading
        from .login_manager import run_monitor
        if profile_id is None:
            profiles=self.muse_profile_rows()
            if not profiles:raise ValueError('Chưa có Muse Profile')
            labels=[p['label']+' · '+p['id'] for p in profiles]
            label,ok=QInputDialog.getItem(self,'Theo dõi tài khoản Muse','Chọn Profile',labels,0,False)
            if not ok:return
            profile_id=profiles[labels.index(label)]['id']
        if profile_id in self.monitor_workers:
            self.info('Chrome xem tài khoản đang mở. Dùng cửa sổ hiện có hoặc đóng cửa sổ để mở lại.');return
        p=self.muse_profile(profile_id)
        if not p:raise ValueError('Profile không tồn tại')
        if any(w.isRunning() and getattr(w,'slot_id',None)==profile_id for w in self.login_workers):raise ValueError('Profile đang dùng để đăng nhập')
        if len(self.monitor_workers)>=2:raise ValueError('Tối đa 2 cửa sổ theo dõi cục bộ để giữ máy mượt')
        if not self.confirm('Mở Chrome Profile đăng nhập cục bộ để xem tài khoản. Đây không phải cửa sổ Chrome nội bộ của Muse2API. Chỉ theo dõi, không thao tác tạo/xóa Job trong khi Studio chạy. Tiếp tục?'):return
        password=read_proxy_password(profile_id);stop=threading.Event()
        from .cp07_live_profile_bridge import monitor_scope
        monitor_home,source_root=monitor_scope(self.store)
        w=Runner(lambda notify:run_monitor(p,password,monitor_home,stop,source_root=source_root),self);self.monitor_workers[profile_id]=(w,stop)
        w.failure.connect(self.error);w.finished.connect(lambda:self.monitor_workers.pop(profile_id,None));w.finished.connect(w.deleteLater);w.start()
    def do_doubleclick_login(self):
        from .cp07_live_profile_bridge import require_local
        require_local(self.store)
        if not self.login_cookie_consent.isChecked():
            raise ValueError('Cần xác nhận cho phép đồng bộ phiên Muse vào gateway cục bộ.')
        profile=self._selected_login_slot()
        if any(w.isRunning() and getattr(w,'slot_id',None)==profile['id'] for w in self.login_workers):
            raise ValueError('Profile này đang mở Chrome. Hãy dùng cửa sổ đang mở.')
        if sum(1 for w in self.login_workers if w.isRunning()) >= 2:
            raise ValueError('Đang có 2 Chrome đăng nhập. Để giữ máy mượt, hãy hoàn thành một phiên trước.')
        if not self.gateway_manager.port_busy():
            if not self.gateway_manager.installed():
                raise ValueError('Muse2API chưa được cài. Bấm CÀI MUSE2API một lần trước khi nhấp đúp tài khoản.')
            self.gateway_manager.start()
            self.show_gateway_state()
        password=read_proxy_password(profile['id'])
        # Fetch local key from manager if UI key is blank. Never persist token in SQLite.
        if not self.muse_token.text():self.do_load_gateway_key()
        client=self.muse_client()
        # UI must remain responsive while browser is open for the human login.
        progress_id=self.progress_begin('MUSE_LOGIN','Đăng nhập Muse '+profile['label'],profile['id'],
                                        account_id=profile.get('gateway_account_id',''))
        w=LoginWorker(profile,password,APP_HOME,client,self)
        w.progress_id=progress_id
        w.slot_id=profile['id']
        self.login_workers.add(w)
        w.stage.connect(lambda text:(self.login_status.setText(text),
                                     self.progress_update(progress_id,str(text),state='RUNNING',clear_percent=True)))
        w.completed.connect(self.login_completed)
        w.failed.connect(lambda ex,work=progress_id:(self.progress_failed(work,ex),self.error(ex)))
        w.finished.connect(lambda ww=w:self.login_workers.discard(ww))
        self.login_status.setText('Kiểm tra proxy HTTP rồi mở Chrome…')
        w.start()

    def login_completed(self,res):
        work=next((x.progress_id for x in self.login_workers
                   if getattr(x,'slot_id',None)==res['profile_id']),None)
        if work:self.progress_done(work,'Chrome login và đồng bộ phiên hoàn thành')
        self.store.set_login_status(res['profile_id'],'ĐÃ ĐỒNG BỘ MUSE2API',
                                    res['gateway_account_id'],res['proxy_exit_ip'])
        self.refresh_login_slots()
        self.login_status.setText('Đã nhận phiên Muse và gán proxy. Chrome đã đóng để giải phóng Profile.')
        self.info('Muse đã được nhập vào Muse2API với proxy riêng.\n'
                  'Gateway Account ID: '+res['gateway_account_id']+'\n'
                  'Bước tiếp theo: bấm TEST PHIÊN MUSE trong bảng Account Pool trước khi tạo video.')
        self.do_refresh_accounts()

    def do_remove_login_slot(self):
        from .cp07_live_profile_bridge import require_local
        require_local(self.store)
        p=self._selected_login_slot()
        if any(w.isRunning() and getattr(w,'slot_id',None)==p['id'] for w in self.login_workers):
            raise ValueError('Hãy đóng Chrome login trước khi gỡ slot.')
        if not self.confirm('Gỡ '+p['label']+' khỏi danh sách Chrome Login R4?\n'
                            'Tool KHÔNG xóa thư mục Chrome Profile hay tài khoản trong Muse2API. '
                            'Sau khi gỡ, mật khẩu proxy trong Windows sẽ bị bỏ.'):
            return
        self.store.remove_login_profile(p['id'])
        remove_proxy_password(p['id'])
        self.refresh_login_slots()

    def show_gateway_state(self):
        mgr=self.gateway_manager
        self.gateway_state.setText(
            'Đã cài Muse2API '+RELEASE if mgr.installed()
            else 'Chưa cài gateway • Cần Internet để tải mã nguồn và thư viện lần đầu')
        if mgr.running_owned():
            self.gateway_state.setText('Muse2API đang chạy do tool quản lý (PID '+str(mgr.managed_pid() or (mgr._proc.pid if mgr._proc else 'đang xác minh'))+')')
        elif mgr.port_busy():
            self.gateway_state.setText('Port 18610 đang được sử dụng (gateway ngoài tool hoặc dịch vụ khác)')

    def do_install_gateway(self):
        if self.gateway_manager.installed():
            raise ValueError('Đã có Muse2API; để bảo vệ cookie và proxy, không tự ghi đè khi cài lại.')
        if not self.confirm('Tải mã nguồn Muse2API '+RELEASE+' từ GitHub (czg86389-hub) và chạy pip cài thư viện '
                            'trong Python venv riêng? Đây là mã cộng đồng có quyền dùng cookie Muse. '
                            'Không cần Git. Bạn phải tin tưởng và chấp nhận quyền chạy mã bên thứ ba.'):
            return
        n=self.gateway_concurrency.value()
        self.statusBar().showMessage('Đang cài Muse2API trong worker; không tự gửi job Muse...')
        def ok(result):
            self.show_gateway_state()
            self.info('Cài Muse2API thành công, chưa đăng nhập Muse hoặc tạo video.\n'+
                      'Nguồn: '+result['installed']+'\nSHA256 snapshot: '+result['sha256']+'\n'+
                      'Bấm KHỞI ĐỘNG rồi nạp key và mở Dashboard.')
        self.tracked_worker('GATEWAY_INSTALL','Cài Muse2API Local','Muse2API',
                            lambda report:install_gateway(APP_HOME,n),ok)

    def do_start_gateway(self):
        if not self.confirm('Khởi động Muse2API cục bộ ở 127.0.0.1:18610? '
                            'Gateway có thể giữ tài khoản Muse/cookie ở thư mục gateway/data trên máy.'):
            return
        result=self.gateway_manager.start()
        self.show_gateway_state()
        self.info('Đã gọi khởi động Muse2API (PID '+str(result['pid'])+').\n'+
                  'Không đồng nghĩa tài khoản Muse đã tạo video thành công.\nLog: '+result['log'])

    def do_stop_gateway(self):
        if not self.confirm('Dừng tiến trình Muse2API do tool này khởi động? '
                            'Không chọn khi đang tạo video hoặc tải file.'):
            return
        if self.r8.busy() or self.workers:raise ValueError('Cần kết thúc tác vụ Studio trước khi dừng Muse2API')
        if self.pid and self.r8.auto_enabled(self.pid):self.r8.set_auto(self.pid,'hold')
        self.gateway_control.muse_ready_observed=False
        def ok(_):
            self.show_gateway_state();self.info('Đã dừng mềm Muse2API do Tool quản lý; GPT2API giữ nguyên.')
        self.tracked_worker('GATEWAY_STOP','Dừng Muse2API','Muse2API',lambda report:self.gateway_manager.stop(),ok)

    def do_gateway_set_concurrency(self):
        n=self.gateway_concurrency.value()
        if not self.confirm('Đặt '+str(n)+' job tạo ảnh/video đồng thời cho Muse2API? '
                            'Cần dừng gateway do tool quản lý trước khi thay đổi.'):
            return
        self.gateway_manager.update_concurrency(n)
        self.info('Đã lưu giới hạn '+str(n)+' job. Khởi động gateway lại để áp dụng.')

    def do_open_extension(self):
        folder=self.gateway_manager.directory/'extension'
        if not folder.is_dir():
            raise ValueError('Chưa cài Muse2API hoặc không tìm thấy thư mục extension')
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
        self.info('Mở Chrome -> chrome://extensions -> Developer mode -> Load unpacked, '
                  'chọn thư mục extension vừa mở. Đăng nhập từng Muse của bạn trước khi import.')

    def _restore_muse_policy(self):
        from . import hf14_policy as hp
        a,b=hp.restore_muse(hp.read(self._muse_pref_path),self.muse_url.text(),self.muse_token.text())
        for widget,value in ((self.muse_browser_confirm,a),(self.muse_video_ref_experiment,b)):
            widget.blockSignals(True);widget.setChecked(value);widget.blockSignals(False)
    def _save_muse_policy(self):
        from . import hf14_policy as hp
        scope=hp.muse_scope(self.muse_url.text(),self.muse_token.text())
        if scope:hp.write(self._muse_pref_path,{'scope':scope,'confirmed':self.muse_browser_confirm.isChecked(),'reference':self.muse_video_ref_experiment.isChecked()})
    def load_local_muse_keys(self):
        # Explicit external key source can be read without starting a service.
        if self.muse_url.text().strip().rstrip('/')!='http://127.0.0.1:18610':return False
        from .local_gateway import studio_muse_keys
        try:keys=studio_muse_keys(self.gateway_manager.directory)
        except Exception:return False
        if keys and self.muse_url.text().strip().rstrip('/')=='http://127.0.0.1:18610':
            self.muse_token.setText(keys['client']);self.muse_admin_token.setText(keys.get('admin',keys['client']));return True
        return False
    def save_local_muse_keys(self):
        from .local_gateway import save_muse_keys
        if self.muse_url.text().strip().rstrip('/')!='http://127.0.0.1:18610':raise ValueError('Chỉ lưu key cho Muse2API 127.0.0.1:18610.')
        if (self.gateway_manager.directory/'.env').is_file():raise ValueError('Muse đã có cấu hình cục bộ .env; Studio tự đọc key hiện có. Không ghi đè cấu hình.')
        save_muse_keys(self.muse_token.text().strip(),self.muse_admin_token.text().strip());self.info('Đã lưu key Muse ngoài bằng DPAPI của tài khoản Windows hiện tại.')
    def do_load_gateway_key(self):
        self.muse_url.setText('http://127.0.0.1:18610')
        if not self.load_local_muse_keys():raise ValueError('Chưa tìm thấy key trong cấu hình Muse đã cài hoặc kho DPAPI.')
        self.statusBar().showMessage('Đã nạp key Muse cục bộ; không xuất vào ZIP/SQLite.',12000)

    def _account_rows(self,raw):
        if isinstance(raw,dict):
            raw=raw.get('accounts') or raw.get('items') or raw.get('data') or []
        if not isinstance(raw,list):
            raise ValueError('Muse2API trả danh sách tài khoản sai cấu trúc')
        profiles={p['gateway_account_id']:p for p in self.muse_profile_rows()
                  if p.get('gateway_account_id')}
        result=[]
        for acct in raw[:20]:
            if not isinstance(acct,dict):
                continue
            aid=str(acct.get('id') or '')
            # Read only public network diagnostics; no password or cookie in DB.
            result.append(reconcile_account(acct,self.store.proxy_check(aid),profiles.get(aid)))
        return result

    def _pool_account_details(self, aid):
        for r in range(self.proxy_accounts.rowCount()):
            cell=self.proxy_accounts.item(r,0)
            if cell and cell.text()==aid:
                def field(col):
                    x=self.proxy_accounts.item(r,col)
                    return x.text() if x else ''
                return field(1), field(3)
        return '', ''

    def _fill_proxy_account_rows(self, accounts):
        # Refresh must not reset chosen row, username and password helper text.
        chosen=selected_id(self.proxy_accounts)
        self.proxy_accounts.blockSignals(True)
        try:
            fill_table(self.proxy_accounts,accounts,
                       ['id','label','enabled','proxy','exit_ip','status','checked_at'])
            for index,acct in enumerate(accounts):
                if acct['id']==chosen:
                    self.proxy_accounts.selectRow(index)
                    break
        finally:
            self.proxy_accounts.blockSignals(False)
        if selected_id(self.proxy_accounts):
            self.proxy_selected()

    def do_refresh_accounts(self):
        client=self.muse_client()
        def done(raw):
            accounts=self._account_rows(raw)
            self._fill_proxy_account_rows(accounts)
            self.statusBar().showMessage('Muse2API trả '+str(len(accounts))+
                ' tài khoản; IP lấy từ lần TEST gần nhất nếu API danh sách không trả IP.',12000)
        self.run_worker(client.accounts,done)

    def proxy_selected(self):
        # Password stays masked/blank and is read from Windows only on TEST/SAVE.
        self.proxy_password.clear()
        self.proxy_user.clear()
        items=self.proxy_accounts.selectedItems()
        if not items:
            self.pool_secret_hint.setText('Chọn một Muse Account để tự đồng bộ proxy từ ĐĂNG NHẬP MUSE.')
            return
        r=items[0].row()
        def field(col):
            c=self.proxy_accounts.item(r,col)
            return c.text() if c else ''
        aid=field(0)
        slot=find_login_slot(aid,self.store.login_profiles(),
                             account_label=field(1),gateway_server=field(3))
        if slot:
            self.proxy_server.setText(slot['proxy_server'])
            self.proxy_user.setText(slot['proxy_username'])
            self.proxy_password.setPlaceholderText('Đã lưu trong Windows — tự dùng khi TEST/LƯU')
            self.pool_secret_hint.setText('Đã liên kết '+slot['label']+' → Account '+aid+'. '
                                          'Proxy user/password được lấy từ ĐĂNG NHẬP MUSE; '
                                          'không phải nhập lại password.')
        else:
            self.proxy_server.setText('' if field(3)=='Mặc định' else field(3))
            self.proxy_password.setPlaceholderText('Chưa liên kết Muse Login — nhập password nếu proxy cần xác thực')
            self.pool_secret_hint.setText('Account này chưa liên kết duy nhất với Muse Login. '
                                          'Để tự dùng proxy, hãy nhấp đúp Muse ở khung ĐĂNG NHẬP MUSE trước.')

    def _selected_proxy_account(self):
        aid=selected_id(self.proxy_accounts)
        if not aid:raise ValueError('Chọn một account trong bảng trước')
        return aid

    def _proxy_data(self):
        aid=self._selected_proxy_account()
        account_label,gateway_server=self._pool_account_details(aid)
        return resolve_pool_proxy(
            aid,self.proxy_server.text(),self.proxy_user.text(),self.proxy_password.text(),
            profiles=self.store.login_profiles(),account_label=account_label,
            gateway_server=gateway_server,read_secret=read_proxy_password)

    def _show_account_result(self,aid,ip,state,checked_at=''):
        for r in range(self.proxy_accounts.rowCount()):
            item=self.proxy_accounts.item(r,0)
            if item and item.text()==aid:
                self.proxy_accounts.setItem(r,4,QTableWidgetItem(ip))
                if state:
                    self.proxy_accounts.setItem(r,5,QTableWidgetItem(state))
                if checked_at:
                    self.proxy_accounts.setItem(r,6,QTableWidgetItem(checked_at))
                return

    def do_proxy_test(self):
        aid=self._selected_proxy_account();proxy=self._proxy_data();client=self.muse_client()
        def done(data):
            if not isinstance(data,dict):
                raise ValueError('Gateway trả phản hồi kiểm tra proxy không hợp lệ')
            saved=data.get('tested_saved_proxy') is True
            reachable=data.get('proxy_reachable')
            exit_ip=str(data.get('exit_ip') or '').strip()
            if saved and isinstance(reachable,bool):
                self.store.save_proxy_check(aid,proxy['server'],data)
                check=self.store.proxy_check(aid)
                from .proxy_status import safe_time
                when=safe_time(check.get('checked_at')) if check else ''
                if reachable:
                    ip=(exit_ip+' (test gần nhất)') if exit_ip else 'Proxy OK • chưa có IP'
                    status=('OK' if data.get('session_ok') is True else
                            ('Lỗi phiên' if data.get('session_ok') is False else 'Chưa kiểm tra'))
                else:
                    ip='Không kết nối';status='Proxy lỗi'
                self._show_account_result(aid,ip,status,when)
            else:
                # Unsaved test does not validate or overwrite the account's
                # SAVED proxy. Make that distinction visible immediately.
                label=(exit_ip+' (proxy thử, chưa lưu)' if reachable and exit_ip
                       else 'Proxy thử lỗi (chưa lưu)' if reachable is False
                       else 'Proxy thử: chưa rõ kết quả')
                self._show_account_result(aid,label,'Proxy thử — chưa lưu','')
            # Never render the proxy payload: it can carry credentials.
            self.info('TEST PROXY: '+json.dumps(
                {key:data.get(key) for key in ('proxy_reachable','exit_ip',
                         'session_ok','workspace_status','tested_saved_proxy')},
                ensure_ascii=False,indent=2)[:1500])
        self.run_worker(lambda:client.proxy_test(aid,proxy),done)

    def do_proxy_save(self):
        from .cp07_live_profile_bridge import require_local
        require_local(self.store)
        aid=self._selected_proxy_account();proxy=self._proxy_data();client=self.muse_client()
        if not self.confirm('Lưu proxy mới cho '+aid+'? Không đổi proxy khi Muse đang tạo video. '
                            'Cookie/Proxy được gateway lưu ở ổ đĩa, KHÔNG nằm trong ZIP ChatGPT.'):
            return
        def done(data):
            self.proxy_password.clear()
            # A new saved proxy invalidates the previous IP/session result even
            # when the server address is unchanged but credentials have changed.
            self.store.invalidate_proxy_check(aid,proxy['server'])
            self._show_account_result(aid,'Chưa kiểm tra (proxy vừa lưu)','Chưa kiểm tra','—')
            self.statusBar().showMessage('Đã lưu proxy cho '+aid+'. TEST PROXY để xác minh IP mới.',12000)
            self.do_refresh_accounts()
        self.run_worker(lambda:client.proxy_save(aid,proxy),done)

    def do_import_proxy_csv(self):
        from .cp07_live_profile_bridge import require_local
        require_local(self.store)
        path=choose_file(self,'Chọn CSV proxy riêng từng Muse','CSV (*.csv)')
        if not path:return
        account_ids=[self.proxy_accounts.item(i,0).text() for i in range(self.proxy_accounts.rowCount())
                     if self.proxy_accounts.item(i,0)]
        batch=read_proxy_csv(path,account_ids)
        if not self.confirm('Sắp TEST và LƯU proxy cho '+str(len(batch))+' Muse từ CSV có thể chứa mật khẩu. '
                            'Chỉ tài khoản có proxy reachable mới được lưu. Không có retry mù quáng. '
                            'Bạn phải tự bảo vệ/xóa CSV sau khi dùng; không đưa lên ChatGPT. Tiếp tục?'):
            return
        client=self.muse_client()
        def work():
            results=[]
            for aid,proxy in batch:
                try:
                    test=client.proxy_test(aid,proxy)
                    if not isinstance(test,dict) or not test.get('proxy_reachable'):
                        results.append((aid,'TEST FAIL — bỏ qua'))
                        continue
                    client.proxy_save(aid,proxy)
                    results.append((aid,'ĐÃ LƯU — cần TEST proxy mới'))
                except Exception:
                    # Do not leak proxy URL/credentials from exception strings.
                    results.append((aid,'LỖI — chưa xác nhận lưu'))
            return results
        def done(items):
            for aid,state in items:
                if state.startswith('ĐÃ LƯU'):
                    self.store.invalidate_proxy_check(aid)
            self.info('KẾT QUẢ NHẬP PROXY:\n'+'\n'.join(f'{aid}: {state}' for aid,state in items))
            self.do_refresh_accounts()
        self.run_worker(work,done)

    def do_account_test(self):
        aid=self._selected_proxy_account();client=self.muse_client()
        def done(data):
            if isinstance(data,dict) and isinstance(data.get('ok'),bool):
                verified=data['ok']
                self.store.set_proxy_session(aid,verified)
                for r in range(self.proxy_accounts.rowCount()):
                    cell=self.proxy_accounts.item(r,0)
                    if cell and cell.text()==aid:
                        self.proxy_accounts.setItem(r,5,QTableWidgetItem('OK' if verified else 'Lỗi phiên'))
                        break
            self.statusBar().showMessage('Đã test phiên tài khoản '+aid+'. Kiểm tra Dashboard trước khi tạo video.',12000)
            safe_fields=('ok','status','success','message','note')
            safe_data={k:str(data[k])[:160] for k in safe_fields if k in data} if isinstance(data,dict) else {}
            self.info('Test phiên Muse hoàn tất, KHÔNG chứng nhận chức năng tạo video thực.\n'+
                      json.dumps(safe_data,ensure_ascii=False,indent=2))
        self.run_worker(lambda:client.account_test(aid),done)

    def muse_client(self):
        return MuseClient(self.muse_token.text().strip(), self.muse_url.text().strip(),
                          admin_key=self.muse_admin_token.text().strip())

    def refresh_muse(self):
        if not self.pid:return
        fill_table(self.accounts_table,[{'gateway':'LOCAL','mode':'AUTO_POOL','status':'Gateway cần kiểm tra / chưa nghiệm thu browser'}],['gateway','mode','status'])
        self.muse_account_select.blockSignals(True)
        self.muse_account_select.clear()
        self.muse_account_select.addItem('AUTO_POOL (Muse2API tự chọn account)','AUTO_POOL')
        self.muse_account_select.blockSignals(False)
        old=self.muse_shot_select.currentData();self.muse_shot_select.blockSignals(True);self.muse_shot_select.clear()
        for sh in self.store.shots(self.pid):
            scene=self.store.scene(self.pid,sh['scene_id'])
            if scene and self.store.gates(scene)['B']:
                self.muse_shot_select.addItem(sh['id']+' — '+sh['status'],sh['id'])
        idx=self.muse_shot_select.findData(old)
        if idx>=0:self.muse_shot_select.setCurrentIndex(idx)
        self.muse_shot_select.blockSignals(False)
        records=self.store.jobs(self.pid)
        checks={x['work_id']:x for x in self.store.progress_rows(self.pid,500)}
        for job in records:
            p=checks.get(job['id'])
            job['pct_display']=(str(p['percent'])+'%' if p and p['percent'] is not None else '—')
            job['stage_display']=p['stage'] if p else ('Chưa có lịch sử tiến độ' if job['status'] not in ('completed','DOWNLOADED') else 'Đã xử lý trước R5')
        fill_table(self.jobs_table,records,['id','shot_id','account_email','provider_jobid','status',
                                            'pct_display','stage_display','asset_id'])

    def do_open_muse_dashboard(self):
        from .providers import _local_base
        QDesktopServices.openUrl(QUrl(_local_base(self.muse_url.text()) + '/admin'))

    def do_verify_muse(self):
        # A local GET observation is not a live upstream session/media test.
        # Keep the shared System/Overview/Live Monitor readout in sync with
        # this explicit check; never mark every registered account ready.
        if getattr(self,'_muse_verify_inflight',False):return
        client=self.muse_client()
        status=getattr(getattr(self,'gateway_control',None),'muse_status',None)
        self._muse_verify_inflight=True
        if status is not None:status.setText('Muse2API: đang kiểm tra cục bộ…')
        def work():
            health=client.health()
            models=health.get('gateway_models')
            data={'local_gateway_responds':True,
                  'models_reported':len(models['data']) if isinstance(models,dict) and isinstance(models.get('data'),list) else 'unknown'}
            if client.admin_key:
                accounts=client.accounts()
                rows=accounts if isinstance(accounts,list) else accounts.get('accounts') if isinstance(accounts,dict) else None
                data['account_count']=len(rows) if isinstance(rows,list) else 'unknown'
            return data
        def finished(data):
            self._muse_verify_inflight=False
            if status is not None:
                from datetime import datetime
                status.setText('Muse2API: phản hồi cục bộ lúc '+datetime.now().strftime('%H:%M:%S')+
                    ' · Model: '+str(data.get('models_reported','unknown'))+
                    ' · Tài khoản đã đọc: '+str(data.get('account_count','unknown'))+
                    ' · Chưa xác minh phiên / tạo media')
            self.info('Muse2API kiểm tra cục bộ (không chứng minh có video thật):\n'+json.dumps(data,ensure_ascii=False,indent=2)[:4900])
        def failed(err):
            self._muse_verify_inflight=False
            if status is not None:status.setText('Muse2API: lần kiểm tra cục bộ thất bại · chưa xác minh')
            self.error(err)
        try:
            self.tracked_worker('MUSE_GATEWAY','Kiểm tra Muse2API gateway','do_verify_muse',
                                lambda report:work(),finished,failed)
        except BaseException:
            self._muse_verify_inflight=False
            if status is not None:status.setText('Muse2API: chưa thực hiện được kiểm tra cục bộ')
            raise

    def native_dialog(self):
        from PySide6.QtWidgets import QDialog
        pid=self.require_pid(); dlg=QDialog(self);dlg.setWindowTitle('V6 — Hàng đợi tạo ảnh / duyệt');dlg.resize(1040,650)
        layout=QVBoxLayout(dlg);layout.addWidget(label('Duyệt Gate A → tạo ảnh đủ điều kiện → xem ảnh → khóa candidate. Chỉ gửi khi bạn bấm xác nhận.'))
        tbl=table(['Slot','Owner','Loại ảnh','Trạng thái']);layout.addWidget(tbl)
        preview=QLabel('Chọn ảnh để xem');preview.setAlignment(Qt.AlignCenter);preview.setMinimumHeight(220);layout.addWidget(preview)
        candidates=combo([]);layout.addWidget(candidates)
        def refresh():
            from .asset_reuse import sync
            sync(self.store,pid)
            old=selected_id(tbl); data=[]
            for slot in native.rows(self.store,pid):
                state='ĐÃ KHÓA' if slot['selected_asset_id'] else 'CHỜ'
                if not slot['selected_asset_id']:
                    try:native.prepare(self.store,pid,slot['slot_id']);state='SẴN SÀNG / có thể tạo thêm'
                    except Exception as ex:state=str(ex)
                data.append(dict(slot,state=state))
            fill_table(tbl,data,['slot_id','owner_id','role','state'])
            for i,x in enumerate(data):
                if x['slot_id']==old:tbl.selectRow(i);break
        def show_candidate():
            aid=candidates.currentData(); a=self.store.asset(pid,aid) if aid else None
            if a:self.show_gallery_pixmap(preview,a['local_path'])
            else:preview.clear();preview.setText('Chưa có candidate')
        def choose_slot():
            sid=selected_id(tbl); candidates.clear()
            for a in self.store.many("SELECT DISTINCT l.asset_id,l.local_path FROM native_attempts n JOIN asset_library l ON l.asset_id=n.asset_id WHERE n.slot_id=? AND n.project_id=?",(sid,pid)):
                candidates.addItem(Path(a['local_path']).name,a['asset_id'])
            show_candidate()
        candidates.currentIndexChanged.connect(show_candidate);tbl.itemSelectionChanged.connect(choose_slot)
        def send(batch=False):
            if self.pid!=pid:raise ValueError('Dự án đã đổi')
            if not self.muse_browser_confirm.isChecked():raise ValueError('Xác nhận Muse thật trước')
            active=self.store.one("SELECT COUNT(*) n FROM muse_jobs WHERE LOWER(status) IN ('submitting','unknown','started','queued','pending','running','processing','in_progress','completed')")['n']
            capacity=max(0,self.gateway_concurrency.value()-active)
            if not capacity:raise ValueError('Đã hết suất đồng thời hoặc còn job chưa rõ')
            ids=[selected_id(tbl)] if not batch else [x['slot_id'] for x in native.rows(self.store,pid)]
            ready=[]
            for sid in ids:
                try:
                    s,spec,refs=native.prepare(self.store,pid,sid)
                    # Batch does not generate extra candidates for slots already having media.
                    if batch and self.store.one("SELECT job_id FROM native_attempts WHERE slot_id=? AND asset_id!=''",(sid,)):continue
                    ready.append((s,spec,refs))
                except Exception:
                    if not batch:raise
                if len(ready)>=capacity:break
            if not ready:raise ValueError('Không có ảnh đủ điều kiện; duyệt Gate A / ảnh cha trước')
            if not self.confirm(f'Gửi {len(ready)} image job thật qua Muse? Có thể tiêu hạn mức.'):return
            for s,spec,refs in ready:self.native_submit(pid,s,spec,refs)
            refresh()
        def approve():
            sid=selected_id(tbl); aid=candidates.currentData()
            if not sid or not aid:raise ValueError('Chọn candidate thật')
            if self.confirm('Bạn đã xem ảnh và muốn khóa ảnh này cho các công việc liên quan?'):
                native.select_candidate(self.store,pid,sid,aid);self.refresh_all();refresh()
        for name,cb in [('LÀM MỚI',refresh),('TẠO ẢNH ĐÃ CHỌN',lambda:send()),('TẠO LÔ ẢNH SẴN SÀNG',lambda:send(True)),('DUYỆT & KHÓA ẢNH',approve)]:
            btn=QPushButton(name);btn.clicked.connect(lambda _,cb=cb:self.safe(cb));layout.addWidget(btn)
        refresh();dlg.exec()
    def native_submit(self,pid,s,spec,refs):
        # Revalidate at submission boundary, including Master reuse and all reference hashes.
        s,spec,refs=native.prepare(self.store,pid,s['slot_id'])
        client=self.muse_client();localid=self.store.save_job(pid,s['slot_id'],'AUTO_POOL','image')
        with self.store.transaction():
            self.store.db.execute('INSERT INTO native_attempts VALUES(?,?,?,?,?)',(localid,pid,s['slot_id'],json.dumps({k:a['asset_id'] for k,a in refs.items()}),''))
        paths=[refs[x]['local_path'] for x in spec['reference_asset_keys']]
        prompt=spec['prompt']+ ('\nAvoid: '+spec['negative_prompt'] if spec.get('negative_prompt') else '')
        def work(report):
            for a in refs.values():
                if file_sha256(a['local_path'])!=a['sha256']:raise ValueError('Ảnh tham chiếu thay đổi')
            result=client.image(prompt,references=paths,size=spec['aspect_ratio'],idempotency_key=localid)
            return verify_response_job(result),result
        def done(data):
            providerid,result=data;assets=(result.get('result') or {}).get('assets') or []
            asset=next((x.get('assetId') for x in assets if x.get('type')=='image'),None)
            self.store.update_job(localid,result.get('status','started'),provider_jobid=providerid,asset_id=asset or '',raw=result)
            self.refresh_all()
        def fail(ex):
            known=str(ex).startswith('Reference không hợp lệ trước khi gửi Muse:') or str(ex)=='Ảnh tham chiếu thay đổi'
            self.store.update_job(localid,'failed' if known else 'UNKNOWN',error=str(ex));self.refresh_all()
        self.tracked_worker('MUSE_IMAGE','Muse tạo '+s['role'],s['slot_id'],work,done,fail,account_id='AUTO_POOL',work_id=localid,finish_mode='remote')

    def muse_ref_paths(self,shot):
        nrefs=native.shot_assets(self.store,self.pid,shot)
        if nrefs is not None:return [(a['asset_id'],a['local_path']) for a in nrefs]
        paths=[]
        direct=json.loads(shot.get('reference_asset_ids') or '[]')
        if direct:
            for aid in direct:
                a=self.store.asset(self.pid,aid)
                if not a or not a['approved'] or not Path(a['local_path']).is_file():
                    raise ValueError('Ảnh tham chiếu chưa được duyệt/không tồn tại: '+aid)
                if a['owner_type']=='character':
                    c=self.store.one('SELECT * FROM characters WHERE project_id=? AND id=?',(self.pid,a['owner_id']))
                    if not c or c['status']!='APPROVED':raise ValueError('Master Character chưa duyệt: '+a['owner_id'])
                elif a['owner_type']=='environment':
                    e=self.store.one('SELECT * FROM environments WHERE project_id=? AND id=?',(self.pid,a['owner_id']))
                    if not e or e['status']!='APPROVED':raise ValueError('Master Environment chưa duyệt: '+a['owner_id'])
                elif a['owner_type']=='storyboard':
                    scene=self.store.scene(self.pid,a['owner_id'])
                    if not scene or not self.store.gates(scene)['B']:
                        raise ValueError('Storyboard scene chưa duyệt Gate B: '+a['owner_id'])
                else:raise ValueError('Asset owner không hợp lệ')
                if file_sha256(a['local_path'])!=a['sha256']:raise ValueError('Reference sai SHA-256: '+aid)
                paths.append((aid,a['local_path']))
            if len(paths)>10:raise ValueError('Muse2API giới hạn 10 ảnh mỗi task')
            return paths
        for cid in json.loads(shot['character_ids']):
            row=self.store.one('SELECT * FROM characters WHERE project_id=? AND id=?',(self.pid,cid))
            if not row or row['status']!='APPROVED' or not Path(row['master_path']).is_file():
                raise ValueError('Character Master chưa APPROVED: '+cid)
            paths.append((cid,row['master_path']))
        if shot['environment_id']:
            row=self.store.one('SELECT * FROM environments WHERE project_id=? AND id=?',(self.pid,shot['environment_id']))
            if not row or row['status']!='APPROVED' or not Path(row['master_path']).is_file():
                raise ValueError('Environment Master chưa APPROVED: '+shot['environment_id'])
            paths.append((shot['environment_id'],row['master_path']))
        if len(paths)>10:raise ValueError('Muse2API fork hỗ trợ tối đa 10 image references; hãy chia Shot nếu nhiều hơn')
        return paths
    def _submit(self,shotid,email,quiet=False):
        pid=self.require_pid();token=self.muse_token.text().strip()
        shot=self.store.shot(pid,shotid)
        if not shot:raise ValueError('Shot không tồn tại')
        scene=self.store.scene(pid,shot['scene_id'])
        if not scene or not self.store.gates(scene)['B']:raise ValueError('Chưa duyệt Gate B')
        active=self.store.one("SELECT COUNT(*) n FROM muse_jobs WHERE LOWER(status) IN ('submitting','unknown','started','queued','pending','running','processing','in_progress','completed')")['n']
        if active>=self.gateway_concurrency.value():raise ValueError('Đã hết suất Muse; chờ job hoàn thành/tải xong')
        previous=self.store.active_job_for_shot(pid,shotid)
        if previous:raise ValueError('Shot đã có Muse job '+previous['id']+' ('+previous['status']+'). Kiểm tra/tải trước khi gửi lại')
        refs=self.muse_ref_paths(shot)
        if not email:raise ValueError('Chưa chọn tài khoản Muse')
        if not token:raise ValueError('Chưa có Muse2API client key')
        # Durable state before network request. Unknown outcomes are NOT automatically retried.
        if not self.muse_browser_confirm.isChecked():
            raise ValueError('Chưa xác nhận Muse2API browser driver thật; mock không được dùng cho sản xuất')
        if refs and not self.muse_video_ref_experiment.isChecked():
            raise ValueError('Shot có Character/Environment Master, nhưng tham số image reference cho video trên nhánh này chưa được xác minh. '
                             'Muốn thử thật, đánh dấu ô THỬ VIDEO REFERENCE và kiểm tra kỹ video đầu ra; không tự bỏ reference.')
        project=self.store.project(pid)
        allow_refs=self.muse_video_ref_experiment.isChecked()
        client=self.muse_client()
        # Manual native video submit may use only a previously validated direction.
        # Full Film runs the same validator/correction loop automatically.
        planned=None
        if dialogue_r7.strict(shot):
            from .hf16_direction import approved
            planned=approved(self.store,pid,shot)[1]
        localid=self.store.save_job(pid,shotid,email)
        def work():
            prompt=dialogue_r7.prompt_for(shot)
            if planned:prompt+='\nHF16 validated direction (preserve approved story and locked speech):\n'+planned
            if refs:
                prompt+='\n\nSTRICT REFERENCE BINDING: '+', '.join(refid for refid,_ in refs)
            from .hf14_policy import write
            write(APP_HOME/'hf16'/pid/'muse_prompt_receipts'/(localid+'.json'),{'job_id':localid,'target':shotid,'kind':'video','prompt':prompt,'prompt_sha256':dialogue_r7.sha256(prompt.encode()),'state':'PREPARED_FOR_SUBMISSION_NOT_PROVIDER_CONFIRMED'})
            result=client.video(prompt, references=[path for _,path in refs],
                                duration=shot['duration_sec'], size=project['aspect'],
                                allow_unverified_references=allow_refs, idempotency_key=localid)
            return verify_response_job(result),result
        def done(data):
            providerid,raw=data
            assets=(raw.get('result') or {}).get('assets') or []
            asset=next((x.get('assetId') for x in assets if x.get('type')=='video'),None)
            self.store.update_job(localid,raw.get('status','started'),provider_jobid=providerid,asset_id=asset or '',raw=raw)
            self.refresh_all()
            if not quiet:self.info('Muse2API nhận task: '+providerid+'\nTrạng thái: '+raw.get('status','started'))
        def error_cb(ex):
            # Submission could have happened before network timeout: UNKNOWN is safest.
            known=str(ex).startswith('Reference không hợp lệ trước khi gửi Muse:')
            self.store.update_job(localid,'failed' if known else 'UNKNOWN',error=str(ex))
            self.refresh_all();self.error(('Lỗi reference trước khi gửi: ' if known else 'Không xác định trạng thái gửi job. Không tự thử lại! ')+str(ex))
        self.tracked_worker('MUSE_SUBMIT','Muse tạo video Shot '+shotid,shotid,
                            lambda report:work(),done,error_cb,account_id=email,
                            work_id=localid,finish_mode='remote')
        return localid
    def do_send_shot(self):
        shot=self.muse_shot_select.currentData()
        email=self.muse_account_select.currentData()
        if not shot or not email:raise ValueError('Chưa chọn Shot')
        if not self.confirm(f'Gửi {shot} qua Muse2API AUTO_POOL? Có thể tiêu hạn mức Muse; không gửi lại khi trạng thái chưa rõ.'):return
        self._submit(shot,email)
        self.refresh_all()
    def do_batch(self):
        pid=self.require_pid()
        if not self.muse_browser_confirm.isChecked():
            raise ValueError('Chưa xác nhận Muse2API browser driver thật')
        eligible=[]
        for sh in self.store.shots(pid):
            sc=self.store.scene(pid,sh['scene_id'])
            if sc and self.store.gates(sc)['B'] and not sh['media_path'] and not self.store.active_job_for_shot(pid,sh['id']):
                eligible.append(sh)
        if not eligible:raise ValueError('Không có Shot mới đã duyệt Gate B')
        active=self.store.one("SELECT COUNT(*) n FROM muse_jobs WHERE LOWER(status) IN ('submitting','unknown','started','queued','pending','running','processing','in_progress','completed')")['n']
        count=min(self.muse_batch.value(),len(eligible),max(0,self.gateway_concurrency.value()-active))
        if not count:raise ValueError('Đã hết suất Muse')
        if not self.confirm(f'Gửi {count} Shot qua Muse2API AUTO_POOL? Gateway tự chọn account; '
                            'không đảm bảo mỗi Shot dùng một account khác nhau. Có thể tiêu hạn mức Muse.'):return
        for sh in eligible[:count]:
            self._submit(sh['id'],'AUTO_POOL')
        self.refresh_all()
    def do_poll_job(self):
        jobid=selected_id(self.jobs_table)
        if not jobid:raise ValueError('Chưa chọn job')
        self._poll_job(jobid)
    def _poll_job(self,jobid):
        if jobid in self.muse_polling:return
        old=self.store.one('SELECT * FROM muse_jobs WHERE id=?',(jobid,))
        if not old or not old['provider_jobid']:raise ValueError('Job chưa có provider jobid')
        token=self.muse_token.text().strip()
        if not token:raise ValueError('Chưa nhập Muse2API client key')
        if not (old['provider_jobid'].startswith('task_') or old['provider_jobid'].startswith('img_')
                or old['provider_jobid'].startswith('image_')):
            raise ValueError('Job không có Muse2API task_id hợp lệ; không poll nhầm job legacy.')
        base_url=self.muse_url.text().strip()
        self.muse_polling.add(jobid)
        def ok(r):
            self.muse_polling.discard(jobid)
            self._job_polled(jobid,r)
        def fail(ex):
            self.muse_polling.discard(jobid)
            self.statusBar().showMessage('Muse2API Poll thất bại: '+str(ex)[:200],12000)
        self.run_worker_custom(lambda:MuseClient(token,base_url).job(old['provider_jobid'],old['kind']),ok,fail)
    def _job_polled(self,id_,resp):
        status=resp.get('status','UNKNOWN');assets=(resp.get('result') or {}).get('assets') or []
        target_kind=(self.store.one('SELECT kind FROM muse_jobs WHERE id=?',(id_,)) or {}).get('kind','video')
        asset=next((x.get('assetId') for x in assets if x.get('type')==target_kind),None)
        self.store.update_job(id_,status,asset_id=asset or '',raw=resp,error=str(resp.get('error','')))
        progress=self.store.one('SELECT work_id FROM workflow_progress WHERE work_id=?',(id_,))
        if not progress:
            job=self.store.one('SELECT * FROM muse_jobs WHERE id=?',(id_,))
            self.store.start_progress(job['project_id'],'MUSE_IMAGE' if target_kind=='image' else 'MUSE_SUBMIT',
                                      'Muse xử lý '+job['shot_id'],job['shot_id'],job['account_email'],work_id=id_)
        pct=remote_percent(resp)
        if status in ('queued','started','processing','pending','running'):
            self.store.set_progress(id_,stage='Muse đang tạo media • '+status,
                                    state='WAITING_REMOTE',percent=pct,
                                    detail=('API báo '+str(pct)+'%' if pct is not None else 'Muse không trả % tiến độ'),
                                    clear_percent=pct is None)
        elif status=='completed':
            self.store.set_progress(id_,stage='Muse tạo xong, chờ tải media',state='WAITING_REMOTE',
                                    detail='Tác vụ tạo xong; chưa tải xong file',clear_percent=True)
        elif status in ('failed','error','cancelled','UNKNOWN'):
            self.store.set_progress(id_,stage='Muse báo '+status,
                                    state='FAILED' if status!='UNKNOWN' else 'INTERRUPTED',
                                    detail=str(resp.get('error') or status)[:250],clear_percent=True)
        self.refresh_all();self.statusBar().showMessage(f'Muse2API job {id_}: {status}'+(' | asset ready' if asset else ''),12000)
    def do_download_job(self):
        jid=selected_id(self.jobs_table)
        if not jid:raise ValueError('Chưa chọn job')
        self._download_job(jid,auto=False)
    def _download_job(self,jid,auto=False):
        if jid in self.muse_downloading:return
        job=self.store.one('SELECT * FROM muse_jobs WHERE id=?',(jid,))
        if not job or job['status']!='completed' or not job['asset_id']:
            raise ValueError('Muse2API task chưa hoàn thành hoặc chưa có Media URL; hãy Poll')
        is_video=job['kind']=='video'
        pid=job['project_id']
        attempt=self.store.one('SELECT * FROM native_attempts WHERE job_id=?',(jid,))
        slot=native.get_slot(self.store,pid,attempt['slot_id']) if attempt else None
        if not is_video and not slot and not (job['shot_id'].startswith('CHAR_') or job['shot_id'].startswith('LOC_')):
            raise ValueError('Image job không gắn được vào Master')
        typ='png'
        if not is_video:
            result=json.loads(job['response_json'] or '{}')
            assets=(result.get('result') or {}).get('assets') or []
            mime=next((a.get('mime') for a in assets if a.get('assetId')==job['asset_id']),'image/png')
            typ={'image/webp':'webp','image/jpeg':'jpg','image/png':'png'}.get(mime,'png')
        ext='.mp4' if is_video else '.'+typ
        folder='shots' if is_video else 'masters'
        output=media_directory(APP_HOME,pid,folder)/(job['shot_id']+'_'+jid+ext)
        if not auto and not self.confirm('Tải asset về '+str(output)+'?'):return
        token=self.muse_token.text().strip()
        if not token:raise ValueError('Chưa nhập Muse2API client key')
        base_url=self.muse_url.text().strip()
        self.muse_downloading.add(jid)
        def work(report):
            path=MuseClient(token,base_url).download(job['asset_id'],output,
                      'video' if is_video else 'image',progress=report)
            if is_video:meta=probe_media(path)
            else:
                from PIL import Image
                with Image.open(path) as im:im.verify()
                meta={'kind':'image','bytes':Path(path).stat().st_size}
            return path,meta,file_sha256(path)
        def done(v):
            self.muse_downloading.discard(jid)
            path,meta,hashval=v
            if is_video:self.store.set_shot_media(pid,job['shot_id'],path,hashval)
            elif slot:
                aid=self.store.register_media_asset(pid,slot['owner_type'],slot['owner_id'],path,slot['role'])
                with self.store.transaction():
                    self.store.db.execute('UPDATE native_attempts SET asset_id=? WHERE job_id=?',(aid,jid))
            else:
                kind='characters' if job['shot_id'].startswith('CHAR_') else 'environments'
                self.store.register_media_asset(pid,'character' if kind=='characters' else 'environment',job['shot_id'],path,'muse_download')
                owner=self.store.one(f'SELECT * FROM {kind} WHERE project_id=? AND id=?',(pid,job['shot_id']))
                if owner and owner['status']!='APPROVED':self.store.set_master_image(pid,kind,job['shot_id'],path)
            self.store.update_job(jid,'DOWNLOADED',media_path=path)
            self.refresh_all()
            self.statusBar().showMessage('Đã tải Muse2API media cho '+job['shot_id']+' — cần QC/duyệt',15000)
            if not auto:self.info('Đã tải tài sản, chưa tự duyệt: '+json.dumps(meta,ensure_ascii=False,indent=2))
        def fail(ex):
            self.muse_downloading.discard(jid)
            self.statusBar().showMessage('Lỗi tải job '+jid+': '+str(ex)[:200],15000)
        self.tracked_worker('MUSE_DOWNLOAD','Tải media '+job['shot_id'],job['shot_id'],
                            work,done,fail,account_id=job['account_email'],work_id=jid)
    def auto_collect_tick(self):
        if self.r8_busy() or (self.r8 and self.canvas._safe_mode):return
        if not self.muse_auto.isChecked() or not self.muse_token.text().strip():return
        jobs=self.store.many('SELECT * FROM muse_jobs ORDER BY updated_at')
        # Concurrency cap protects UI; no new paid generation submitted automatically.
        for j in jobs:
            if len(self.muse_polling)+len(self.muse_downloading)>=3:break
            if j['status'] in ('started','processing','queued','pending','running','in_progress') and j['provider_jobid'] and j['id'] not in self.muse_polling:
                self.safe(lambda j=j:self._poll_job(j['id']))
            elif j['status']=='completed' and j['asset_id'] and j['id'] not in self.muse_downloading:
                self.safe(lambda j=j:self._download_job(j['id'],auto=True))
    def make_qc(self):
        w=QWidget();v=QVBoxLayout(w)
        v.addWidget(label('QC kỹ thuật = ffprobe; thoại = Faster Whisper local tùy chọn. Mặt, giọng, khẩu hình và nghệ thuật vẫn cần người dùng xem-nghe.'))
        self.qc_table=table(['Shot ID','Scene','Trạng thái QC','File video','Ghi chú']);v.addWidget(self.qc_table)
        self.qc_note=QLineEdit();self.qc_note.setPlaceholderText('Ghi chú kiểm tra hình, tiếng, thoại, lip-sync, camera...');v.addWidget(self.qc_note)
        browse=QPushButton('Gắn MP4 có sẵn vào Shot');browse.clicked.connect(lambda:self.safe(self.do_attach_video))
        inspect=QPushButton('FFPROBE / KIỂM TRA FILE');inspect.clicked.connect(lambda:self.safe(self.do_probe_shot))
        open_=QPushButton('MỞ VIDEO ĐỂ XEM/NGHE');open_.clicked.connect(lambda:self.safe(self.do_open_shot))
        v.addLayout(row(browse,inspect,open_))
        accept=QPushButton('TÔI ĐÃ XEM/NGHE — QC PASS');accept.clicked.connect(lambda:self.safe(lambda:self.do_mark_qc(True)))
        fail=QPushButton('QC FAIL — CẦN SỬA SHOT');fail.clicked.connect(lambda:self.safe(lambda:self.do_mark_qc(False)))
        v.addLayout(row(accept,fail))
        for title,fn in [('PHÂN TÍCH THOẠI LOCAL',self.r7_audio_qc),('XEM BÁO CÁO THOẠI',self.r7_audio_view),('XUẤT ZIP SỬA SHOT',self.r7_repair_export),('NHẬP ZIP SỬA SHOT',self.r7_repair_import)]:
            btn=QPushButton(title);btn.clicked.connect(lambda checked=False,f=fn:self.safe(f));v.addWidget(btn)
        frame=QPushButton('TRÍCH FRAME ĐẦU / GẦN CUỐI (CONTINUITY)');frame.clicked.connect(lambda:self.safe(self.canvas_extract_frames));v.addWidget(frame)
        self.tabs.addTab(w,'07. VIDEO QC')
    def canvas_extract_frames(self):
        from .postproduction import frames
        sh=self.qc_selected();pid=self.require_pid();dest=media_directory(APP_HOME,pid,'continuity',sh['id'])
        self.tracked_worker('CONTINUITY','Trích frame '+sh['id'],sh['id'],lambda report:frames(sh['media_path'],dest),lambda r:self.info(json.dumps(r,ensure_ascii=False,indent=2)))
    def r7_audio_qc(self):
        self.r7_run_audio(self.require_pid(),self.qc_selected())
    def r7_auto_tick(self):
        if self.r8_busy():return
        if not self.r7_auto_audio.isChecked() or getattr(self,'audio_qc_busy',False) or not Path(self.r7_model.text().strip() or '_missing_').joinpath('model.bin').is_file():return
        # Resume pending QC across projects; no paid generation, one CPU worker.
        for sh in self.store.many("SELECT * FROM shots WHERE status='QC_PENDING' AND media_path!='' ORDER BY project_id,id"):
            if not dialogue_r7.strict(sh):continue
            if not Path(sh['media_path']).is_file():continue
            h=sh['media_hash'];ph=dialogue_r7.sha256(sh['prompt'].encode());key=(sh['project_id'],sh['id'],h,ph)
            if key in getattr(self,'r7_audio_failed',set()):continue
            if not self.store.one('SELECT 1 FROM r7_audio WHERE project_id=? AND shot_id=? AND media_hash=? AND prompt_hash=?',key):
                self.r7_run_audio(sh['project_id'],sh,automatic=True);break
    def r7_run_audio(self,pid,sh,automatic=False):
        if not dialogue_r7.strict(sh):raise ValueError('Shot legacy chưa có Dialogue Lock V7')
        if getattr(self,'audio_qc_busy',False):raise ValueError('Đang phân tích thoại; chỉ chạy một tác vụ CPU')
        model=self.r7_model.text().strip()
        self.audio_qc_busy=True
        def work(report):
            report('Nhận dạng thoại local bằng Faster Whisper + VAD')
            from .hf16_fix01j import settings,recognize
            cfg=settings(self.store.path.parent,pid)
            return recognize(sh,model,cfg,dialogue_r7.analyze_video) if cfg['enabled'] else dialogue_r7.analyze_video(sh,model)
        def done(r):
            self.audio_qc_busy=False
            try:dialogue_r7.record(self.store,pid,sh['id'],r)
            except Exception as ex:
                fail(ex);return
            self.refresh_all()
            if not automatic:self.info(json.dumps(r,ensure_ascii=False,indent=2)[:5000])
        def fail(ex):
            self.audio_qc_busy=False
            if automatic:
                if not hasattr(self,'r7_audio_failed'):self.r7_audio_failed=set()
                self.r7_audio_failed.add((pid,sh['id'],sh['media_hash'],dialogue_r7.sha256(sh['prompt'].encode())))
                self.statusBar().showMessage('QC thoại lỗi; chọn Shot để kiểm tra thủ công: '+str(ex)[:160],15000)
            else:self.error(ex)
        wid=self.store.start_progress(pid,'AUDIO_QC','Phân tích thoại '+sh['id'],sh['id'])
        self.tracked_worker('AUDIO_QC','Phân tích thoại '+sh['id'],sh['id'],work,done,fail,work_id=wid)
    def r7_audio_view(self):
        sh=self.qc_selected();r=dialogue_r7.report_for(self.store,self.require_pid(),sh)
        self.info(json.dumps(r,ensure_ascii=False,indent=2)[:5000] if r else 'Chưa có báo cáo thoại cho đúng phiên bản media/prompt.')
    def r7_repair_export(self):
        sh=self.qc_selected();pid=self.require_pid();path=self.choose_path(sh['id']+'_REPAIR_REQUEST.zip')
        if not path:return
        guide=(Path(__file__).resolve().parents[1]/'workflows'/'V7'/'REPAIR.md').read_text(encoding='utf-8')
        def work(report):
            local=Store(self.store.path,recover_progress=False)
            try:return dialogue_r7.export_repair(local,pid,sh['id'],path,guide)
            finally:local.close()
        self.tracked_worker('REPAIR_EXPORT','Xuất dữ liệu sửa Shot',sh['id'],work,lambda rid:self.info('Đã xuất '+path+' — upload ZIP vào Project V7, không thêm lời dẫn.'))
    def r7_repair_import(self):
        pid=self.require_pid();path=choose_file(self,'Chọn REPAIR_RESULT.zip','ZIP (*.zip)')
        if not path:return
        d,sh=dialogue_r7.inspect_repair(self.store,pid,path)
        if self.confirm('Sửa đúng Shot '+sh['id']+'; giữ nguyên thoại, video cũ, hủy Gate B/C của Scene.\nLý do: '+d['reason']+'\nPrompt mới: '+d['new_prompt']):
            dialogue_r7.apply_repair(self.store,pid,path);self.refresh_all();self.info('Đã sửa prompt. Duyệt lại Gate B rồi gửi Muse thủ công.')
    def refresh_qc(self):
        if not self.pid:return
        objs=self.store.shots(self.pid)
        fill_table(self.qc_table,[dict(x, status=x['status']) for x in objs],['id','scene_id','status','media_path','qc_note'])
    def qc_selected(self):
        id_=selected_id(self.qc_table)
        if not id_:raise ValueError('Chọn Shot')
        return self.store.shot(self.require_pid(),id_)
    def do_attach_video(self):
        sh=self.qc_selected();path=choose_file(self,'Chọn MP4 của Shot','Video (*.mp4)')
        if not path:return
        data=probe_media(path)
        if not self.confirm(f'Gắn file media thực vào Shot {sh["id"]}?\n{json.dumps(data,ensure_ascii=False,indent=2)}'):return
        self.store.set_shot_media(self.pid,sh['id'],path,file_sha256(path));self.refresh_all()
    def do_probe_shot(self):
        sh=self.qc_selected();self.info(json.dumps(probe_media(sh['media_path']),ensure_ascii=False,indent=2))
    def do_open_shot(self):
        sh=self.qc_selected()
        if not sh['media_path'] or not Path(sh['media_path']).is_file():raise ValueError('Chưa có video')
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(sh['media_path']).resolve())))
    def do_mark_qc(self,passed):
        sh=self.qc_selected()
        if passed and dialogue_r7.strict(sh):
            r=dialogue_r7.report_for(self.store,self.pid,sh)
            if not r or r['flags']:
                if not self.qc_note.text().strip() or not self.confirm('QC thoại chưa chạy hoặc có cảnh báo. Ghi rõ lý do và xác nhận đã nghe toàn bộ câu thoại nguyên văn. Duyệt thủ công?'):return
        if passed and not self.confirm('Bạn đã xem/nghe video thực và xác nhận nhân vật, bối cảnh, hành động, người nói, âm thanh của Shot?'):return
        self.store.mark_shot_qc(self.pid,sh['id'],passed,self.qc_note.text())
        self.refresh_all()
    def make_editor(self):
        w=QWidget();v=QVBoxLayout(w)
        v.addWidget(label('Render Scene từ các Shot đã QC PASS, theo thứ tự. FFmpeg chuẩn hóa từng Shot và ghép lại. Hệ thống không tạo thêm video AI.'))
        self.editor_scene=combo([]);v.addWidget(self.editor_scene)
        render=QPushButton('DỰNG MP4 SCENE (FFMPEG)');render.clicked.connect(lambda:self.safe(self.do_render_scene))
        view=QPushButton('MỞ SCENE MP4');view.clicked.connect(lambda:self.safe(self.open_scene))
        gate=QPushButton('DUYỆT GATE C — VIDEO SCENE');gate.clicked.connect(lambda:self.safe(self.do_gate_c))
        v.addLayout(row(render,view,gate))
        self.editor_output=QPlainTextEdit();self.editor_output.setReadOnly(True);v.addWidget(self.editor_output)
        timeline=QPushButton('TIMELINE NHÁP — CẮT / SẮP XẾP / TRỘN ÂM THANH');timeline.clicked.connect(lambda:self.safe(self.open_timeline));v.addWidget(timeline)
        self.tabs.addTab(w,'08. EDITOR')
    def open_timeline(self):
        from .timeline_ui import edit_dialog
        edit_dialog(self)
    def refresh_editor(self):
        if not self.pid:return
        old=self.editor_scene.currentData();self.editor_scene.blockSignals(True);self.editor_scene.clear()
        for s in self.store.scenes(self.pid):self.editor_scene.addItem(s['id']+' — '+s['title'],s['id'])
        idx=self.editor_scene.findData(old)
        if idx>=0:self.editor_scene.setCurrentIndex(idx)
        self.editor_scene.blockSignals(False)
    def editor_selected(self):
        sid=self.editor_scene.currentData()
        if not sid:raise ValueError('Chưa chọn Scene')
        return self.store.scene(self.require_pid(),sid)
    def do_render_scene(self):
        pid=self.require_pid();s=self.editor_selected();shots=self.store.shots(pid,s['id'])
        if not self.store.gates(s)['B']:raise ValueError('Chưa duyệt Gate B')
        if not shots or any(x['status']!='QC_PASS' or not Path(x['media_path']).is_file() for x in shots):
            raise ValueError('Mọi Shot phải có MP4 tồn tại và QC PASS trước khi dựng Scene')
        paths=[x['media_path'] for x in shots]
        dest=media_directory(APP_HOME,pid,'scenes')/(s['id']+'_'+uuid.uuid4().hex[:10]+'.mp4')
        if not self.confirm(f'Dựng {len(paths)} Shot thành Scene {s["id"]}?\nBản MP4 dựng mới được lưu riêng (không xóa Shot gốc).'):return
        aspect=self.store.project(pid)['aspect']
        self.tracked_worker('FFMPEG_SCENE','Dựng Scene '+s['id'],s['id'],
             lambda report:__import__('app.postproduction',fromlist=['standard_scene']).standard_scene(shots,dest,aspect,report),
             lambda metadata:self._render_scene_done(s['id'],dest,metadata,pid))
    def _render_scene_done(self,sid,path,metadata,pid=None):
        self.store.set_scene_video(pid or self.pid,sid,path)
        self.editor_output.setPlainText(json.dumps(metadata,ensure_ascii=False,indent=2))
        self.refresh_all();self.info('Đã dựng Scene. Bạn cần mở file xem/nghe trước khi duyệt Gate C.')
    def open_scene(self):
        s=self.editor_selected()
        if not s['scene_video'] or not Path(s['scene_video']).is_file():raise ValueError('Scene chưa có MP4')
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(s['scene_video']).resolve())))
    def do_gate_c(self):
        s=self.editor_selected()
        if not self.confirm('Tôi đã mở, XEM và NGHE hết Scene hoàn chỉnh; thoại, âm thanh, nhân vật, camera và timing đúng?'):return
        self.store.approve(self.pid,s['id'],'C','Người dùng xác nhận đã xem/nghe Scene MP4, kiểm tra continuity/voice/QC')
        self.refresh_all()
    def make_final(self):
        w=QWidget();v=QVBoxLayout(w)
        v.addWidget(label('Chỉ xuất Episode khi tất cả Scene trong tập đã duyệt Gate C. Bản master vẫn cần kiểm tra toàn tập sau khi render.'))
        self.final_episode=combo([]);v.addWidget(self.final_episode)
        render=QPushButton('DỰNG TẬP PHIM TỪ SCENE ĐÃ DUYỆT');render.clicked.connect(lambda:self.safe(self.do_render_episode))
        vi=QPushButton('XUẤT SRT VI (cần timecode thật)');vi.clicked.connect(lambda:self.safe(lambda:self.do_subtitles('vi')))
        en=QPushButton('XUẤT SRT EN (cần timecode thật)');en.clicked.connect(lambda:self.safe(lambda:self.do_subtitles('en')))
        v.addLayout(row(render,vi,en))
        self.final_output=QPlainTextEdit();self.final_output.setReadOnly(True);v.addWidget(self.final_output)
        self.tabs.addTab(w,'09. FINAL MOVIE')
    def refresh_final(self):
        if not self.pid:return
        old=self.final_episode.currentText();self.final_episode.clear()
        self.final_episode.addItems(sorted({s['episode_id'] for s in self.store.scenes(self.pid)}))
        if old:self.final_episode.setCurrentText(old)
    def do_render_episode(self):
        pid=self.require_pid();ep=self.final_episode.currentText()
        scenes=[x for x in self.store.scenes(pid) if x['episode_id']==ep]
        if not scenes:raise ValueError('Tập chưa có Scene')
        if any(not self.store.gates(s)['C'] for s in scenes):raise ValueError('Có Scene chưa được bạn duyệt Gate C')
        dest=episode_output_folder(APP_HOME,pid)/(ep+'_MASTER_'+uuid.uuid4().hex[:10]+'.mp4')
        if not self.confirm(f'Ghép {len(scenes)} Scene đã được duyệt C thành {ep} Master?'):return
        aspect=self.store.project(pid)['aspect']
        self.tracked_worker('FFMPEG_EPISODE','Dựng tập '+ep,ep,
             lambda report:render_clips([s['scene_video'] for s in scenes],dest,
                                        aspect,progress=report),
             lambda info:self._episode_rendered(info))
    def _episode_rendered(self,info):
        self.final_output.setPlainText('ĐÃ DỰNG TẬP — CẦN KIỂM TRA TOÀN TẬP TRƯỚC KHI PHÁT HÀNH\n'+json.dumps(info,ensure_ascii=False,indent=2))
        self.info('Đã dựng MP4 tập phim, chưa xem là đã duyệt phát hành.')
    def do_subtitles(self,lang):
        ep=self.final_episode.currentText()
        scenes=[s for s in self.store.scenes(self.require_pid()) if s['episode_id']==ep]
        if any(not self.store.gates(s)['C'] for s in scenes):raise ValueError('Cần duyệt mọi Scene Gate C trước khi xuất subtitle')
        if any(dialogue_r7.strict(sh) for sc in scenes for sh in self.store.shots(self.pid,sc['id'])):
            from .postproduction import episode_subtitles
            dest=episode_output_folder(APP_HOME,self.pid)/(ep+'_'+lang+'_'+uuid.uuid4().hex[:8]+'_DRAFT.srt')
            pid=self.pid
            if not self.confirm('Xuất phụ đề NHÁP dựa trên ASR và timing render chuẩn? Cần nghe/xem lại trước phát hành.'):return
            def work(report):
                local=Store(self.store.path,recover_progress=False)
                try:return episode_subtitles(local,pid,ep,dest,lang)
                finally:local.close()
            self.tracked_worker('SUBTITLE','Xuất phụ đề nháp',ep,work,lambda x:self.info('Đã xuất phụ đề NHÁP: '+str(x)));return
        all_dialogues=[];offset_ms=0
        for s in scenes:
            for d in json.loads(s['dialogues']):
                sub=dict(d)
                if isinstance(sub.get('start_ms'),int):sub['start_ms']+=offset_ms
                if isinstance(sub.get('end_ms'),int):sub['end_ms']+=offset_ms
                all_dialogues.append(sub)
            offset_ms+=round(probe_media(s['scene_video'])['duration_seconds']*1000)
        dest=episode_output_folder(APP_HOME,self.pid)/(ep+'_'+lang+'.srt')
        export_subtitles(all_dialogues,dest,lang)
        self.info('Đã xuất sub '+str(dest)+'; phải kiểm tra đồng bộ với final audio.')
    def make_settings(self):
        w=QWidget();v=QVBoxLayout(w)
        # Create the toggle inside the content widget, before wrapping it in QScrollArea.
        from .studio_theme import apply_theme
        self.theme_button=QPushButton('Đổi giao diện sáng / tối',w)
        self.theme_button.setObjectName('studioThemeToggle')
        self.theme_button.clicked.connect(lambda _=False:self.safe(lambda:apply_theme(self,'light' if self.property('studioTheme')=='dark' else 'dark')))
        v.addWidget(self.theme_button)
        v.addWidget(label('Workspace D-first: SQLite, media, output, temp và log của Studio theo kho đang hoạt động. '
                          'Muse2API lưu cookie/proxy password trong data riêng trên máy; không đưa vào ZIP hoặc log.'))
        self.setting_home=label('DATA: '+str(APP_HOME));v.addWidget(self.setting_home)
        backup=QPushButton('SAO LƯU SQLITE AN TOÀN');backup.clicked.connect(lambda:self.safe(self.do_backup))
        logs=QPushButton('XUẤT LOG CHẨN ĐOÁN .TXT');logs.clicked.connect(lambda:self.safe(self.do_export_log))
        folder=QPushButton('MỞ THƯ MỤC LƯU DỮ LIỆU');folder.clicked.connect(lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(APP_HOME))))
        v.addLayout(row(backup,logs,folder))
        from . import ai_review_sync as review
        if review._current is not None:
            sync=QPushButton('AI REVIEW · MỞ THƯ MỤC CHIA SẺ')
            sync.clicked.connect(lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(review._current.root))))
            refresh_review=QPushButton('AI REVIEW · CẬP NHẬT BÁO CÁO')
            refresh_review.clicked.connect(self.review_tick)
            v.addLayout(row(sync,refresh_review))
        diag=QPushButton('XUẤT ZIP CHẨN ĐOÁN AN TOÀN THEO NGÀY');diag.clicked.connect(lambda:self.safe(self.canvas_diagnostics));v.addWidget(diag)
        detailed=QPushButton('XUẤT ZIP HF16 CHI TIẾT (DỰ ÁN HIỆN TẠI)');detailed.clicked.connect(lambda:self.safe(lambda:self.r8.export_direction() if self.r8 else self.canvas_diagnostics()));v.addWidget(detailed)
        probe=QPushButton('TEST MUSE THAM VẤN (POOL · TEXT/JSON)');probe.clicked.connect(lambda:self.safe(self.fix01_muse_probe));v.addWidget(probe)
        sessions=QPushButton('TEST PHIÊN MUSE ĐÃ GÁN ACCOUNT (không render)');sessions.clicked.connect(lambda:self.safe(self.fix01_muse_sessions));v.addWidget(sessions)
        jcfg=QPushButton('FIX01J · MODEL / SAI LỆCH THOẠI / NHỊP PHIM');jcfg.clicked.connect(lambda:self.safe(lambda:__import__('app.hf16_fix01j_ui',fromlist=['dialog']).dialog(self)));v.addWidget(jcfg)
        from .cp07_system_preflight import default_model
        self.r7_model=QLineEdit(default_model(Path(__file__).resolve().parents[1]))
        v.addWidget(label('Model nhận dạng thoại local (chạy INSTALL_AUDIO_QC_WINDOWS.bat lần đầu, không gửi video ra ngoài)'));v.addWidget(self.r7_model)
        self.r7_auto_audio=QCheckBox('Tự phân tích thoại sau khi tải video (1 worker CPU, cần model local)');self.r7_auto_audio.setChecked(False);v.addWidget(self.r7_auto_audio)
        model_btn=QPushButton('CHỌN THƯ MỤC MODEL');model_btn.clicked.connect(lambda:self.safe(self.r7_choose_model));v.addWidget(model_btn)
        sync_btn=QPushButton('SKILL LIBRARY PRO · TẢI / NHẬP ZIP / QUẢN LÝ');sync_btn.clicked.connect(lambda:self.safe(self.r7_sync_docs));v.addWidget(sync_btn)
        self.logs=QPlainTextEdit();self.logs.setReadOnly(True);v.addWidget(self.logs)
        for group in (self.muse_setup,self.muse_login_box,self.muse_proxy_group,self.muse_connection_box):v.addWidget(group)
        viewport=QScrollArea();viewport.setWidgetResizable(True);viewport.setWidget(w)
        self.tabs.addTab(viewport,'10. CÀI ĐẶT')
    def fix01_muse_sessions(self):
        if self.workers or self.r8_busy():raise ValueError('Studio đang bận')
        pid=self.require_pid();client=self.muse_client();profiles=self.store.login_profiles()
        if not profiles:raise ValueError('Chưa có profile Muse')
        if not self.confirm('Kiểm tra tuần tự phiên tài khoản đã gán? Không kiểm chứng chat hoặc render; có thể mất thời gian.'):return
        def work(report):
            from .hf16_fix01 import muse_session_probes
            return muse_session_probes(client,profiles,APP_HOME/'hf16'/pid/'capability_probes',report)
        self.tracked_worker('MUSE_SESSION_TEST','Test phiên Muse',pid,work,lambda r:self.info(json.dumps(r,ensure_ascii=False,indent=2)[:6000]))
    def fix01_muse_probe(self):
        if self.workers or self.r8_busy():raise ValueError('Studio đang bận; không test Muse cùng sản xuất')
        pid=self.require_pid();client=self.muse_client()
        if not self.confirm('Kiểm tra Muse2API pool bằng 2 yêu cầu văn bản nhỏ? Không render. Gateway hiện không xác định tài khoản chat nên kết quả chỉ thuộc pool.'):return
        def work(report):
            from .hf16_fix01 import muse_pool_probe
            return muse_pool_probe(client,APP_HOME/'hf16'/pid/'capability_probes',report)
        self.tracked_worker('MUSE_TEST','Test Muse pool',pid,work,lambda r:self.info(json.dumps(r,ensure_ascii=False,indent=2)[:6000]))
    def canvas_diagnostics(self):
        from .diagnostics import export
        pid=self.require_pid()
        start,ok=QInputDialog.getText(self,'Chẩn đoán','Ngày bắt đầu YYYY-MM-DD (trống = tất cả, giờ VN)')
        if not ok:return
        end,ok=QInputDialog.getText(self,'Chẩn đoán','Ngày kết thúc YYYY-MM-DD (trống = không giới hạn)')
        if not ok:return
        profiles=self.store.login_profiles();labels=['Tất cả Muse']+[p['label']+' ['+p['id']+']' for p in profiles]
        selected,ok=QInputDialog.getItem(self,'Chẩn đoán','Lọc theo tên Muse Profile',labels,0,False)
        if not ok:return
        profile_id=profiles[labels.index(selected)-1]['id'] if selected!=labels[0] else ''
        path=self.choose_path('HungPV_CANVAS_DIAGNOSTIC.zip')
        if not path:return
        port=self.gateway_manager.port_busy()
        def work(report):
            local=Store(self.store.path,recover_progress=False)
            try:return export(local,pid,path,start.strip(),end.strip(),port,profile_id)
            finally:local.close()
        self.tracked_worker('DIAGNOSTIC','Xuất ZIP chẩn đoán',pid,work,lambda p:self.info('Đã xuất '+str(p)+'; không kèm cookie/key/log thô.'))
    def r7_choose_model(self):
        p=QFileDialog.getExistingDirectory(self,'Model faster-whisper local')
        if p:self.r7_model.setText(p)
    def r7_sync_docs(self):
        from .skill_library_ui import SkillLibrary
        if not getattr(self,'skill_library',None):self.skill_library=SkillLibrary(self,APP_HOME/'github_skills')
        self.skill_library.refresh();self.skill_library.show();self.skill_library.raise_();self.skill_library.activateWindow()
    def skill_resume_tick(self):
        import threading
        from . import skill_downloader as lib
        cache=APP_HOME/'github_skills'
        if getattr(self,'github_sync_busy',False) or self.workers or self.r8_busy() or not lib.due(cache):return
        self.github_sync_busy=True;self.skill_stop=threading.Event()
        def done(result):
            self.github_sync_busy=False
            if getattr(self,'skill_library',None):self.skill_library.refresh()
            self.statusBar().showMessage('Skill Library: '+('còn '+str(len(result.get('pending',[])))+' repo trong hàng đợi' if result.get('pending') else 'đã xử lý hàng đợi; xem kết quả trong thư viện'),10000)
        def fail(ex):
            self.github_sync_busy=False;lib.pause(cache)
            if getattr(self,'skill_library',None):self.skill_library.refresh()
            self.error(ex)
        try:self.tracked_worker('GITHUB_DOCS','Tải Skill archive','github',lambda report:lib.run(cache,report,self.skill_stop.is_set,token=getattr(self,'skill_token',None)),done,fail)
        except BaseException:self.github_sync_busy=False;lib.pause(cache);raise
    def refresh_settings(self):
        if not self.pid:return
        self.logs.setPlainText('\n'.join(f'{x["time"]}  {x["kind"]}  {x["detail"]}' for x in self.store.events(self.pid,100)))
    def do_backup(self):
        if not self.pid:raise ValueError('Chưa có dự án')
        out=self.choose_path('HungPV_Studio_Backup.sqlite','SQLite (*.sqlite)')
        if not out:return
        dest=sqlite3.connect(out)
        try:self.store.db.backup(dest)
        finally:dest.close()
        self.info('Đã sao lưu database SQLite: '+out)
    def do_export_log(self):
        if not self.pid:raise ValueError('Chưa có dự án')
        path=self.choose_path('HungPV_Movie_Diagnostic.txt','Text (*.txt)')
        if not path:return
        lines=[f'{x["time"]}  {x["kind"]}  {x["detail"]}' for x in self.store.events(self.pid,5000)]
        Path(path).write_text('\n'.join(lines),encoding='utf-8')
        self.info('Đã xuất log: '+path)
    def closeEvent(self,event):
        if self.monitor_workers:
            for _,stop in self.monitor_workers.values():stop.set()
            self.statusBar().showMessage('Đang đóng Chrome theo dõi an toàn; đóng Studio lại sau khi hoàn tất.',10000);event.ignore();return
        if self.r8_busy():
            self.r8.pause();self.statusBar().showMessage('Đang tạm dừng an toàn. Đóng lại sau khi tác vụ hiện tại hoàn tất.',15000);event.ignore();return
        if any(w.isRunning() for w in self.workers) or any(w.isRunning() for w in self.login_workers):
            self.error('Đang có tác vụ chạy; không nên đóng ứng dụng cho tới khi hoàn tất hoặc xác định job ID')
            event.ignore();return
        if hasattr(self,'canvas'):self.canvas.save_timer.stop();self.canvas.save_positions()
        if hasattr(self,'canvas_timer'):self.canvas_timer.stop()
        if hasattr(self,'canvas'):self.canvas.direct_timer.stop();self.canvas.stop_auto();self.canvas.shutdown()
        self.auto_timer.stop();self.progress_timer.stop()
        if hasattr(self,'review_timer'):self.review_timer.stop()
        if self.r8:self.r8.timer.stop()
        if hasattr(self,'hf12_shell'):
            self.hf12_shell.timer.stop();self.hf12_shell.editor.preview.load('');self.hf12_shell.review.load('')
        if hasattr(self,'gpt_panel'):self.gpt_panel.timer.stop()
        if hasattr(self,'gateway_control'):self.gateway_control.timer.stop()
        try:
            from . import hf14_policy as _hp
            _hp.write(APP_HOME/'hf16_ui_session.json',{'project_id':self.pid})
        except OSError:pass
        self.store.close();event.accept()

def main():
    from . import ai_review_sync
    ai_review_sync.start(Path(__file__).resolve().parents[1])
    from . import crash_trace
    try:crash_trace.start(APP_HOME)
    except OSError:pass
    crash_trace.heartbeat()
    app=QApplication(sys.argv)
    app.setStyle('Fusion')
    from filelock import FileLock,Timeout
    APP_HOME.mkdir(parents=True,exist_ok=True)
    lock=FileLock(str(APP_HOME/'studio_instance.lock'),timeout=0)
    try:lock.acquire()
    except Timeout:
        QMessageBox.warning(None,'HungPV Studio','Đã có Studio mở cùng kho dữ liệu. Hãy đóng phiên cũ.');return
    window=Studio();window.show()
    watchdog=QTimer(window);watchdog.timeout.connect(crash_trace.heartbeat);watchdog.start(5000);crash_trace.heartbeat()
    result=app.exec()
    lock.release()
    crash_trace.stop()
    crash_trace.record('normal_exit',code=result)
    sys.exit(result)

if __name__=='__main__':main()
