"""Opt-in native UI pilot. Reuse the real widgets and owners; no engine calls on install."""
import os


def enabled():
    return os.environ.get('HUNGPV_UI_HYBRID', '0') == '1'


def filter_projects(library, query):
    query = query.strip().casefold()
    for i in range(library.count()):
        item = library.item(i)
        item.setHidden(bool(query and query not in item.text().casefold()))
    selected = library.currentItem()
    if selected is not None and selected.isHidden():
        library.setCurrentRow(-1)


def configure_projects(shell):
    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QPushButton, QListWidget
    library = shell.library
    dashboard = shell.stack.widget(0).widget().layout()
    card = library.parentWidget()
    card_layout = card.layout()
    dashboard.removeWidget(card)
    dashboard.insertWidget(3, card)
    bar = QHBoxLayout()
    search = QLineEdit()
    search.setObjectName('hybridProjectSearch')
    search.setPlaceholderText('Tìm tất cả dự án theo tên...')
    bar.addWidget(search, 1)
    gallery = QPushButton('Gallery')
    listing = QPushButton('Danh sách')
    open_button = QPushButton('Mở dự án')
    open_button.setProperty('primary', True)
    open_button.setEnabled(False)
    for widget in (gallery, listing, open_button):
        bar.addWidget(widget)
    card_layout.insertLayout(1, bar)
    library.setMinimumHeight(280)
    shell.hybrid_project_search = search

    def set_view(grid):
        library.setViewMode(QListWidget.IconMode if grid else QListWidget.ListMode)
        library.setIconSize(QSize(180, 100) if grid else QSize(64, 40))
        library.setGridSize(QSize(220, 160) if grid else QSize())
        library.setMovement(QListWidget.Static)
        library.setResizeMode(QListWidget.Adjust)

    def update_selection():
        item = library.currentItem()
        open_button.setEnabled(item is not None and not item.isHidden())

    def apply_filter():
        filter_projects(library, search.text())
        update_selection()

    def open_selected():
        item = library.currentItem()
        if item is not None and not item.isHidden():
            shell.st.safe(lambda: shell.open_project(item))

    search.textChanged.connect(lambda *_: apply_filter())
    library.currentItemChanged.connect(lambda *_: update_selection())
    gallery.clicked.connect(lambda *_: set_view(True))
    listing.clicked.connect(lambda *_: set_view(False))
    open_button.clicked.connect(lambda *_: open_selected())
    shell.hybrid_filter_projects = apply_filter
    apply_filter()


def group_muse_widgets(layout, groups):
    """Move, not clone, existing group boxes. All field identities/signals survive."""
    from PySide6.QtWidgets import QTabWidget, QScrollArea
    if not all(layout.indexOf(widget) >= 0 for _, widget in groups):
        raise RuntimeError('Muse Center requires the original settings widgets')
    tabs = QTabWidget()
    tabs.setObjectName('hybridMuseCenter')
    tabs.setUsesScrollButtons(True)
    tabs.setMinimumHeight(480)
    for title, widget in groups:
        layout.removeWidget(widget)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(widget)
        tabs.addTab(scroll, title)
    layout.insertWidget(1, tabs)
    return tabs


def configure_settings(shell):
    from PySide6.QtWidgets import QPushButton
    st = shell.st
    viewport = st.legacy_pages[9]
    layout = viewport.widget().layout()
    tabs = group_muse_widgets(layout, (
        ('Muse · Danh sách / Import', st.muse_login_box),
        ('Proxy / Import / Test', st.muse_proxy_group),
        ('Muse2API Gateway', st.muse_setup),
        ('Kết nối / Quyền phiên', st.muse_connection_box),
    ))
    shell.hybrid_muse_tabs = tabs

    def open_center():
        if not shell.tabs.isTabEnabled(4):
            shell.go(4)
            return
        st.r8_settings.setCurrentIndex(0)
        shell.go(4)
        viewport.ensureWidgetVisible(tabs)

    shortcut = QPushButton('MUSE CENTER PRO · Tài khoản / Import / Proxy / Gateway')
    shortcut.setProperty('primary', True)
    shortcut.clicked.connect(lambda *_: st.safe(open_center))
    shell.stack.widget(4).widget().layout().insertWidget(3, shortcut)
    for table in (st.login_slots, st.proxy_accounts):
        table.setMinimumHeight(220)
        table.setMaximumHeight(340)


