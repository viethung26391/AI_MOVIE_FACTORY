import importlib.util,os,sys,subprocess
from pathlib import Path
import pytest
@pytest.mark.skipif(importlib.util.find_spec('PySide6') is None,reason='Real Qt not installed')
def test_canvas3_click_smoke():
    root=Path(__file__).resolve().parents[1]
    r=subprocess.run([sys.executable,'-m','app.canvas3_smoke'],cwd=root,env={**os.environ,'QT_QPA_PLATFORM':'offscreen'},capture_output=True,text=True,timeout=90)
    assert r.returncode==0,r.stdout+'\n'+r.stderr
    assert 'CANVAS HF04 INSPECTOR GUI SMOKE OK' in r.stdout
