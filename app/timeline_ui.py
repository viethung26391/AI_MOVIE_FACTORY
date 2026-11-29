"""Practical draft editor: trim, reorder, mix music/SFX, preview/export separate file."""
from pathlib import Path
import uuid,json
from PySide6.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QTableWidget,QTableWidgetItem,QPushButton,QFileDialog,QLabel,QHeaderView
from .media import probe_media
from .postproduction import render_edit

def edit_dialog(st):
    pid=st.require_pid();sc=st.editor_selected();shots=st.store.shots(pid,sc['id'])
    if not st.store.gates(sc)['B'] or not shots or any(s['status']!='QC_PASS' or not Path(s['media_path']).is_file() for s in shots):raise ValueError('Cần Gate B và mọi Shot QC PASS')
    dlg=QDialog(st);dlg.setWindowTitle('Timeline nháp — '+sc['id']);dlg.resize(1050,550);v=QVBoxLayout(dlg)
    v.addWidget(QLabel('Cắt và sắp xếp Shot, giữ âm thanh gốc; thêm nhạc/hiệu ứng theo offset. Xuất bản nháp riêng, không thay thế phim đã duyệt.'))
    clips=QTableWidget(0,4);clips.setHorizontalHeaderLabels(['Shot','Bắt đầu (s)','Kết thúc (s)','Video nguồn']);clips.horizontalHeader().setSectionResizeMode(3,QHeaderView.Stretch);v.addWidget(clips)
    tracks=QTableWidget(0,4);tracks.setHorizontalHeaderLabels(['Loại','Bắt đầu (s)','Âm lượng 0–2','File âm thanh']);tracks.horizontalHeader().setSectionResizeMode(3,QHeaderView.Stretch);v.addWidget(tracks)
    def add(t,vals):
        i=t.rowCount();t.insertRow(i)
        for j,x in enumerate(vals):t.setItem(i,j,QTableWidgetItem(str(x)))
    # Probe one by one only when opening the editor; no heavy video decoding.
    for sh in shots:add(clips,[sh['id'],0,probe_media(sh['media_path'])['duration_seconds'],sh['media_path']])
    def suggest_trim():
        from . import dialogue_r7
        from .postproduction import align_dialogues
        from .cinema_policy import trim_window
        byid={s['id']:s for s in shots};changed=0
        for i in range(clips.rowCount()):
            sh=byid[clips.item(i,0).text()];locked=dialogue_r7.locked(sh)
            if not locked:continue # never shorten intentional silent/action footage automatically
            report=dialogue_r7.report_for(st.store,pid,sh)
            if not report or report.get('asr_uncertain'):continue
            try:
                duration=probe_media(sh['media_path'])['duration_seconds']
                aligned=align_dialogues(locked,report,duration)
                if not aligned:continue
                spans=[(z['start_ms']/1000,z['end_ms']/1000) for z in aligned]
                # Conservative suggestion: trim at most 0.5s at each end, retain 0.4s handles.
                a=round(min(.5,max(0,min(x[0] for x in spans)-.4)),3)
                b=round(max(duration-.5,min(duration,max(x[1] for x in spans)+.4)),3)
                trim_window(duration,spans,a,b)
                clips.item(i,1).setText(str(a));clips.item(i,2).setText(str(b));changed+=1
            except (ValueError,RuntimeError,KeyError,TypeError,OSError):continue
        st.info('Đã gợi ý điểm cắt cho '+str(changed)+' Shot có timing thoại phù hợp. Đây là gợi ý nháp; phải xem hành động, nhịp phim và xác nhận trước xuất. Không đổi bản nguồn hay Gate C.')
    def move(d):
        i=clips.currentRow();j=i+d
        if i<0 or not 0<=j<clips.rowCount():return
        for c in range(clips.columnCount()):
            a=clips.takeItem(i,c);b=clips.takeItem(j,c);clips.setItem(i,c,b);clips.setItem(j,c,a)
        clips.selectRow(j)
    def audio(kind):
        p,_=QFileDialog.getOpenFileName(dlg,'Chọn audio','','Audio (*.wav *.mp3 *.aac *.m4a *.flac *.ogg)')
        if p:add(tracks,[kind,0,0.25,p])
    def remove():
        if tracks.currentRow()>=0:tracks.removeRow(tracks.currentRow())
    def data(t):return [[t.item(i,j).text() for j in range(t.columnCount())] for i in range(t.rowCount())]
    def export():
        if st.pid!=pid:raise ValueError('Dự án đã đổi')
        rows=data(clips);allowed={s['id']:s['media_path'] for s in shots}
        if sorted(x[0] for x in rows)!=sorted(allowed) or any(allowed.get(x[0])!=x[3] for x in rows):raise ValueError('Không thay đổi ID/path Shot')
        from . import dialogue_r7
        from .cinema_policy import trim_window
        from .postproduction import align_dialogues
        byid={s['id']:s for s in shots}
        for x in rows:
            sh=byid[x[0]];duration=probe_media(x[3])['duration_seconds'];start,end=float(x[1]),float(x[2]);locked=dialogue_r7.locked(sh)
            if locked and (start>0 or end<duration):
                report=dialogue_r7.report_for(st.store,pid,sh)
                if not report or report.get('asr_uncertain'):raise ValueError('Chưa có timing thoại đáng tin: '+x[0])
                aligned=align_dialogues(locked,report,duration)
                trim_window(duration,[(z['start_ms']/1000,z['end_ms']/1000) for z in aligned],start,end)
        c=[{'path':x[3],'in':float(x[1]),'out':float(x[2])} for x in rows];a=[{'path':x[3],'offset':float(x[1]),'volume':float(x[2])} for x in data(tracks)]
        dest,_=QFileDialog.getSaveFileName(dlg,'Xuất timeline nháp',str(st.store.path.parent/'media'/pid/(sc['id']+'_'+uuid.uuid4().hex[:8]+'_EDIT.mp4')),'MP4 (*.mp4)')
        if not dest:return
        if not st.confirm('Xuất bản nháp chỉnh sửa? Không tự áp dụng Gate C hoặc phụ đề cũ.'):return
        aspect=st.store.project(pid)['aspect'];dlg.accept();st.tracked_worker('FFMPEG_EDIT','Dựng timeline nháp',sc['id'],lambda report:render_edit(c,a,dest,aspect,report),lambda r:st.info('Bản nháp đã xuất: '+str(dest)+'\nChưa duyệt; sub cũ không còn bảo đảm đồng bộ.'))
    bar=QHBoxLayout();v.addLayout(bar)
    for text,fn in [('Gợi ý cắt bảo vệ thoại',suggest_trim),('Lên',lambda:move(-1)),('Xuống',lambda:move(1)),('Thêm nhạc',lambda:audio('Nhạc')),('Thêm SFX',lambda:audio('SFX')),('Xóa track',remove),('Xuất MP4 nháp',export)]:
        b=QPushButton(text);b.clicked.connect(lambda _,fn=fn:st.safe(fn));bar.addWidget(b)
    dlg.exec()