def configure_approval_bars(shell):
    from PySide6.QtWidgets import QHBoxLayout
    screenplay = shell.st.hf14_screenplay
    layout = screenplay.layout()
    old = layout.itemAt(layout.count() - 1).layout()
    if old is None or old.indexOf(screenplay.approve) < 0:
        raise RuntimeError('Screenplay approval layout changed')
    old.removeWidget(screenplay.approve)
    layout.insertWidget(3, screenplay.approve)
    screenplay.approve.setToolTip(
        'Chỉ duyệt proposal APPLIED đúng phiên bản và hash; chờ worker rảnh. '
        'Tool vẫn kiểm tra đầy đủ điều kiện khi bấm.'
    )
    ws = shell.st.r8
    layout = ws.master.layout()
    controls = (ws.approve_master, ws.regen, ws.approve_all, ws.regen_batch)
    source = ws.approve_master.parentWidget().layout()
    if not all(source.indexOf(widget) >= 0 for widget in controls):
        raise RuntimeError('Master approval layout changed')
    for widget in controls:
        source.removeWidget(widget)
    for index, pair in enumerate((controls[:2], controls[2:])):
        bar = QHBoxLayout()
        for widget in pair:
            bar.addWidget(widget)
        layout.insertLayout(4 + index, bar)
    ws.preview.setMinimumHeight(160)


def configure_source(creative):
    """Expose only the three inputs already implemented by the engine."""
    from PySide6.QtWidgets import QComboBox, QPushButton, QLabel, QFileDialog
    from .hf16_fix01l_input import read_document
    st = creative.st
    layout = creative.idea.parentWidget().layout()
    combo = QComboBox()
    combo.setObjectName('hybridSourceMode')
    for i in range(st.input_source.count()):
        combo.addItem(st.input_source.itemText(i), st.input_source.itemData(i))
    combo.setCurrentIndex(combo.findData('IDEA'))
    creative.hybrid_source = combo
    layout.insertWidget(2, combo)
    import_button = QPushButton('Nhập TXT / MD / DOCX / PDF văn bản')

    def load():
        path, _ = QFileDialog.getOpenFileName(
            creative, 'Chọn tài liệu', '', 'Documents (*.txt *.md *.docx *.pdf)')
        if path:
            creative.idea.setPlainText(read_document(path))

    import_button.clicked.connect(lambda *_: st.safe(load))
    layout.insertWidget(3, import_button)
    pending = QLabel('VIDEO / truyện dài phân đoạn / bảo toàn kịch bản CP08: chưa có contract production đã nghiệm thu.')
    pending.setWordWrap(True)
    pending.setObjectName('hf13Muted')
    layout.insertWidget(4, pending)


def install(shell):
    configure_projects(shell)
    configure_settings(shell)
    configure_approval_bars(shell)
    configure_source(shell.creative)


def _preview_value(value):
    return ' '.join(str(value).split())[:160]


def login_import_preview(rows, existing_labels):
    """Local confirmation only; never serialize credentials or the raw CSV."""
    existing = {str(x).strip().casefold() for x in existing_labels}
    lines = ['\n\nXEM TRƯỚC · slot mới (không ghi đè):']
    for name, server, _username, _secret in rows:
        collision = ' · trùng tên hiển thị hiện có' if name.strip().casefold() in existing else ''
        lines.append(_preview_value(name) + ' → ' + _preview_value(server) + collision)
    return '\n'.join(lines)


def proxy_import_preview(rows):
    lines = ['\n\nXEM TRƯỚC · gán theo đúng Account ID:']
    for aid, proxy in rows:
        lines.append(_preview_value(aid) + ' → ' + _preview_value(proxy['server']))
    return '\n'.join(lines)
