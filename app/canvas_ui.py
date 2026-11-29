"""Visual workspace; the original production engine and approval gates are authoritative."""
import json, math, time, os
from collections import OrderedDict
from pathlib import Path
from PySide6.QtCore import Qt,QPointF,QRectF,QSize,QTimer,QUrl,Signal
from PySide6.QtGui import QColor,QPen,QPainter,QPainterPath,QImageReader,QPixmap,QDesktopServices,QFont,QIcon
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QGraphicsView,QGraphicsScene,QGraphicsPathItem,QGraphicsItem,QGraphicsPixmapItem,QScrollArea,QPushButton,QComboBox,QLabel,QLineEdit,QPlainTextEdit,QSplitter,QListWidget,QListWidgetItem,QListView,QStackedWidget,QFrame,QDialog,QSlider,QMenu,QCheckBox,QSpinBox,QInputDialog,QApplication)
from .canvas_model import graph,layout,ready_images
from .canvas_actions import zoom_target,approve_master_image,MIN_ZOOM,MAX_ZOOM
from . import native, dialogue_r7, asset_reuse, crash_trace
from .canvas_runtime import CanvasRuntime,image_key
from .canvas_direct import Plan,navigation,episode_label,role_label,ACTIVE

W,H=384,320
KINDS={'movie':'DỰ ÁN','episode':'TẬP PHIM','scene':'PHÂN CẢNH','character':'NHÂN VẬT','environment':'BỐI CẢNH','shot':'CẢNH QUAY','slot':'TÀI NGUYÊN'}
STATUS={'DRAFT':'Chờ duyệt','APPROVED':'Đã duyệt','QC_PASS':'Video đạt','QC_FAIL':'Cần kiểm tra lại','DOWNLOADED':'Đã tải','PLANNED':'Chờ sản xuất','PENDING':'Chờ sản xuất','QUEUED':'Đang chờ','RUNNING':'Đang tạo','READY':'Sẵn sàng','QC_PENDING':'Chờ kiểm tra video','UNKNOWN':'Chưa rõ job','COMPLETED':'Chờ tải','SUBMITTING':'Đang gửi','PROCESSING':'Muse đang tạo','STARTED':'Muse đang tạo','IN_PROGRESS':'Muse đang tạo'}

def status_text(v):return STATUS.get(str(v).upper(),v or 'Chưa có dữ liệu')
def status_color(v):
    t=status_text(v).casefold()
    return QColor('#65d6a6' if any(x in t for x in ('đã duyệt','đã khóa','video đạt')) else '#f5bc6e' if any(x in t for x in ('chờ','đang','cần','lỗi')) else '#9caec5')

class View(QGraphicsView):
    zoomChanged=Signal(float)
    gestureFinished=Signal()
    def __init__(self,scene):
        super().__init__(scene);self.setRenderHints(QPainter.Antialiasing|QPainter.SmoothPixmapTransform);self.setDragMode(QGraphicsView.ScrollHandDrag);self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse);self.setBackgroundBrush(QColor('#111722'));self._pan=None;self._space=False
        self.setFocusPolicy(Qt.StrongFocus)
    def set_zoom(self,value):
        target=zoom_target(value);cur=self.transform().m11()
        if not math.isfinite(cur) or cur<=0:self.resetTransform();cur=1
        self.scale(target/cur,target/cur);self.zoomChanged.emit(target)
    def zoom_by(self,factor):self.set_zoom(self.transform().m11()*factor)
    def wheelEvent(self,e):
        delta=e.angleDelta().y() or e.pixelDelta().y()
        if delta:self.zoom_by(1.15 if delta>0 else 1/1.15)
        e.accept()
    def mousePressEvent(self,e):
        if e.button()==Qt.MiddleButton or (self._space and e.button()==Qt.LeftButton):
            self._pan=e.position();self.setCursor(Qt.ClosedHandCursor);e.accept();return
        super().mousePressEvent(e)
    def mouseMoveEvent(self,e):
        if self._pan is not None:
            delta=e.position()-self._pan;self._pan=e.position();self.horizontalScrollBar().setValue(self.horizontalScrollBar().value()-int(delta.x()));self.verticalScrollBar().setValue(self.verticalScrollBar().value()-int(delta.y()));e.accept();return
        super().mouseMoveEvent(e)
    def mouseReleaseEvent(self,e):
        if self._pan is not None:self._pan=None;self.unsetCursor();e.accept();return
        super().mouseReleaseEvent(e);self.gestureFinished.emit()
    def keyPressEvent(self,e):
        if e.key()==Qt.Key_Space:self._space=True;e.accept();return
        if e.key() in (Qt.Key_Plus,Qt.Key_Equal,Qt.Key_Minus):self.zoom_by(1/1.15 if e.key()==Qt.Key_Minus else 1.15);e.accept();return
        super().keyPressEvent(e)
    def keyReleaseEvent(self,e):
        if e.key()==Qt.Key_Space:self._space=False;e.accept();return
        super().keyReleaseEvent(e)
    def focusOutEvent(self,e):self._space=False;self._pan=None;self.unsetCursor();super().focusOutEvent(e)
    def drawBackground(self,p,r):
        super().drawBackground(p,r);p.setPen(QPen(QColor('#293344'),0));step=32 if self.transform().m11()>=.35 else 128
        step=max(step,math.ceil(max(r.width(),r.height())/600))
        for x in range(math.floor(r.left()/step)*step,math.ceil(r.right()),step):p.drawLine(QPointF(x,r.top()),QPointF(x,r.bottom()))
        for y in range(math.floor(r.top()/step)*step,math.ceil(r.bottom()),step):p.drawLine(QPointF(r.left(),y),QPointF(r.right(),y))

class Node(QGraphicsPixmapItem):
    """Native Qt selection/drag; no Python event virtuals on a scene item."""
    def __init__(self,owner,data):
        super().__init__();self.simple=getattr(owner,'simple_mode',False);self.data=data;self.pix=owner.thumbnail(data.get('preview_path') or data['path'])
        self.setShapeMode(QGraphicsPixmapItem.BoundingRectShape)
        self.setFlags(QGraphicsItem.ItemIsMovable|QGraphicsItem.ItemIsSelectable)
        self.redraw()
    def redraw(self):
        d=self.data;act=d.get('action',{});card=QPixmap(W,H);card.fill(QColor('#212b3b'));p=QPainter(card)
        try:
            p.setRenderHint(QPainter.Antialiasing);p.setPen(QPen(QColor('#43516a'),1));p.setBrush(QColor('#212b3b'));p.drawRoundedRect(QRectF(1,1,W-2,H-2),10,10)
            p.setFont(QFont('Segoe UI',9,QFont.DemiBold));p.setPen(QColor('#a6b8d3'));p.drawText(QRectF(14,8,W-28,18),Qt.AlignLeft|Qt.AlignVCenter,KINDS.get(d['kind'],d['kind'].upper()))
            p.setFont(QFont('Segoe UI',12,QFont.DemiBold));p.setPen(QColor('#f6f8fc'));p.drawText(QRectF(14,27,W-28,24),Qt.AlignLeft|Qt.AlignVCenter,p.fontMetrics().elidedText(d['title'],Qt.ElideRight,W-28))
            r=QRectF(12,58,W-24,210);p.setPen(Qt.NoPen);p.setBrush(QColor('#111925'));p.drawRoundedRect(r,7,7)
            if self.pix is not None and not self.pix.isNull():
                dest=self.pix.size();dest.scale(QSize(int(r.width()),int(r.height())),Qt.KeepAspectRatio);target=QRectF(r.center().x()-dest.width()/2,r.center().y()-dest.height()/2,dest.width(),dest.height());p.drawPixmap(target,self.pix,QRectF(self.pix.rect()))
            else:
                p.setFont(QFont('Segoe UI',11));p.setPen(QColor('#8fa1bd'));p.drawText(r,Qt.AlignCenter,'Chưa có ảnh xem trước' if d['kind'] not in ('movie','episode') else 'Chọn thẻ để xem chi tiết')
            p.setPen(Qt.NoPen);p.setBrush(status_color(d['status']));p.drawEllipse(QPointF(17,281),4,4);p.setPen(status_color(d['status']));p.setFont(QFont('Segoe UI',11));status=status_text(d['status'])+(f" · {act['percent']}%" if act.get('percent') is not None else '')+(f" · {d['duration']}s" if d.get('duration') else '');p.drawText(QRectF(29,269,W-42,25),Qt.AlignVCenter|Qt.AlignLeft,p.fontMetrics().elidedText(status,Qt.ElideRight,W-42))
            p.setPen(QColor('#a6b8d3'));p.setFont(QFont('Segoe UI',10));line=d.get('dialogue','').replace('\n',' ') if self.simple else act.get('reason') or d.get('dialogue','').replace('\n',' ');p.drawText(QRectF(14,296,W-28,20),Qt.AlignVCenter,p.fontMetrics().elidedText(line,Qt.ElideRight,W-28))
        finally:p.end()
        self.setPixmap(card);self.setToolTip(d['title']+'\n'+status_text(d['status'])+('' if self.simple else '\n'+act.get('reason','')))


