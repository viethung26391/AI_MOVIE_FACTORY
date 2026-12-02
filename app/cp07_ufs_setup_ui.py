"""Skill First controls in the actual create-project form."""
from PySide6.QtWidgets import QWidget,QFormLayout,QComboBox,QLineEdit,QPushButton,QFileDialog
from . import cp07_ufs_setup as setup, film_skill_recipe as r


class SkillFirst(QWidget):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.raw=None;self.data=None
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
        self.recipe.currentIndexChanged.connect(self.refresh)
        self.group.currentIndexChanged.connect(self.refresh_choices)
        self.browse.clicked.connect(self.pick)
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
        self.refresh_choices()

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
        return setup.prepare(home,self.raw,key,inputs)
