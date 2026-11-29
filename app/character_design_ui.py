"""User-controlled character design requests. Separate from approved masters."""
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QComboBox,QLineEdit,QPlainTextEdit,QSpinBox,QPushButton,QLabel,QMessageBox)
from . import character_design as design

def open_dialog(st,home):
    pid=st.require_pid()
    if st.workers or st.r8_busy():raise ValueError('Chờ công việc đang chạy kết thúc')
    rows=design.load(home,pid)
    dlg=QDialog(st);dlg.setWindowTitle('Thiết kế nhân vật — trang phục & giọng nói');dlg.resize(680,520)
    lay=QVBoxLayout(dlg);hint=QLabel('Thiết kế cho REQUEST mới. Để trống hoặc chọn Tự động để GPT đề xuất. Không đổi Master/Voice Bible đã khóa; không điều khiển chính xác Hz trên Muse.');hint.setWordWrap(True);lay.addWidget(hint)
    form=QFormLayout();lay.addLayout(form);names=QComboBox();names.setEditable(True)
    for name in dict.fromkeys([x['name'] for x in rows]+[x['name'] for x in st.store.characters(pid)]):names.addItem(name)
    form.addRow('Nhân vật (tên duy nhất)',names)
    wardrobe=QPlainTextEdit();wardrobe.setPlaceholderText('Ví dụ: OUTFIT 01: sơ mi trắng; OUTFIT 02: áo dài đỏ, dùng ở lễ hội.');form.addRow('Trang phục & cảnh sử dụng',wardrobe)
    hz=QSpinBox();hz.setRange(39,600);hz.setSpecialValueText('Tự động');hz.setValue(39);hz.setSuffix(' Hz');form.addRow('F0 mục tiêu (tham khảo)',hz)
    accent=QLineEdit();form.addRow('Vùng miền / ngôn ngữ',accent);timbre=QLineEdit();form.addRow('Âm sắc / cách nói',timbre)
    status=QLabel();status.setWordWrap(True);lay.addWidget(status)
    def show_name(name):
        x=next((r for r in rows if r['name'].casefold()==name.strip().casefold()),{})
        wardrobe.setPlainText(x.get('wardrobe',''));hz.setValue(x.get('f0_hz') or 39);accent.setText(x.get('accent',''));timbre.setText(x.get('timbre',''))
    def save_one():
        nonlocal rows
        try:
            n=names.currentText().strip();x={'name':n,'wardrobe':wardrobe.toPlainText(),'f0_hz':None if hz.value()==39 else hz.value(),'accent':accent.text(),'timbre':timbre.text()}
            updated=design.clean([r for r in rows if r['name'].casefold()!=n.casefold()]+[x]);design.save(home,pid,updated);rows=updated
            if names.findText(n)<0:names.addItem(n)
            status.setText(f'Đã lưu {len(rows)} hồ sơ cho dự án {pid}. Chỉ áp dụng REQUEST mới.')
        except (ValueError,OSError) as e:QMessageBox.warning(dlg,'Không lưu được',str(e))
    def remove_one():
        nonlocal rows
        try:
            n=names.currentText().strip();updated=[r for r in rows if r['name'].casefold()!=n.casefold()];design.save(home,pid,updated);rows=updated;show_name(n);status.setText(f'Đã bỏ thiết kế yêu cầu. Còn {len(rows)} hồ sơ. Không xóa Master.')
        except (ValueError,OSError) as e:QMessageBox.warning(dlg,'Không lưu được',str(e))
    names.activated.connect(lambda *_:show_name(names.currentText()))
    show_name(names.currentText());bar=QHBoxLayout();lay.addLayout(bar)
    for label,fn in [('Lưu thiết kế',save_one),('Bỏ thiết kế',remove_one),('Đóng',dlg.accept)]:
        b=QPushButton(label);b.clicked.connect(fn);bar.addWidget(b)
    dlg.exec()
