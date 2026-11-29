"""Small per-project control dialog; all work uses existing worker/lock mechanisms."""
from pathlib import Path
from PySide6.QtWidgets import QDialog,QFormLayout,QSpinBox,QCheckBox,QLineEdit,QDialogButtonBox,QLabel,QFileDialog,QPushButton,QHBoxLayout,QComboBox
from .hf16_fix01j import settings,configure

def dialog(st):
    readonly=bool(st.r8.busy() or st.workers)
    pid=st.require_pid();home=st.store.path.parent;cfg=settings(home,pid);d=QDialog(st);d.setWindowTitle('FIX01J · QC lời thoại / nhịp phim');f=QFormLayout(d);widgets={}
    for k,title in [('enabled','Bật FIX01J QC cho dự án'),('auto_muse_qc','Muse kiểm định MP4 thật (không gọi GPT)'),('shot_expansion','Gấp đôi Shot nguồn, thành phẩm 100–200% (REQUEST mới)'),('burn_subtitles','Xuất bản nháp có phụ đề sau Muse QC'),('unattended','Tự tiếp tục sản xuất (PASS_WITH_NOTE khi QC chưa hoàn hảo)'),('cp07_auto_music_preview','CP07 tự phối nhạc — cho phép sử dụng nhạc thử nội bộ, chưa duyệt phát hành')]:
        w=QCheckBox();w.setChecked(cfg[k]);f.addRow(title,w);widgets[k]=w
    q=QComboBox();q.addItem('DOUBLE CHECK — mặc định','DOUBLE');q.addItem('SMART CHECK — local PASS bỏ qua Muse WAV','SMART');q.setCurrentIndex(q.findData(cfg['qc_mode']));f.addRow('Chế độ QC âm thanh',q);widgets['qc_mode']=q
    for k,title,lo,hi in [('vi','Sai lệch Việt (% WER đơn vị cách dấu cách)',0,50),('en','Sai lệch Anh (% WER)',0,50),('pace','Nhịp phim (1 chậm – 5 nhanh)',1,5),('dialogue_density','Mục tiêu thoại toàn phim (%)',0,100)]:
        w=QSpinBox();w.setRange(lo,hi);w.setValue(cfg[k]);f.addRow(title,w);widgets[k]=w
    for k,title,default in [('vi_model','Model Việt (CT2)','phowhisper-large-ct2'),('en_model','Model Anh (CT2)','faster-whisper-large-v3'),('cross_model','Model kiểm tra chéo','faster-whisper-large-v3')]:
        local=Path(__file__).resolve().parents[1]/'models'/default
        w=QLineEdit(cfg[k] or (str(local) if (local/'model.bin').is_file() else ''));b=QPushButton('Chọn thư mục');h=QHBoxLayout();h.addWidget(w);h.addWidget(b)
        def pick(_,w=w):
            p=QFileDialog.getExistingDirectory(d,'Model CTranslate2',w.text());
            if p:w.setText(p)
        b.clicked.connect(pick);f.addRow(title,h);widgets[k]=w
    l=QLabel('Để trống: sử dụng model local hiện tại. Model mới cài bằng INSTALL_MODELS_FIX01J_WINDOWS.bat. Chưa xác minh năng lực model trên Windows. Ngưỡng không cho phép bỏ câu hoặc đổi nghĩa; Muse quyết định chuyên môn. Cấu hình mới không tự viết lại kịch bản khóa.');l.setWordWrap(True);f.addRow(l)
    if readonly:
        for w in widgets.values():w.setEnabled(False)
        for w in d.findChildren(QPushButton):w.setEnabled(False)
        f.addRow(QLabel('Đang sản xuất — chỉ đọc; không thay đổi cấu hình của Job hiện tại.'))
        b=QDialogButtonBox(QDialogButtonBox.Close);b.rejected.connect(d.reject);f.addRow(b);d.exec();return
    b=QDialogButtonBox(QDialogButtonBox.Save|QDialogButtonBox.Cancel);b.accepted.connect(d.accept);b.rejected.connect(d.reject);f.addRow(b)
    if d.exec()!=QDialog.Accepted:return
    data={k:(w.isChecked() if isinstance(w,QCheckBox) else w.value() if isinstance(w,QSpinBox) else w.currentData() if isinstance(w,QComboBox) else w.text().strip()) for k,w in widgets.items()}
    for k in ('vi_model','en_model','cross_model'):
        if data[k] and not (Path(data[k])/'model.bin').is_file():raise ValueError('Model CT2 chưa cài: '+data[k])
    configure(home,pid,data);st.info('Đã lưu cấu hình FIX01J cho '+pid+'. Gấp đôi Shot áp dụng cho REQUEST mới khi dự phòng quay nguồn 100%. Tiếp tục sản xuất để kiểm định video QC_PENDING. Shot QC_PASS cũ không bị sửa tự động.')
