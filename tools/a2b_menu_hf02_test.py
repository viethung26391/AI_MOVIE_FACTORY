from test_native import n,C,T,snap,Clock
from types import SimpleNamespace
import pytest

class Page:
    def __init__(self):self.calls=[]
    def send(self,method,params):self.calls.append((method,params))

def test_real_click_sequence():
    p=Page();n.mouse_click(SimpleNamespace(page=p),{'x':20,'y':30})
    assert [r[1]['type'] for r in p.calls]==['mouseMoved','mousePressed','mouseReleased']
    assert p.calls[1][1]['buttons']==1 and p.calls[2][1]['buttons']==0

def test_delayed_menu(monkeypatch):
    c=Clock();rows=iter([snap(action='NONE',menu_count=0,target_count=0),snap(action='NONE',menu_count=1,target_count=0),snap(action='DOWNLOAD_READY',menu_count=1,target_count=1,rect={'x':40,'y':50})])
    monkeypatch.setattr(n,'snapshot',lambda *a:next(rows))
    assert n.wait_action(None,C,T,'download','DOWNLOAD_READY',clock=c.now,sleep=c.sleep)=={'x':40,'y':50}
    assert c.t==.5

@pytest.mark.parametrize('action,row,error',[('open',snap(menu_count=1),'PREEXISTING'),('download',snap(menu_count=1,target_count=2),'AMBIGUOUS'),('download',snap(bound=False),'TURN_CHANGED'),('download',snap(texts=["I can't help with this request"]),'REFUSAL')])
def test_unsafe_menu(monkeypatch,action,row,error):
    c=Clock();monkeypatch.setattr(n,'snapshot',lambda *a:row)
    with pytest.raises(ValueError,match=error):n.wait_action(None,C,T,action,'DOWNLOAD_READY',clock=c.now,sleep=c.sleep)

def test_timeout_never_clicks(monkeypatch):
    c=Clock();monkeypatch.setattr(n,'snapshot',lambda *a:snap(menu_count=0,target_count=0))
    with pytest.raises(ValueError,match='DOWNLOAD_MENU_NOT_FOUND'):n.wait_action(None,C,T,'download','DOWNLOAD_READY',timeout=1,clock=c.now,sleep=c.sleep)
