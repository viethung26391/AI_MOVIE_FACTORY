import os,sys,subprocess,importlib.util
from pathlib import Path
import pytest
@pytest.mark.skipif(importlib.util.find_spec('PySide6') is None,reason='Real Qt not installed')
def test_r8_workspace_smoke():
    root=Path(__file__).resolve().parents[1]
    p=subprocess.run([sys.executable,'-m','app.r8_gui_smoke'],cwd=root,env={**os.environ,'QT_QPA_PLATFORM':'offscreen'},capture_output=True,text=True,timeout=120)
    assert p.returncode==0,p.stdout+'\n'+p.stderr
    assert 'R8 HF14 GUI SMOKE OK' in p.stdout