class MiniMap(QWidget):
    def __init__(self,canvas):super().__init__();self.canvas=canvas;self.setMinimumHeight(100);self.setMaximumHeight(112)
    def mapping(self):
        r=self.canvas.scene.itemsBoundingRect();s=min((self.width()-16)/max(1,r.width()),(self.height()-16)/max(1,r.height()));return r,max(s,.00001)
    def paintEvent(self,e):
        p=QPainter(self);p.fillRect(self.rect(),QColor('#141c29'));r,s=self.mapping();p.translate(8,8);p.scale(s,s);p.translate(-r.left(),-r.top());p.setPen(Qt.NoPen);p.setBrush(QColor('#536988'))
        for n in self.canvas.items.values():p.drawRect(n.sceneBoundingRect())
        p.setBrush(Qt.NoBrush);p.setPen(QPen(QColor('#c4b5fd'),0));p.drawRect(self.canvas.view.mapToScene(self.canvas.view.viewport().rect()).boundingRect());p.end()
    def mousePressEvent(self,e):
        r,s=self.mapping();self.canvas.view.centerOn(r.left()+(e.position().x()-8)/s,r.top()+(e.position().y()-8)/s);self.update()

class Canvas(QWidget):
    def __init__(self,studio):
        super().__init__();self.studio=studio;self.pid='';self.ep='';self.sc='';self.sh='';self.built=False;self.items={};self.lines=[];self.cache=OrderedDict();self.selected=None;self.positions={};self.fingerprint=None;self._updating=False;self._had_scenes=False;self._fit_pending=False;self.auto_scope=None;self.auto_left=0;self.auto_busy=False;self._view_states={};self.action_busy=False;self._refreshing=False;self._refresh_pending=False;self._menu_open=False;self._last_render=None;self._last_render_time=0;self._closing=False;self._safe_mode=os.environ.get('HUNGPV_CANVAS_SAFE_MODE')=='1';self._last_thumb_poll=0;self._topology=None;self.runtime=CanvasRuntime(studio.store.path)
        v=QVBoxLayout(self);v.setContentsMargins(12,12,12,12);v.setSpacing(9)
        header=QHBoxLayout();v.addLayout(header);heading=QLabel('Không gian sản xuất');heading.setObjectName('workspaceTitle');header.addWidget(heading,1)
        self.mode=QComboBox();self.mode.addItems(['Canvas','Storyboard','Thư viện']);header.addWidget(self.mode)
        bar=QHBoxLayout();v.addLayout(bar);self.btn(bar,'←',self.back);self.crumb=QLabel('Phim');bar.addWidget(self.crumb,1)
        self.scene_pick=QComboBox();self.scene_pick.setMinimumWidth(260);bar.addWidget(self.scene_pick);self.scene_pick.currentIndexChanged.connect(self.pick_scene)
        self.search=QLineEdit();self.search.setPlaceholderText('Tìm tên / trạng thái');self.search.setMaximumWidth(180);self.search.textChanged.connect(lambda _:self.refresh(True));bar.addWidget(self.search)
        split=QSplitter();self.split=split;v.addWidget(split,1);self.stack=QStackedWidget();split.addWidget(self.stack)
        viewwrap=QWidget();vl=QVBoxLayout(viewwrap);vl.setContentsMargins(0,0,0,0);self.scene=QGraphicsScene(self);self.view=View(self.scene);vl.addWidget(self.view,1);self.stack.addWidget(viewwrap)
        tools=QHBoxLayout();vl.addLayout(tools);self.btn(tools,'−',lambda:self.view.zoom_by(1/1.15));self.zoom_label=QLabel('100%');tools.addWidget(self.zoom_label);self.btn(tools,'+',lambda:self.view.zoom_by(1.15));self.btn(tools,'100%',lambda:self.view.set_zoom(1));self.btn(tools,'Vừa màn hình',self.fit);self.btn(tools,'Tự sắp xếp',self.reset);tools.addStretch();self.btn(tools,'Làm mới',self.manual_refresh);self.btn(tools,'Ẩn / hiện chi tiết',self.toggle_details);self.btn(tools,'Toàn màn hình',self.fullscreen)
        self.list=QListWidget();self.list.setViewMode(QListView.IconMode);self.list.setResizeMode(QListView.Adjust);self.list.setMovement(QListView.Static);self.list.setWordWrap(True);self.list.setSpacing(10);self.list.setIconSize(QSize(260,168));self.list.setGridSize(QSize(290,245));self.stack.addWidget(self.list);self.list.itemSelectionChanged.connect(self.list_select);
        detail=QWidget();scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(detail);scroll.setMinimumWidth(320);self.detail_panel=scroll;dv=QVBoxLayout(detail);dv.setContentsMargins(8,0,0,0);self.title=QLabel('Chọn một thẻ');self.title.setWordWrap(True);self.title.setObjectName('workspaceTitle');dv.addWidget(self.title)
        self.preview=QLabel('Chọn ảnh hoặc video để xem');self.preview.setAlignment(Qt.AlignCenter);self.preview.setMinimumHeight(160);self.preview.setMaximumHeight(235);self.preview.setObjectName('mediaPreview');dv.addWidget(self.preview)
        self.assets=QComboBox();dv.addWidget(self.assets);self.assets.currentIndexChanged.connect(self.preview_asset)
        self.text=QPlainTextEdit();self.text.setReadOnly(True);self.text.setMaximumHeight(145);dv.addWidget(self.text,1)
        self.primary_btn=self.btn(dv,'Thao tác tiếp theo',self.selected_action,True);self.btn(dv,'Mở nội dung / phạm vi đã chọn',self.open_selected_scope);self.open_btn=self.btn(dv,'Xem ảnh / phát video',self.open_media);self.approve_btn=self.btn(dv,'Duyệt ảnh đã chọn',self.approve_image,True);self.generate_btn=self.btn(dv,'Thực hiện thao tác được đề xuất',self.generate_selected);self.generate_btn.hide();self.btn(dv,'Chi tiết kỹ thuật',self.details);self.btn(dv,'Phân tích thoại',self.audio_selected);self.btn(dv,'QC không đạt / sửa Shot',self.reject_selected);self.btn(dv,'Nhập ZIP sửa Shot',studio.r7_repair_import)
        approvals=QHBoxLayout();dv.addLayout(approvals);self.btn(approvals,'Duyệt kịch bản',lambda:self.approve('A'));self.btn(approvals,'Duyệt hình ảnh',lambda:self.approve('B'))
        dv.addWidget(QLabel('SẢN XUẤT THEO PHẠM VI'));self.btn(dv,'Tạo ảnh còn thiếu',self.batch_images);self.btn(dv,'Tạo các Node đã chọn',self.batch_selected);self.btn(dv,'Tạo video còn thiếu',lambda:self.batch_direct('video'));self.auto_button=self.btn(dv,'Tiếp tục sản xuất',self.next_step,True);self.btn(dv,'Dừng gửi mới',self.stop_auto);self.auto_label=QLabel('');self.auto_label.setWordWrap(True);dv.addWidget(self.auto_label);self.btn(dv,'Kết nối Muse / tùy chọn',self.muse_options);dv.addStretch();self.minimap=MiniMap(self);dv.addWidget(self.minimap);split.addWidget(scroll);split.setStretchFactor(0,1);split.setStretchFactor(1,0);split.setSizes([1000,340]);split.setChildrenCollapsible(False)
        footer=QHBoxLayout();v.addLayout(footer);self.summary=QLabel('Chưa có dự án');footer.addWidget(self.summary,1)
        self.selection_timer=QTimer(self);self.selection_timer.setSingleShot(True);self.selection_timer.timeout.connect(self.flush_selection);self.scene.selectionChanged.connect(self.selection);self.view.gestureFinished.connect(self.finish_gesture,Qt.QueuedConnection);self.mode.currentIndexChanged.connect(self.switch_mode);self.view.zoomChanged.connect(self.zoom_changed);self.view.horizontalScrollBar().valueChanged.connect(lambda _:self.minimap.update());self.view.verticalScrollBar().valueChanged.connect(lambda _:self.minimap.update())
        self.save_timer=QTimer(self);self.save_timer.setSingleShot(True);self.save_timer.timeout.connect(lambda:self.studio.safe(self.save_positions));self.show_data(None);self.direct_timer=QTimer(self);self.direct_timer.timeout.connect(self.auto_tick);self.direct_timer.start(4500);self.background_timer=QTimer(self);self.background_timer.timeout.connect(self.background_tick);self.background_timer.start(250)
    def set_simple(self,enabled=True):
        self.simple_mode=enabled
        # Canvas is passive. All actual production goes through the R8 workspace.
        keep={'Mở nội dung / phạm vi đã chọn','Xem ảnh / phát video'}
        for b in self.detail_panel.findChildren(QPushButton):b.setVisible(not enabled or b.text() in keep)
        self.text.setVisible(not enabled);self.assets.setVisible(not enabled)
        if enabled:self.direct_timer.stop()
    def btn(self,box,text,fn,primary=False):
        b=QPushButton(text);b.setProperty('primary',primary);b.clicked.connect(lambda _=False:self.invoke_button(fn));box.addWidget(b);return b
    def invoke_button(self,fn):
        if self._closing:return
        if hasattr(self,'selection_timer') and self.selection_timer.isActive():
            self.selection_timer.stop();self.flush_selection()
            if self.selection_timer.isActive():return
        self.studio.safe(fn)
    def zoom_changed(self,value):
        self.zoom_label.setText(f'{value*100:.0f}%');self.minimap.update()
        if hasattr(self,'save_timer') and self.pid and self.built and not self._updating:self.save_timer.start(500)
    def switch_mode(self,i):self.stack.setCurrentIndex(0 if i==0 else 1);self.refresh(True)
    def posfile(self):return self.studio.store.path.parent/'canvas_layout_v2'/f'{self.pid}.json'
    def scope(self):return '|'.join((self.ep,self.sc,self.sh))
    def save_positions(self):
        if not self.pid:return
        # Only store UI preferences, never touch production database.
        if self.built and self._topology and self._topology[:2]==(self.pid,self.scope()):self.positions.setdefault('v3|'+self.scope(),{}).update({k:[n.x(),n.y()] for k,n in self.items.items()})
        center=self.view.mapToScene(self.view.viewport().rect().center());self.positions['__v3_view__']={'scope':[self.ep,self.sc,self.sh],'zoom':self.view.transform().m11(),'center':[center.x(),center.y()]}
        p=self.posfile();p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(self.positions),encoding='utf-8');tmp.replace(p)
    def moved(self):
        if self._updating or not self.built:return
        self.positions.setdefault('v3|'+self.scope(),{}).update({k:[n.x(),n.y()] for k,n in self.items.items()});self.update_lines();self.scene.setSceneRect(self.scene.itemsBoundingRect().adjusted(-100,-100,100,100));self.save_timer.start(400)
    def update_lines(self):
        for a,b,line in self.lines:
            if a not in self.items or b not in self.items:continue
            p=self.items[a].pos()+QPointF(W,H/2);q=self.items[b].pos()+QPointF(0,H/2);path=QPainterPath(p);d=max(45,abs(q.x()-p.x())*.45);path.cubicTo(p+QPointF(d,0),q-QPointF(d,0),q);line.setPath(path)
        self.minimap.update()
    def thumbnail(self,p):
        if self._safe_mode:return None
        key=image_key(p)
        if not key:return None
        if key in self.cache:
            self.cache.move_to_end(key);return self.cache[key]
        self.runtime.request_image(key);return None
    def safe_to_update(self):
        return not (self._closing or self._updating or self._refreshing or self.action_busy or self.auto_busy or self._menu_open or QApplication.activeModalWidget() is not None or QApplication.activePopupWidget() is not None or QApplication.mouseButtons()!=Qt.NoButton)
    def db_token(self):
        db=self.studio.store.db
        return (self.studio.pid,db.total_changes,db.execute('PRAGMA data_version').fetchone()[0])
    def manual_refresh(self):
        if self.pid:self.runtime.failed.pop(self.pid,None);self.runtime.last.pop(self.pid,None)
        self.refresh(True)
    def background_tick(self):
        if not self.isVisible() or not self.safe_to_update():return
        try:
            # Flush pending state before optional thumbnails/reuse work. Do not
            # render while a selection callback is queued or a gesture is active.
            if self._refresh_pending and not self.selection_timer.isActive():self.refresh(True)
            if self._safe_mode:return
            busy=getattr(self.studio,'r8_busy',lambda:False)() or getattr(self,'simple_mode',False)
            ready=self.runtime.take_reuse()
            if ready:
                pid,prepared=ready
                if pid==self.studio.pid and not busy:
                    linked=asset_reuse.commit_links(self.studio.store,pid,prepared)
                    crash_trace.record('reuse_commit',count=len(linked))
                    if linked:self.studio.statusBar().showMessage(f'Đã dùng lại {len(linked)} ảnh Master; không gọi Muse',5000);self.refresh(True)
                else:self.runtime.last.pop(pid,None)
            if self.studio.pid and self.pid==self.studio.pid and not busy:
                self.runtime.request_reuse(self.pid,self.db_token())
            images=self.runtime.take_images()
            if images:
                for key,blob in images:
                    pix=QPixmap()
                    self.cache[key]=pix if blob and pix.loadFromData(blob) else None
                    self.cache.move_to_end(key)
                    while len(self.cache)>160:self.cache.popitem(last=False)
            now=time.monotonic()
            if not images and now-self._last_thumb_poll<1:return
            self._last_thumb_poll=now
            # Apply only to existing live items; never hold Qt wrappers in a worker.
            if self.mode.currentIndex()==0:
                visible=self.view.mapToScene(self.view.viewport().rect()).boundingRect()
                for n in self.items.values():
                    if not n.sceneBoundingRect().intersects(visible):continue
                    path=n.data.get('preview_path') or n.data['path'];pix=self.thumbnail(path)
                    if pix is not n.pix:n.pix=pix;n.redraw()
            else:
                for i in range(self.list.count()):
                    li=self.list.item(i)
                    if not self.list.visualItemRect(li).intersects(self.list.viewport().rect()):continue
                    d=li.data(Qt.UserRole);path=d.get('preview_path') or d['path'];key=image_key(path)
                    stored=li.data(int(Qt.UserRole)+1)
                    ident=repr(key) if key else ''
                    if ident==stored:continue
                    pix=self.thumbnail(path)
                    if pix is not None:li.setIcon(QIcon(pix));li.setData(int(Qt.UserRole)+1,ident)
                    elif not key:li.setIcon(QIcon());li.setData(int(Qt.UserRole)+1,'')
            if images and self.selected:self.preview_asset()
        except Exception as ex:
            crash_trace.record('background_error',error_type=type(ex).__name__)
            self.studio.statusBar().showMessage('Canvas: đồng bộ nền chưa hoàn tất; xem ZIP chẩn đoán',10000)
    def shutdown(self):
        self._closing=True;self.background_timer.stop();self.selection_timer.stop();self.save_timer.stop();self.direct_timer.stop();self.runtime.close()
        self.scene.selectionChanged.disconnect(self.selection);self.list.itemSelectionChanged.disconnect(self.list_select)
    def pick_scene(self):
        if self._updating:return
        data=self.scene_pick.currentData()
        if not data:self.ep=self.sc=self.sh=''
        else:self.ep,self.sc=data;self.sh=''
        self.stop_auto('Đã đổi phạm vi')
        self.selection_timer.stop();self.refresh(True);self.initial_view()
    def refresh(self,force=False):
        if self._closing:return
        if not self.safe_to_update() or not self.isVisible() or self.selection_timer.isActive():
            # Even a non-forced DB refresh must survive a gesture or busy action.
            # background_tick drains the coalesced request at the next safe point.
            self._refresh_pending=True
            return
        force=force or self._refresh_pending;self._refresh_pending=False
        if self._safe_mode and not force and self._last_render is not None:return
        token=self.db_token();now=time.monotonic()
        if not force and self._last_render==token and now-self._last_render_time<30:return
        self._refreshing=True;crash_trace.record('refresh_begin',force=bool(force))
        try:
            self._render(force)
            self._last_render=token;self._last_render_time=now
            crash_trace.record('refresh_end',nodes=len(self.items))
        except Exception as ex:
            self._last_render=None;self.fingerprint=None;self._topology=None;crash_trace.record('refresh_error',error_type=type(ex).__name__);raise
        finally:self._refreshing=False
    def _render(self,force=False):
        changed=self.pid!=self.studio.pid
        if changed:
            if self.save_timer.isActive():self.save_timer.stop();self.save_positions()
            self.stop_auto('Đã đổi dự án');self.pid=self.studio.pid;self.ep=self.sc=self.sh='';self.positions={};self.selected=None
            if self.pid:
                try:self.positions=json.loads(self.posfile().read_text(encoding='utf-8'))
                except (OSError,ValueError):pass
                if not isinstance(self.positions,dict):self.positions={}
                scenes=self.studio.store.scenes(self.pid)
                if scenes:self.ep,self.sc=scenes[0]['episode_id'],scenes[0]['id']
                pref=self.positions.get('__v3_view__',{});scope=pref.get('scope',[])
                if isinstance(scope,list) and len(scope)==3 and all(isinstance(x,str) for x in scope):self.ep,self.sc,self.sh=scope
            force=True
        scenes=self.studio.store.scenes(self.pid) if self.pid else []
        first_scene=bool(scenes and not self._had_scenes)
        if first_scene and not self.sc and not self.ep:self.ep,self.sc=scenes[0]['episode_id'],scenes[0]['id'];force=True
        self._had_scenes=bool(scenes)
        if self.sc and not any(s['id']==self.sc for s in scenes):self.sc=self.sh=''
        if self.ep and not any(s['episode_id']==self.ep for s in scenes):self.ep=self.sc=self.sh=''
        plan=Plan(self.studio.store,self.pid) if self.pid else None;ns,es=graph(self.studio.store,self.pid,self.ep,self.sc,self.sh,plan=plan)
        # Storyboard is ordered by actual shot position; library uses actual records only.
        mode=self.mode.currentIndex(); cards=ns
        if mode==1:
            cards=[]
            for sc in scenes:
                if self.ep and sc['episode_id']!=self.ep:continue
                if self.sc and sc['id']!=self.sc:continue
                g,_=graph(self.studio.store,self.pid,sc['episode_id'],sc['id'],plan=plan);cards.extend(n for n in g if n['kind']=='shot')
        elif mode==2:
            cards=[]
            for a in (self.studio.store.assets(self.pid) if self.pid else []):
                cards.append(dict(id=a['asset_id'],kind='asset',target=a['owner_id'],title=a['owner_id']+' · '+a['role'],status='Đã duyệt' if a['approved'] else 'Chờ duyệt',path=a['local_path'],detail=Path(a['local_path']).name,asset_id=a['asset_id'],owner_type=a['owner_type']))
            for sh in (self.studio.store.shots(self.pid) if self.pid else []):
                if sh['media_path']:cards.append(dict(id=sh['id'],kind='shot',target=sh['id'],title=sh['id']+' · Video',status=sh['status'],path=sh['media_path'],detail=sh['prompt'],duration=sh['duration_sec']))
        # Include asset changes even if the master/shot itself hasn't changed.
        fp=json.dumps([ns,es,cards,self.search.text(),mode,[(a['asset_id'],a['approved']) for a in self.studio.store.assets(self.pid)] if self.pid else []])
        if fp==self.fingerprint and not changed:return
        old_data=self.selected;old_id=(old_data or {}).get('id');old_asset=self.assets.currentData();selected_ids={n.data['id'] for n in self.scene.selectedItems() if isinstance(n,Node)};self._updating=True;self.built=False;self.selection_timer.stop();self.scene.blockSignals(True);self.list.blockSignals(True)
        try:
            self.crumb.setText(' / '.join(x for x in ('Phim',episode_label(self.ep) if self.ep else '',next((c['title'] for c in scenes if c['id']==self.sc),''),self.sh.rsplit('_',1)[-1] if self.sh else '') if x));self.scene_pick.clear()
            for text,value in navigation(scenes):self.scene_pick.addItem(text,value)
            for i in range(self.scene_pick.count()):
                if self.scene_pick.itemData(i) and tuple(self.scene_pick.itemData(i))==(self.ep,self.sc):self.scene_pick.setCurrentIndex(i);break
            f=self.search.text().casefold();pos=layout(ns);saved=self.positions.get('v3|'+self.scope(),{})
            if not isinstance(saved,dict):saved={}
            visible=[n for n in ns if not f or f in (n['title']+' '+status_text(n['status'])).casefold()]
            ids={n['id'] for n in visible};edges=[(a,b) for a,b in es if a in ids and b in ids]
            topology=(self.pid,self.scope(),tuple(n['id'] for n in visible),tuple(edges))
            if topology!=self._topology:
                self.items={};self.lines=[];self.scene.clear()
                for n in visible:
                    item=Node(self,n);self.scene.addItem(item);xy=saved.get(n['id'],pos[n['id']])
                    if not isinstance(xy,(list,tuple)) or len(xy)!=2 or not all(isinstance(x,(float,int)) and math.isfinite(x) and abs(x)<10_000_000 for x in xy):xy=pos[n['id']]
                    item.setPos(*xy);self.items[n['id']]=item
                for a,b in edges:
                    line=QGraphicsPathItem();line.setPen(QPen(QColor('#788caf'),2));line.setZValue(-1);self.scene.addItem(line);self.lines.append((a,b,line))
                self._topology=topology
            else:
                for n in visible:
                    item=self.items[n['id']];pix=self.thumbnail(n.get('preview_path') or n['path'])
                    if item.data!=n or item.pix is not pix:item.data=n;item.pix=pix;item.redraw()
            self.list.clear()
            for n in (cards if mode!=0 else []):
                if f and f not in (n['title']+' '+status_text(n['status'])).casefold():continue
                li=QListWidgetItem(n['title']+'\n'+status_text(n['status'])+'\n'+n.get('action',{}).get('label',''));li.setData(Qt.UserRole,n);pix=self.thumbnail(n.get('preview_path') or n['path']);
                if pix is not None:li.setIcon(QIcon(pix));li.setData(int(Qt.UserRole)+1,repr(image_key(n.get('preview_path') or n['path'])))
                self.list.addItem(li)
            self.built=True;self._last_positions={k:[n.x(),n.y()] for k,n in self.items.items()};self.update_lines();self.scene.setSceneRect(self.scene.itemsBoundingRect().adjusted(-100,-100,100,100));self.summary.setText(f'{len(self.items)} thẻ · {len(scenes)} cảnh · {len(self.studio.store.shots(self.pid)) if self.pid else 0} Shot' if self.pid else 'Tạo dự án và nhập ZIP để bắt đầu')
            d=None
            if mode==0 and not changed:
                for key in selected_ids:
                    if key in self.items:self.items[key].setSelected(True)
                if old_id in self.items and old_id in selected_ids:d=self.items[old_id].data
                elif selected_ids:
                    d=next((n.data for n in self.items.values() if n.isSelected()),None)
            elif mode!=0:
                for i in range(self.list.count()):
                    if self.list.item(i).data(Qt.UserRole)['id']==old_id:self.list.setCurrentRow(i);d=self.list.item(i).data(Qt.UserRole);break
            if not d and not changed and old_data and old_data.get('kind')=='slot' and self.pid:
                pl=Plan(self.studio.store,self.pid)
                if old_id in pl.slot_by:d=self.slot_data(pl,old_id)
            self.show_data(d,old_asset if d and d.get('id')==old_id else None)
            self.fingerprint=fp
        finally:self.scene.blockSignals(False);self.list.blockSignals(False);self._updating=False
        if changed or first_scene:
            self._fit_pending=True
            if self.isVisible():QTimer.singleShot(0,self.initial_view)
    def showEvent(self,e):
        super().showEvent(e)
        QTimer.singleShot(0,lambda:self.studio.safe(lambda:self.refresh(True)))
        if self._fit_pending:QTimer.singleShot(0,self.initial_view)
    def initial_view(self):
        if not self.isVisible():return
        self._fit_pending=False
        pref=self.positions.get('__v3_view__',{})
        if pref.get('scope')==[self.ep,self.sc,self.sh]:
            try:
                self.view.set_zoom(float(pref['zoom']));self.view.centerOn(float(pref['center'][0]),float(pref['center'][1]));return
            except (ValueError,TypeError,KeyError,IndexError):pass
        self.fit()
        # Default readable cards, explicit Fit can still show the entire graph.
        if self.items and self.view.transform().m11()<.7:
            self.view.set_zoom(.7);self.view.horizontalScrollBar().setValue(self.view.horizontalScrollBar().minimum());self.view.verticalScrollBar().setValue(self.view.verticalScrollBar().minimum())
    def fit(self):
        if not self.isVisible():self._fit_pending=True;return
        self._fit_pending=False
        if self.items:
            r=self.scene.itemsBoundingRect().adjusted(-25,-25,25,25);self.view.resetTransform();self.view.fitInView(r,Qt.KeepAspectRatio);self.view.set_zoom(self.view.transform().m11());self.view.centerOn(r.center())
    def reset(self):
        self.positions.pop('v3|'+self.scope(),None);self._topology=None;self.fingerprint=None;self.refresh(True);self.save_positions();self.fit()
    def show_data(self,d,preferred=None):
        self.selected=d;self.assets.blockSignals(True);self.assets.clear();self.preview.clear();self.preview.setText('Chọn ảnh hoặc video để xem');self.text.clear()
        self.title.setText(d['title']+'\n'+status_text(d['status']) if d else 'Chọn một thẻ');act=(d or {}).get('action',{});self.primary_btn.setText(act.get('label','Thao tác tiếp theo'));self.primary_btn.setEnabled(bool(d));self.primary_btn.setToolTip(act.get('reason','')); self.approve_btn.setEnabled(bool(d and d['kind'] in ('character','environment','scene','shot','slot','asset')));self.generate_btn.setEnabled(bool(d and d['kind'] in ('character','environment','scene','slot','shot')));self.open_btn.setEnabled(bool(d))
        if d:
            self.text.setPlainText(('LỜI THOẠI\n'+d['dialogue']+'\n\n') if d.get('dialogue') else '');self.text.appendPlainText(d['detail']);k=d['kind'];t=d['target'];store=self.studio.store;records=[]
            if k in ('character','environment'):records=store.assets(self.pid,k,t)
            elif k=='slot':
                records=store.many('SELECT DISTINCT l.* FROM native_attempts n JOIN asset_library l ON l.asset_id=n.asset_id WHERE n.project_id=? AND n.slot_id=?',(self.pid,t))
                slot=native.get_slot(store,self.pid,t);locked=store.asset(self.pid,slot['selected_asset_id']) if slot and slot['selected_asset_id'] else None
                if locked and all(a['asset_id']!=locked['asset_id'] for a in records):records.insert(0,locked)
            elif k=='asset':records=[store.asset(self.pid,d['asset_id'])]
            elif k=='shot':records=store.assets(self.pid,'keyframe',t)
            elif k=='scene':records=store.assets(self.pid,'storyboard',t)
            if d['path']:self.assets.addItem('Nội dung hiện tại',('path',d['path']))
            for a in records:
                if a:self.assets.addItem(('✓ ' if a['approved'] else '')+Path(a['local_path']).name,('asset',a['asset_id']))
            # Prefer a registered image over an empty/legacy path for approval.
            index=0
            if k in ('character','environment','slot','asset') and records:
                matches=[i for i in range(self.assets.count()) if tuple(self.assets.itemData(i))==('asset',next((a['asset_id'] for a in records if a and a['local_path']==d['path']),''))]
                index=matches[0] if matches else self.assets.count()-1
            for i in range(self.assets.count()):
                if preferred and tuple(self.assets.itemData(i))==tuple(preferred):index=i;break
            self.assets.setCurrentIndex(index)
        self.assets.blockSignals(False);self.preview_asset()
    def selected_media(self):
        data=self.assets.currentData()
        if not data:return '',None
        if data[0]=='asset':
            a=self.studio.store.asset(self.pid,data[1]);return (a['local_path'],a) if a else ('',None)
        return data[1],None
    def preview_asset(self):
        path,a=self.selected_media();pix=self.thumbnail(path);self.preview.clear()
        if pix is not None:self.preview.setPixmap(pix.scaled(QSize(300,205),Qt.KeepAspectRatio,Qt.SmoothTransformation))
        else:self.preview.setText('▶ Video — bấm xem' if path and Path(path).is_file() and Path(path).suffix.lower()=='.mp4' else 'Chưa có ảnh / video')
    def selection(self):
        if not self._updating and not self._closing:self.selection_timer.start(0)
    def list_select(self):
        self.selection()
    def flush_selection(self):
        if self._closing:return
        if not self.safe_to_update():self.selection_timer.start(60);return
        if self.mode.currentIndex()==0:
            chosen=[n.data for n in self.scene.selectedItems() if isinstance(n,Node)]
            current=(self.selected or {}).get('id')
            d=next((n for n in chosen if n['id']==current),chosen[0] if chosen else None)
        else:
            i=self.list.currentItem();d=i.data(Qt.UserRole) if i else None
        if d is self.selected:return
        crash_trace.record('selection_begin',kind=(d or {}).get('kind','none'))
        self.studio.safe(lambda:self.show_data(d))
        crash_trace.record('selection_end')
    def finish_gesture(self):
        if self._closing or self._updating:return
        # View's Qt handler has returned; save only layout, never production state.
        self.selection()
        if self.built and self._topology and self._topology[:2]==(self.pid,self.scope()):
            current={k:[n.x(),n.y()] for k,n in self.items.items()}
            if any(getattr(self,'_last_positions',{}).get(k)!=v for k,v in current.items()):self.studio.safe(self.moved)
            self._last_positions=current
    def open_selected_scope(self):
        if not self.selected:raise ValueError('Chọn thẻ trước')
        self.enter(dict(self.selected))
    def enter(self,d):
        k=d['kind'];t=d['target']
        if k=='episode':self.ep=t;self.sc=self.sh=''
        elif k=='scene':
            sc=self.studio.store.scene(self.pid,t);self.ep=sc['episode_id'];self.sc=t;self.sh=''
        elif k=='shot' and self.mode.currentIndex()==0:self.sh=t
        else:self.show_data(d);self.open_media();return
        self.stop_auto('Đã đổi phạm vi');self.refresh(True);self.initial_view()
    def back(self):
        self.stop_auto('Đã đổi phạm vi')
        if self.sh:self.sh=''
        elif self.sc:self.sc=''
        else:self.ep=''
        self.refresh(True);self.initial_view()
    def open_media(self):
        p,_=self.selected_media()
        if not p or not Path(p).is_file():raise ValueError('Chưa có media thực')
        dlg=QDialog(self);dlg.setWindowTitle(Path(p).name);dlg.resize(920,650);v=QVBoxLayout(dlg)
        if Path(p).suffix.lower()=='.mp4':
            try:
                from PySide6.QtMultimedia import QMediaPlayer,QAudioOutput
                from PySide6.QtMultimediaWidgets import QVideoWidget
            except ImportError:raise ValueError('Qt Multimedia chưa có; dùng Mở ngoài Tool trong chi tiết kỹ thuật')
            video=QVideoWidget();v.addWidget(video,1);player=QMediaPlayer(dlg);audio=QAudioOutput(dlg);player.setAudioOutput(audio);player.setVideoOutput(video);player.setSource(QUrl.fromLocalFile(str(Path(p).resolve())))
            controls=QHBoxLayout();v.addLayout(controls);self.btn(controls,'Phát',player.play);self.btn(controls,'Tạm dừng',player.pause);seek=QSlider(Qt.Horizontal);controls.addWidget(seek,1);player.durationChanged.connect(lambda n:seek.setRange(0,n));player.positionChanged.connect(seek.setValue);seek.sliderMoved.connect(player.setPosition);msg=QLabel('');v.addWidget(msg);player.errorOccurred.connect(lambda *_:msg.setText(player.errorString()));self.btn(controls,'Mở ngoài',lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(p).resolve()))));player.play();dlg.exec();player.stop();player.setSource(QUrl());return
        reader=QImageReader(p);reader.setAutoTransform(True);sz=reader.size();sz.scale(QSize(1100,800),Qt.KeepAspectRatio);reader.setScaledSize(sz);im=reader.read()
        if im.isNull():raise ValueError('Không đọc được ảnh: '+reader.errorString())
        img=QLabel();img.setAlignment(Qt.AlignCenter);img.setPixmap(QPixmap.fromImage(im));v.addWidget(img,1);dlg.exec()
    def approve_image(self):
        if self._safe_mode:raise ValueError('Chế độ chẩn đoán: không duyệt ảnh')
        d=self.selected or {};k=d.get('kind');p,a=self.selected_media();st=self.studio
        if not p:raise ValueError('Chọn ảnh đã tạo trước')
        if k=='slot':
            if not a:raise ValueError('Chọn ứng viên đúng slot')
            if st.confirm('Đã xem ảnh thật và muốn khóa ứng viên này?'):native.select_candidate(st.store,self.pid,d['target'],a['asset_id'])
            else:return
        elif k in ('character','environment') or (k=='asset' and a and a['owner_type'] in ('character','environment')):
            typ=a['owner_type'] if k=='asset' else k;owner=a['owner_id'] if k=='asset' else d['target'];kind='characters' if typ=='character' else 'environments'
            if not st.confirm('Đã xem ảnh thật và muốn duyệt Master? Ảnh Master hợp lệ sẽ tự liên kết cho các tập; Gate hình ảnh liên quan có thể cần duyệt lại.'):return
            result=approve_master_image(st.store,self.pid,kind,owner,a['asset_id'] if a else '',p)
            if result=='legacy_unlocked':st.info('Master đã duyệt nhưng chưa thể liên kết an toàn. Kiểm tra job đang chạy, SHA-256 hoặc khóa cũ; không tạo lại.')
        elif a and k in ('scene','shot','asset') and a['owner_type'] in ('storyboard','keyframe'):
            expected={'scene':'storyboard','shot':'keyframe'}.get(k,a['owner_type'])
            if a['owner_type']!=expected or a['owner_id']!=d['target']:raise ValueError('Ảnh không thuộc thẻ đang chọn')
            slots=st.store.many('SELECT DISTINCT slot_id FROM native_attempts WHERE project_id=? AND asset_id=?',(self.pid,a['asset_id']))
            if len(slots)!=1:raise ValueError('Cần chọn đúng ứng viên slot trong hàng đợi ảnh V7')
            if not st.confirm('Đã xem ảnh thật và muốn khóa ảnh tham chiếu này?'):return
            native.select_candidate(st.store,self.pid,slots[0]['slot_id'],a['asset_id'])
        else:raise ValueError('Chọn ảnh đã tạo của Master, storyboard, keyframe hoặc slot để duyệt')
        st.refresh_all()
    def generate_selected(self):self.selected_action()
    def toggle_details(self):self.detail_panel.setVisible(not self.detail_panel.isVisible())
    def fullscreen(self):
        st=self.studio
        if st.isFullScreen():
            if getattr(self,'_was_maximized',False):st.showMaximized()
            else:st.showNormal()
        else:self._was_maximized=st.isMaximized();st.showFullScreen()
    def selected_action(self):
        if not self.selected:raise ValueError('Chọn thẻ trước')
        self.activate(dict(self.selected),self.pid)
    def select_data(self,d):
        self._updating=True
        try:
            self.scene.clearSelection()
            if d['id'] in self.items:self.items[d['id']].setSelected(True)
        finally:self._updating=False
        self.selection_timer.stop();self.show_data(d)
    def slot_data(self,plan,sid):
        s=plan.slot_by[sid];a=plan.slot_action(s);asset=plan.assets.get(a.get('asset'),{})
        return dict(id=sid,target=sid,kind='slot',title=role_label(s['role'])+' · '+s['owner_id'],status='Chờ duyệt' if a['code']=='approve_slot' else 'Đã khóa' if s['selected_asset_id'] else 'Chờ tạo',path=asset.get('local_path',''),detail=json.loads(s['spec']).get('prompt',''),action=a)
    def activate(self,d,pid):
        if self._safe_mode and d.get('action',{}).get('code') not in ('open','view'):raise ValueError('Chế độ chẩn đoán: không sản xuất hoặc duyệt trên Canvas')
        if self.action_busy:return
        self.action_busy=True
        try:self._activate(d,pid)
        finally:self.action_busy=False;self.refresh(True)
        if d.get('action',{}).get('code')=='open':self.initial_view()
    def _activate(self,d,pid):
        st=self.studio
        if pid!=st.pid or pid!=self.pid:raise ValueError('Dự án đã thay đổi; chọn lại thẻ')
        plan=Plan(st.store,pid);k=d['kind'];t=d['target']
        if k=='asset':self.select_data(d);self.open_media();return
        a=plan.for_node(k,t,plan.scope(self.ep,self.sc,self.sh)[2]);code=a['code'];target=a['target'];self.select_data(dict(d,action=a))
        old=d.get('action',{})
        if old and (old.get('code'),old.get('target'))!=(code,target):st.info('Trạng thái vừa thay đổi. Bấm lại nút mới.');return
        if code=='blocked':st.info(a['reason']);return
        if code=='open':
            if k=='movie':self.ep=self.sc=self.sh='';self.stop_auto('Đã đổi phạm vi')
            else:self.enter(d)
            return
        if code in ('gate_a','gate_b'):
            c=plan.scene_by[target];g='A' if code=='gate_a' else 'B'
            # Explicit review, never approve silently in automatic production.
            if st.confirm(('Duyệt kịch bản và lời thoại?\n'+c['script']) if g=='A' else 'Bạn đã xem và duyệt toàn bộ Master, storyboard, keyframe của cảnh '+c['title']+'?'):
                st.store.approve(pid,target,g,'Người dùng duyệt trực tiếp Canvas');st.refresh_all()
            return
        if code=='approve_slot':
            self.show_data(self.slot_data(plan,target),('asset',a['asset']));self.open_media()
            # Multiple candidates: user chooses from inspector rather than silent approval.
            if self.assets.count()>2:self.detail_panel.show();st.info('Có nhiều phiên bản. Chọn ảnh trong bảng bên phải rồi bấm Duyệt ảnh đã chọn.');return
            self.approve_image();return
        if code=='approve_master':self.open_media();self.approve_image();return
        if code=='view':
            if k=='slot':self.show_data(self.slot_data(plan,t))
            self.open_media();return
        if code=='job':
            j=st.store.one('SELECT * FROM muse_jobs WHERE project_id=? AND id=?',(pid,target))
            if not j:raise ValueError('Job không tồn tại')
            if j['status'].lower()=='completed' and j['asset_id']:st._download_job(target,auto=True)
            elif j['provider_jobid']:st._poll_job(target)
            else:st.info('Job chưa rõ kết quả gửi. Không gửi lại tự động.\n'+str(j.get('error',''))[:400])
            return
        if code in ('qc','repair'):
            if code=='repair':self.repair_selected();return
            self.open_media();self.mark_selected_qc(True);return
        if code=='legacy_image':
            typ='characters' if k=='character' else 'environments';tbl,_,desc,_=st.masters[typ]
            for i in range(tbl.rowCount()):
                if tbl.item(i,0) and tbl.item(i,0).text()==t:tbl.selectRow(i);st.do_master_image(typ,tbl,desc);return
            raise ValueError('Không thấy Master')
        if code in ('image','video'):
            self.ensure_muse(code=='video');self.capacity_check()
            if st.confirm(a['label']+' — gửi 1 job Muse thật? Có thể tiêu hạn mức. Tự theo dõi và tải kết quả, không tự duyệt.'):
                st.muse_auto.setChecked(True);self.submit_action(a);st.refresh_all()
    def ensure_muse(self,video=False):
        st=self.studio
        if self._safe_mode:raise ValueError('Chế độ chẩn đoán: không gửi Muse từ Canvas')
        if not st.muse_browser_confirm.isChecked() or not st.muse_token.text().strip():raise ValueError('Cần client key và xác nhận driver thật. Mở Kết nối Muse / tùy chọn trên Canvas hoặc Cài đặt.')
        # Video reference confirmation is enforced again in original _submit.
    def capacity(self):
        st=self.studio;active=st.store.one("SELECT COUNT(*) n FROM muse_jobs WHERE LOWER(status) IN ('submitting','unknown','started','queued','pending','running','processing','in_progress','completed')")['n'];return max(0,st.gateway_concurrency.value()-active)
    def capacity_check(self):
        if not self.capacity():raise ValueError('Đã hết suất Muse; chờ job hiện có tải xong')
    def submit_action(self,a):
        st=self.studio;pid=st.require_pid();self.capacity_check();self.ensure_muse(a['code']=='video')
        if a['code']=='image':
            s,spec,refs=native.prepare(st.store,pid,a['target']);st.native_submit(pid,s,spec,refs)
        elif a['code']=='video':
            sh=st.store.shot(pid,a['target'])
            if not sh or sh['media_path']:raise ValueError('Video đã có hoặc Shot không tồn tại')
            st._submit(a['target'],'AUTO_POOL',quiet=True)
        else:raise ValueError('Không phải tác vụ sản xuất')
    def muse_options(self):
        st=self.studio;dlg=QDialog(self);dlg.setWindowTitle('Kết nối Muse');v=QVBoxLayout(dlg);v.addWidget(QLabel('Client key được quản lý trong Cài đặt. Không hiển thị key ở đây.'))
        real=QCheckBox('Tôi xác nhận driver browser thật, account đăng nhập và đã test phiên thật');real.setChecked(st.muse_browser_confirm.isChecked());v.addWidget(real)
        refs=QCheckBox('Tôi chấp nhận thử video reference chưa xác minh đầy đủ');refs.setChecked(st.muse_video_ref_experiment.isChecked());v.addWidget(refs)
        auto=QCheckBox('Tự theo dõi và tải job đã gửi');auto.setChecked(st.muse_auto.isChecked());v.addWidget(auto)
        self.btn(v,'Lưu lựa chọn',dlg.accept,True);self.btn(v,'Hủy',dlg.reject)
        if dlg.exec()==QDialog.Accepted:st.muse_browser_confirm.setChecked(real.isChecked());st.muse_video_ref_experiment.setChecked(refs.isChecked());st.muse_auto.setChecked(auto.isChecked())
    def chosen_shot(self):
        d=self.selected or {}
        if d.get('kind')!='shot':raise ValueError('Chọn Shot có video')
        sh=self.studio.store.shot(self.pid,d['target'])
        if not sh or not sh['media_path'] or not Path(sh['media_path']).is_file():raise ValueError('Shot chưa có video thực')
        return sh
    def audio_selected(self):
        if self._safe_mode:raise ValueError('Chế độ chẩn đoán: không chạy Audio QC')
        self.studio.r7_run_audio(self.pid,self.chosen_shot())
    def mark_selected_qc(self,passed):
        if self._safe_mode:raise ValueError('Chế độ chẩn đoán: không thay đổi QC')
        st=self.studio;sh=self.chosen_shot();note='Duyệt trên Canvas'
        if passed and dialogue_r7.strict(sh):
            r=dialogue_r7.report_for(st.store,self.pid,sh)
            if not r or r['flags']:
                note,ok=QInputDialog.getMultiLineText(self,'QC thoại','QC thoại chưa chạy hoặc có cảnh báo. Ghi lý do nếu muốn duyệt thủ công:')
                if not ok or not note.strip():return
                if not st.confirm('Xác nhận đã nghe toàn bộ lời thoại nguyên văn và chấp nhận cảnh báo?'):return
        if passed and not st.confirm('Bạn đã xem/nghe video thật, xác nhận nhân vật, bối cảnh, hành động, người nói và âm thanh?'):return
        if not passed:
            note,ok=QInputDialog.getMultiLineText(self,'QC không đạt','Mô tả lỗi của Shot:')
            if not ok or not note.strip():return
        st.store.mark_shot_qc(self.pid,sh['id'],passed,note);st.refresh_all()
    def reject_selected(self):self.mark_selected_qc(False)
    def repair_selected(self):
        sh=self.chosen_shot();st=self.studio
        for i in range(st.qc_table.rowCount()):
            if st.qc_table.item(i,0) and st.qc_table.item(i,0).text()==sh['id']:st.qc_table.selectRow(i);st.r7_repair_export();return
        raise ValueError('Không thấy Shot trong QC')
    def details(self):
        d=self.selected or {};k=d.get('kind');t=d.get('target')
        st=self.studio
        if not d:raise ValueError('Chọn thẻ trước')
        if k=='slot':st.native_dialog();return
        if k=='asset':
            a=st.store.asset(self.pid,d.get('asset_id',''));k=a['owner_type'] if a else '';t=a['owner_id'] if a else ''
        if k in ('character','environment'):
            typ='characters' if k=='character' else 'environments';st.open_legacy(2 if k=='character' else 3);tbl=st.masters[typ][0]
        elif k=='shot':st.open_legacy(6);tbl=st.qc_table
        else:st.open_legacy(1);tbl=st.scene_table;t=self.sc or t
        for i in range(tbl.rowCount()):
            if tbl.item(i,0) and tbl.item(i,0).text()==t:tbl.selectRow(i);return
        tbl.clearSelection()
        raise ValueError('Không tìm thấy thẻ tương ứng trong trang kỹ thuật')
    def approve(self,g):
        if self._safe_mode:raise ValueError('Chế độ chẩn đoán: không duyệt cảnh')
        d=self.selected or {};sid=d['target'] if d.get('kind')=='scene' else self.sc
        if d.get('kind')=='shot':
            sh=self.studio.store.shot(self.pid,d['target']);sid=sh['scene_id'] if sh else sid
        if not sid:raise ValueError('Chọn cảnh trước')
        st=self.studio
        if st.confirm('Bạn đã kiểm tra '+('kịch bản, lời thoại' if g=='A' else 'ảnh Master, storyboard và Shot')+' của '+sid+'?'):
            st.store.approve(st.require_pid(),sid,g,'Người dùng duyệt trên Canvas');st.refresh_all()
    def batch_selected(self):
        st=self.studio;pid=st.require_pid();plan=Plan(st.store,pid);acts={}
        for n in self.scene.selectedItems():
            if isinstance(n,Node):
                a=plan.for_node(n.data['kind'],n.data['target'],plan.scope(self.ep,self.sc,self.sh)[2])
                if a['code'] in ('image','video') and not a.get('retry'):acts[a['target']]=a
        ready=list(acts.values())[:min(self.capacity(),st.muse_batch.value())]
        if not ready:raise ValueError('Giữ Ctrl để chọn nhiều Node đủ điều kiện tạo ảnh/video.')
        self.ensure_muse()
        if st.confirm(f'Gửi {len(ready)} job mới cho các Node đã chọn? Không tự duyệt.'):
            st.muse_auto.setChecked(True)
            for a in ready:self.submit_action(a)
            st.refresh_all()
    def batch_images(self):self.batch_direct('image')
    def batch_direct(self,kind):
        st=self.studio;pid=st.require_pid();self.ensure_muse(kind=='video');self.capacity_check()
        acts=Plan(st.store,pid).batch(self.ep,self.sc,self.sh,kind)[:min(self.capacity(),st.muse_batch.value())]
        if not acts:raise ValueError('Không có job đủ điều kiện trong phạm vi đang xem. Duyệt các Node đang chờ.')
        if st.confirm(f'Gửi {len(acts)} job Muse trong phạm vi đang xem? Có thể tiêu hạn mức. Không tự duyệt.'):
            st.muse_auto.setChecked(True)
            for a in acts:self.submit_action(a)
            st.refresh_all()
    def stop_auto(self,reason='Đã dừng gửi mới; job đã gửi vẫn được theo dõi'):
        self.auto_scope=None;self.auto_left=0
        if hasattr(self,'auto_label'):self.auto_label.setText(reason)
    def next_step(self):
        st=self.studio;pid=st.require_pid();self.ensure_muse()
        if self.auto_scope:return
        maximum,ok=QInputDialog.getInt(self,'Sản xuất tự động','Số job mới tối đa cho lần chạy này (chỉ phạm vi đang xem):',10,1,200)
        if not ok:return
        if not st.confirm(f'Cho phép gửi tối đa {maximum} job Muse thật, tự theo dõi/tải, dừng khi cần duyệt hoặc hết giới hạn? Không tự duyệt và không gửi lại UNKNOWN.'):return
        st.muse_auto.setChecked(True);self.auto_scope=(pid,self.ep,self.sc,self.sh);self.auto_left=maximum;self.auto_label.setText('Tự động · còn '+str(maximum)+' job');self.auto_tick()
    def auto_tick(self):
        if not self.auto_scope or not self.safe_to_update():return
        st=self.studio
        if self.auto_scope!=(st.pid,self.ep,self.sc,self.sh) or not self.isVisible():self.stop_auto('Dừng vì đổi không gian làm việc');return
        if self.auto_left<=0:self.stop_auto('Đã hết số job cho phép');return
        self.auto_busy=True
        try:
            plan=Plan(st.store,st.pid);acts=plan.batch(self.ep,self.sc,self.sh);cap=self.capacity()
            if not acts:
                _,shots,slots=plan.scope(self.ep,self.sc,self.sh);targets={s['id'] for s in shots}|{s['slot_id'] for s in slots}
                if any(j['status'].lower() in ACTIVE and j['status'].lower()!='unknown' for t in targets for j in plan.jobs.get(t,[])):
                    self.auto_label.setText('Đang chờ Muse hoàn tất');return
                self.stop_auto('Chờ bạn duyệt / kiểm tra hoặc đã hoàn tất');return
            if not cap:self.auto_label.setText('Đang chờ suất Muse');return
            for a in acts[:min(cap,self.auto_left,st.muse_batch.value())]:
                self.submit_action(a);self.auto_left-=1
            self.auto_label.setText('Tự động · còn '+str(self.auto_left)+' job');st.refresh_all()
        except Exception as ex:
            self.stop_auto('Dừng gửi mới: '+str(ex)[:100]);st.statusBar().showMessage(str(ex),15000)
        finally:self.auto_busy=False
