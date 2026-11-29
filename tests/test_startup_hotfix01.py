import ast, importlib.util, subprocess,sys,os
from pathlib import Path
import pytest
ROOT=Path(__file__).resolve().parents[1]

def test_theme_button_built_inside_settings_content():
    tree=ast.parse((ROOT/'app/ui.py').read_text(encoding='utf-8'),feature_version=(3,12))
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='Studio')
    settings=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='make_settings')
    workspace=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='install_canvas_workspace')
    assert 'self.legacy_pages[9].layout()' not in ast.unparse(workspace)
    assert 'v.addWidget(self.theme_button)' in ast.unparse(settings)
    assert 'viewport.setWidget(w)' in ast.unparse(settings)
    assert 'apply_theme' in ast.unparse(workspace)

@pytest.mark.skipif(importlib.util.find_spec('PySide6') is None,reason='Real Qt not installed')
def test_real_startup_smoke_subprocess():
    result=subprocess.run([sys.executable,'-m','app.startup_smoke'],cwd=ROOT,env={**os.environ,'QT_QPA_PLATFORM':'offscreen'},capture_output=True,text=True,timeout=90)
    assert result.returncode==0,result.stdout+'\n'+result.stderr
    assert 'STARTUP GUI SMOKE OK' in result.stdout
