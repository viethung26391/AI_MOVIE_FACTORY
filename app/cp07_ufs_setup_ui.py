"""Skill First controls in the actual create-project form."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget,QFormLayout,QComboBox,QLineEdit,QPushButton,QFileDialog,QGroupBox,QPlainTextEdit,QLabel,QDialog,QVBoxLayout,QListWidget,QListWidgetItem,QDialogButtonBox,QSpinBox,QTableWidget,QTableWidgetItem
from . import cp07_ufs_setup as setup, film_skill_recipe as r


class SkillFirst(QWidget):
    def __init__(self,parent=None,home=None,store=None):
        super().__init__(parent)
        self.raw=None;self.data=None;self.widgets={};self.store=store;self.ref_selections={}
        form=QFormLayout(self)
        self.recipe=QComboBox();self.recipe.setObjectName('ufsFirstRecipe')
        self.recipe.addItem('Giữ quy trình hiện tại',None)
        for label,key in setup.LABELS:self.recipe.addItem(label,key)
        self.path=QLineEdit();self.path.setReadOnly(True)
        self.browse=QPushButton('Chọn bộ ZIP Skill đã duyệt')
        self.group=QComboBox();self.group.setObjectName('ufsFirstConceptGroup')
        self.choice=QComboBox();self.choice.setObjectName('ufsFirstChoice')
        form.addRow('Skill A',self.recipe);form.addRow('Nguồn Skill',self.path);form.addRow('',self.browse)
        form.addRow('Nhóm concept (3D Mỹ)',self.group);form.addRow('Công thức',self.choice)
        self.references=QPushButton('Chọn Master đã duyệt từ dự án cũ');form.addRow('Master/DNA',self.references)
        self.references.clicked.connect(self.pick_references)
        self.extra=QGroupBox('Tùy chọn theo Skill');self.extra_form=QFormLayout(self.extra);form.addRow(self.extra)
        self.recipe.currentIndexChanged.connect(self.refresh)
        self.group.currentIndexChanged.connect(self.refresh_choices)
        self.browse.clicked.connect(self.pick)
        if home is not None:
            try:
                cached=setup.scoped(setup.cache_path(home))
                if cached.is_file():
                    self.raw=r.read_pinned_bundle(cached);self.data=r.audit_bundle(self.raw);self.path.setText(str(cached))
            except (OSError,ValueError,KeyError,TypeError):
                self.raw=None;self.data=None;self.path.setPlaceholderText('Cần bộ ZIP Skill đã duyệt')
        self.refresh()

    def pick(self):
        path,_=QFileDialog.getOpenFileName(self,'Chọn UNIFIED FILM SKILL PRO','','ZIP (*.zip)')
        if not path:return
        try:
            raw=r.read_pinned_bundle(path);data=r.audit_bundle(raw)
        except (OSError,ValueError,KeyError,TypeError) as ex:
            self.raw=None;self.data=None;self.path.clear()
            self.path.setPlaceholderText('ZIP không hợp lệ: '+str(ex)[:120])
        else:
            self.raw=raw;self.data=data;self.path.setText(path)
        self.refresh()

    def refresh(self,*_):
        key=self.recipe.currentData()
        self.browse.setEnabled(key is not None)
        self.group.blockSignals(True);self.group.clear();self.group.addItem('AI tự chọn','AUTO')
        if key=='HH3D_US' and self.data:
            for group in self.data['library_data']['hh3d_concept_map']:self.group.addItem(group,group)
        self.group.blockSignals(False);self.group.setEnabled(key=='HH3D_US' and self.data is not None)
        self.refresh_choices();self.refresh_fields();self.refresh_references()

    def refresh_references(self):
        from .cp07_ufs_master_seed import FIELDS
        key=self.recipe.currentData();self.references.setEnabled(self.store is not None and key in FIELDS and self.data is not None)
        self.references.setText('Master đã duyệt · '+str(len(self.ref_selections.get(key,[])))+' đã chọn')

    def pick_references(self):
        from .cp07_ufs_master_seed import FIELDS
        key=self.recipe.currentData()
        if self.store is None or key not in FIELDS:return
        dlg=QDialog(self);dlg.setWindowTitle('Dùng lại ảnh Master đã duyệt và Voice DNA');dlg.resize(700,500);v=QVBoxLayout(dlg)
        info=QLabel('Chỉ dùng ảnh đã duyệt. Tool sao chép đúng bytes và khóa SHA-256 vào dự án mới. Hồ sơ nhân vật/giọng nói đi kèm; dự án gốc giữ nguyên.');info.setWordWrap(True);v.addWidget(info)
        items=QListWidget();v.addWidget(items);previous=set(self.ref_selections.get(key,[]))
        for project in self.store.projects():
            pid=project['id'];kinds=[('character',self.store.characters(pid))]
            if key=='LATMAT_VN':kinds.append(('environment',self.store.environments(pid)))
            for kind,owners in kinds:
                for owner in owners:
                    if owner['status']!='APPROVED' or not owner['master_path']:continue
                    if not any(a['approved'] and a['local_path']==owner['master_path'] for a in self.store.assets(pid,kind,owner['id'])):continue
                    identity=(pid,kind,owner['id']);item=QListWidgetItem(project['title']+' · '+kind+' · '+owner['name'])
                    item.setData(Qt.UserRole,identity);item.setCheckState(Qt.Checked if identity in previous else Qt.Unchecked);items.addItem(item)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel);v.addWidget(buttons)
        buttons.accepted.connect(dlg.accept);buttons.rejected.connect(dlg.reject)
        if dlg.exec()==QDialog.DialogCode.Accepted:
            self.ref_selections[key]=[tuple(items.item(i).data(Qt.UserRole)) for i in range(items.count()) if items.item(i).checkState()==Qt.Checked]
            self.refresh_references()

    def refresh_fields(self):
        while self.extra_form.rowCount():self.extra_form.removeRow(0)
        self.widgets={};key=self.recipe.currentData()
        self.extra.setVisible(bool(key and self.data))
        if not key or self.data is None:return
        for field in self.data['recipes'][key]['o_nhap']:
            fid=field['id']
            # Existing project episode selector is the only count input.
            if fid=='so_tap' or fid not in setup.CREATIVE_FIELDS:continue
            kind=field['kieu'];label=field['nhan']
            if fid=='so_bo':
                from .cp07_ufs_batch import MAX_SERIES
                w=QSpinBox();w.setRange(1,MAX_SERIES);w.setValue(1)
            elif kind=='chon_nhanh':
                w=QComboBox()
                if fid=='strict_serial':
                    w.addItem('Theo Scene độc lập (mặc định)',False);w.addItem('Tuần tự từng tập',True)
                    w.setObjectName('ufsField_'+fid);self.extra_form.addRow(label,w);self.widgets[fid]=w;continue
                if fid=='che_do_chay':
                    for title,value in [('AUTO A–Z','AUTO_AZ'),('Duyệt từng bước','STEP_REVIEW')]:w.addItem(title,value)
                    w.setObjectName('ufsField_'+fid);self.extra_form.addRow(label,w);self.widgets[fid]=w;continue
                w.addItem('AI tự chọn','AUTO')
                for value in field['lua_chon']:
                    if value=='AUTO':continue
                    if isinstance(value,list):w.addItem(str(value[1]),value[0])
                    else:w.addItem(str(value),value)
                if fid in ('style_id','visual_style'):label+=' (gợi ý, không ghi đè phong cách chính)'
            elif kind=='schedule':
                w=QPlainTextEdit();w.setMaximumHeight(92);w.setPlaceholderText('Một tập: giờ/ngày. Nhiều tập: mỗi dòng Mã tập = giờ/ngày; để trống nếu chưa có lịch.')
            else:
                w=QLineEdit();w.setPlaceholderText('Không bắt buộc')
            w.setObjectName('ufsField_'+fid);self.extra_form.addRow(label,w);self.widgets[fid]=w
        if key in ('HH3D_US','LATMAT_VN','PHIMBO_VN'):
            note=QLabel('Master/DNA tiếp tục dùng registry hiện có. Điều phối, số tập, thời lượng, tỷ lệ và ngôn ngữ giữ các ô chính của dự án.');note.setWordWrap(True);self.extra_form.addRow(note)

    def refresh_choices(self,*_):
        key=self.recipe.currentData();self.choice.clear()
        self.choice.setEnabled(bool(key and self.data and key!='GENERAL_FILM'))
        if not key or self.data is None:return
        group={'nhom_concept':self.group.currentData()} if key=='HH3D_US' else {}
        got=r.catalog_choice(key,self.data['library_data'],group)
        if got['state']=='NOT_APPLICABLE':self.choice.addItem('Không cần công thức',None)
        else:
            self.choice.addItem('AI tự chọn theo ý tưởng','AUTO')
            for row in got['choices']:self.choice.addItem(row['id']+' — '+row['label'],row['id'])

    def prepare(self,home):
        key=self.recipe.currentData()
        if key is None:return None
        if self.raw is None:raise ValueError('Chọn bộ ZIP Skill đã duyệt trước khi tạo dự án.')
        field=setup.FIELDS.get(key)
        inputs={field:self.choice.currentData()} if field else {}
        if key=='HH3D_US':inputs['nhom_concept']=self.group.currentData()
        for fid,w in self.widgets.items():
            value=w.value() if isinstance(w,QSpinBox) else w.currentData() if isinstance(w,QComboBox) else w.toPlainText().strip() if isinstance(w,QPlainTextEdit) else w.text().strip()
            if value not in (None,'','AUTO'):inputs[fid]=value
        from .cp07_ufs_master_seed import FIELDS,normalize_selection
        selections=self.ref_selections.get(key,[])
        if selections:inputs[FIELDS[key]]=normalize_selection(self.store,key,selections)
        return setup.prepare(home,self.raw,key,inputs)


    def batch_rows(self,prepared,title,idea,episodes):
        from .cp07_ufs_batch import count,normalized_rows
        n=count(prepared['recipe_inputs'])
        dlg=QDialog(self);dlg.setWindowTitle('Cấu hình lô '+str(n)+' bộ phim độc lập');dlg.resize(1040,580)
        v=QVBoxLayout(dlg);notice=QLabel('Nhập tên, ý tưởng và số tập riêng từng bộ. Các thông số sản xuất còn lại giữ từ màn hình chính. Lô này chỉ tạo dự án, chưa tự gửi AI.')
        notice.setWordWrap(True);v.addWidget(notice)
        t=QTableWidget(n,4);t.setHorizontalHeaderLabels(['Tên bộ','Ý tưởng / nội dung','Số tập','Lịch chiếu riêng']);v.addWidget(t)
        t.setColumnWidth(0,220);t.setColumnWidth(1,420);t.setColumnWidth(2,100)
        for i in range(n):
            t.setItem(i,0,QTableWidgetItem(title if i==0 else ''))
            t.setItem(i,1,QTableWidgetItem(idea if i==0 else ''))
            spin=QSpinBox();spin.setRange(1,1000);spin.setValue(episodes);t.setCellWidget(i,2,spin)
            t.setItem(i,3,QTableWidgetItem(prepared['recipe_inputs'].get('lich_chieu','') if i==0 else ''))
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel);v.addWidget(buttons)
        result=[]
        def accept():
            try:
                rows=[{'title':t.item(i,0).text(),'idea':t.item(i,1).text(),'episodes':t.cellWidget(i,2).value(),
                       'schedule':t.item(i,3).text()} for i in range(n)]
                result[:]=normalized_rows(rows,n)
            except ValueError as ex:notice.setText(str(ex)+' — kiểm tra các bộ có tên/ý tưởng riêng và số tập hợp lệ.');return
            dlg.accept()
        buttons.accepted.connect(accept);buttons.rejected.connect(dlg.reject)
        return result if dlg.exec()==QDialog.DialogCode.Accepted else None
