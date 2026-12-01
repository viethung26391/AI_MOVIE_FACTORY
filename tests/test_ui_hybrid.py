"""Native Hybrid presentation contracts. No provider calls, no production DB."""
from types import SimpleNamespace
import pytest
from app import ui_hybrid as ui


def test_opt_in(monkeypatch):
    monkeypatch.delenv('HUNGPV_UI_HYBRID', raising=False)
    assert not ui.enabled()
    monkeypatch.setenv('HUNGPV_UI_HYBRID', '1')
    assert ui.enabled()
    monkeypatch.setenv('HUNGPV_UI_HYBRID', '0')
    assert not ui.enabled()


def test_preview_redacts_credentials():
    text = ui.login_import_preview(
        [('Muse 01', 'http://demo.invalid:8080', 'secret-user', 'secret-password')],
        ['muse 01'])
    assert 'Muse 01' in text and 'demo.invalid' in text and 'trùng tên' in text
    assert 'secret-user' not in text and 'secret-password' not in text
    text = ui.proxy_import_preview([
        ('A01', {'server': 'socks5://demo.invalid:1080', 'username': 'secret-user',
                 'password': 'secret-password'})])
    assert 'A01' in text and 'demo.invalid' in text
    assert 'secret-user' not in text and 'secret-password' not in text


def test_filter_all_projects():
    class Item:
        def __init__(self, name):
            self.name = name
            self.hidden = False
        def text(self): return self.name
        def setHidden(self, hidden): self.hidden = hidden
        def isHidden(self): return self.hidden

    class Library:
        def __init__(self):
            self.items = [Item('Chú chim'), Item('Series A'), Item('Series B')]
            self.row = 0
        def count(self): return len(self.items)
        def item(self, i): return self.items[i]
        def currentItem(self): return self.item(self.row) if self.row >= 0 else None
        def setCurrentRow(self, row): self.row = row

    library = Library()
    ui.filter_projects(library, 'SERIES')
    assert [x.hidden for x in library.items] == [True, False, False]
    assert library.row == -1
    ui.filter_projects(library, '')
    assert not any(x.hidden for x in library.items)


@pytest.fixture
def qt(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    monkeypatch.setenv('HUNGPV_DISABLE_AUTO_GATEWAYS', '1')
    pytest.importorskip('PySide6')
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_muse_group_preserves_live_button_objects(qt):
    from PySide6.QtWidgets import QWidget, QVBoxLayout, QGroupBox, QPushButton
    root = QWidget()
    layout = QVBoxLayout(root)
    layout.addWidget(QWidget())
    groups = []
    calls = []
    buttons = []
    for index, name in enumerate(('Slots', 'Proxy', 'Gateway', 'Connection')):
        group = QGroupBox(name)
        inside = QVBoxLayout(group)
        button = QPushButton(name)
        button.clicked.connect(lambda _, i=index: calls.append(i))
        inside.addWidget(button)
        layout.addWidget(group)
        groups.append((name, group))
        buttons.append(button)
    tabs = ui.group_muse_widgets(layout, groups)
    try:
        assert tabs.count() == 4
        for index, (_, group) in enumerate(groups):
            assert tabs.widget(index).widget() is group
            assert buttons[index].parentWidget() is group
            buttons[index].click()
        assert calls == [0, 1, 2, 3]
    finally:
        root.close()


def test_approval_relayout_preserves_signals_and_disabled_state(qt):
    from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QSplitter
    screenplay = QWidget()
    v = QVBoxLayout(screenplay)
    for _ in range(6): v.addWidget(QLabel('test'))
    bottom = QHBoxLayout()
    approve = QPushButton('Approve')
    screenplay.approve = approve
    approve.setEnabled(False)
    bottom.addWidget(approve)
    v.addLayout(bottom)
    master = QWidget()
    mv = QVBoxLayout(master)
    for _ in range(4): mv.addWidget(QLabel('test'))
    split = QSplitter()
    left, right = QWidget(), QWidget()
    split.addWidget(left)
    split.addWidget(right)
    mv.addWidget(split)
    rv = QVBoxLayout(right)
    preview = QLabel('Preview')
    rv.addWidget(preview)
    controls = [QPushButton(str(i)) for i in range(4)]
    calls = []
    for i, button in enumerate(controls):
        rv.addWidget(button)
        button.clicked.connect(lambda _, n=i: calls.append(n))
    ws = SimpleNamespace(master=master, preview=preview, approve_master=controls[0],
                         regen=controls[1], approve_all=controls[2], regen_batch=controls[3])
    shell = SimpleNamespace(st=SimpleNamespace(hf14_screenplay=screenplay, r8=ws))
    try:
        ui.configure_approval_bars(shell)
        assert v.indexOf(approve) == 3 and not approve.isEnabled()
        for button in controls:
            assert button.parentWidget() is master
            button.click()
        assert calls == [0, 1, 2, 3]
    finally:
        screenplay.close()
        master.close()
