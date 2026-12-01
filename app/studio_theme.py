"""Consistent visual language for native workspace and retained technical pages."""
from PySide6.QtGui import QPalette,QColor,QFont
from .ui_hybrid import enabled as hybrid_enabled

def apply_theme(window,mode='dark'):
    dark=mode!='light';window.setProperty('studioTheme','dark' if dark else 'light')
    bg,panel,field,text,muted,border,accent,hover,selection=('#151b27','#202938','#111925','#e8eef8','#a0b0c8','#364458','#785ad2','#34445c','#3c3265') if dark else ('#f0f3f8','#ffffff','#f8fafc','#1e293b','#52627a','#cbd5e1','#6243c3','#e2e8f0','#ddd6fe')
    hybrid=hybrid_enabled()
    if hybrid:
        bg,panel,field,text,muted,border,accent,hover,selection=('#0e131d','#151c29','#0b1019','#e6ebf3','#a6b2c5','#2a3548','#6a55e0','#1f2838','#2d2a5c') if dark else ('#eef1f6','#ffffff','#ffffff','#172033','#46546b','#d3dae5','#6243c3','#e7ebf2','#ddd6fe')
    p=QPalette();
    for role,color in [(QPalette.Window,bg),(QPalette.WindowText,text),(QPalette.Base,field),(QPalette.AlternateBase,panel),(QPalette.Text,text),(QPalette.Button,panel),(QPalette.ButtonText,text),(QPalette.Highlight,selection),(QPalette.HighlightedText,text),(QPalette.ToolTipBase,panel),(QPalette.ToolTipText,text)]:p.setColor(role,QColor(color))
    window.setPalette(p);window.setFont(QFont('Segoe UI',10 if hybrid else 11))
    window.setStyleSheet(f'''
    QMainWindow, QWidget {{ background-color:{bg};color:{text}; }}
    QLabel {{ background:transparent; }} QLabel#workspaceTitle {{ font-size:18px;font-weight:600;color:{text}; }}
    QLabel#mediaPreview {{ background:#111925;color:#a9b9d1;border:1px solid {border};border-radius:8px; }}
    QPushButton {{ background:{panel};border:1px solid {border};border-radius:6px;padding:7px 12px;font-weight:500; }}
    QPushButton:hover {{ background:{hover}; }} QPushButton:pressed {{ background:{selection}; }}
    QPushButton[primary="true"] {{ background:{accent};color:white;border-color:{accent};font-weight:600; }}
    QPushButton:disabled {{ color:{muted};background:{bg};border-color:{border}; }}
    QLineEdit,QComboBox,QSpinBox,QPlainTextEdit,QTextEdit,QListWidget,QTableWidget {{ background:{field};color:{text};border:1px solid {border};border-radius:6px;padding:5px;selection-background-color:{selection};selection-color:{text}; }}
    QComboBox QAbstractItemView {{ background:{panel};color:{text};selection-background-color:{selection}; }}
    QTabWidget::pane {{ border:1px solid {border};border-radius:6px; }}
    QTabBar::tab {{ background:{panel};color:{muted};padding:9px 18px;margin-right:3px;border-top-left-radius:6px;border-top-right-radius:6px; }}
    QTabBar::tab:selected {{ color:{text};background:{selection};border-bottom:2px solid {accent}; }}
    QHeaderView::section {{ background:{panel};color:{muted};border:0;border-bottom:1px solid {border};padding:7px; }}
    QTableWidget {{ gridline-color:{border};alternate-background-color:{panel}; }}
    QListWidget::item {{ border:1px solid {border};border-radius:7px;padding:5px; }} QListWidget::item:selected {{ background:{selection};border:1px solid {accent}; }}
    QGroupBox {{ border:1px solid {border};border-radius:6px;margin-top:13px;padding-top:6px; }} QGroupBox::title {{ subcontrol-origin:margin;left:10px;padding:0 4px; }}
    QProgressBar {{ border:1px solid {border};border-radius:5px;background:{field};text-align:center;color:{text}; }} QProgressBar::chunk {{ background:{accent};border-radius:4px; }}
    QSplitter::handle {{ background:{border};width:3px;height:3px; }}
    QMenu {{ background:{panel};border:1px solid {border}; }} QMenu::item:selected {{ background:{selection}; }}
    QFrame#hf13Panel {{ background:{panel}; border:1px solid {border}; border-radius:12px; }}
    QFrame#hf13Nav {{ background:{field}; border:1px solid {border}; border-radius:10px; }}
    QLabel#hf13Title {{ font-size:24px;font-weight:700; }}
    QLabel#hf13Section {{ font-size:15px;font-weight:600; }}
    QLabel#hf13Metric {{ font-size:34px;font-weight:700; }}
    QLabel#hf13Muted {{ color:{muted}; }}
    QPushButton#hf13NavButton {{ text-align:left;padding:10px 12px; }}
    QPushButton:checked {{ background:{selection};border-color:{accent}; }}
    QToolTip {{ background:{panel};color:{text};border:1px solid {border}; }}
    ''' + (f'''
    QFrame#hf13Panel {{ border-radius:8px; }}
    QFrame#hf13Nav {{ border-radius:8px; }}
    QPushButton#hf13NavButton {{ padding:7px 9px; }}
    QLabel#hf13Title {{ font-size:20px; }}
    QLabel#hf13Metric {{ font-size:28px; }}
    QPushButton:focus,QLineEdit:focus,QComboBox:focus {{ border:1px solid {accent}; }}
    QTableWidget::item {{ padding:3px; }}
    ''' if hybrid else ''))
