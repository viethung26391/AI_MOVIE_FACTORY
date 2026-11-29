import ast,threading,time
from pathlib import Path
from PIL import Image
from app import asset_reuse,native
from app.canvas_runtime import CanvasRuntime,image_key,decode_thumbnail
from test_asset_reuse_hf01 import import_first,approved


def test_background_scan_keeps_ui_writer_and_backup(tmp_path):
    db,pid,_=import_first(tmp_path);s=native.rows(db,pid)[1];f,aid=approved(db,pid,s,tmp_path)
    rt=CanvasRuntime(db.path)
    try:
        assert rt.request_reuse(pid,1,now=100)
        assert not rt.request_reuse(pid,2,now=101)
        result=rt.scan.result(timeout=8)
        assert result[0] and not native.get_slot(db,pid,s['slot_id'])['selected_asset_id']
        target,links=rt.take_reuse();assert target==pid
        assert asset_reuse.commit_links(db,pid,links)==[s['slot_id']]
        assert native.resolve(db,pid,s['slot_id'])['asset_id']==aid
        assert not db.many('SELECT * FROM muse_jobs')
        assert not rt.request_reuse(pid,1,now=105)
        assert rt.request_reuse(pid,2,now=105)
        rt.scan.result(timeout=8);assert rt.take_reuse()[1]==[]
    finally:rt.close();db.close()


def test_prepared_stale_job_or_bytes_cannot_commit(tmp_path):
    db,pid,_=import_first(tmp_path);s=native.rows(db,pid)[1];f,aid=approved(db,pid,s,tmp_path)
    links,_=asset_reuse.scan_background(db.path,pid);assert links
    j=db.save_job(pid,s['slot_id'],'AUTO_POOL','image');db.update_job(j,'UNKNOWN')
    assert not asset_reuse.commit_links(db,pid,links)
    db.update_job(j,'failed');links,_=asset_reuse.scan_background(db.path,pid);assert links
    f.write_bytes(b'not image');assert not asset_reuse.commit_links(db,pid,links)
    assert not native.get_slot(db,pid,s['slot_id'])['selected_asset_id'];db.close()


def test_failed_verification_cache_rechecks_changed_image(tmp_path,monkeypatch):
    db,pid,_=import_first(tmp_path);s=native.rows(db,pid)[1];f,_=approved(db,pid,s,tmp_path);original=f.read_bytes();f.write_bytes(b'bad')
    count=[];orig=asset_reuse.reviewed_master
    def track(*a,**k):count.append(1);return orig(*a,**k)
    monkeypatch.setattr(asset_reuse,'reviewed_master',track)
    links,failed=asset_reuse.scan_background(db.path,pid);assert not links and failed and len(count)==1
    links,failed=asset_reuse.scan_background(db.path,pid,failed);assert not links and len(count)==1
    f.write_bytes(original);links,_=asset_reuse.scan_background(db.path,pid,failed);assert links and len(count)==2;db.close()


def test_async_thumbnail_bounded_and_no_qt_objects(tmp_path):
    p=tmp_path/'a.png';Image.new('RGB',(1200,2000),'blue').save(p);key=image_key(str(p));blob=decode_thumbnail(key)
    import io
    with Image.open(io.BytesIO(blob)) as im:assert im.width<=600 and im.height<=450
    rt=CanvasRuntime(tmp_path/'unused.db')
    try:
        for _ in range(30):rt.request_image(key)
        assert len(rt.pending)==1;rt.pending[key].result(timeout=5);assert rt.take_images()[0][1]
        f=tmp_path/'invalid.png';f.write_bytes(b'invalid');assert decode_thumbnail(image_key(str(f))) is None
        p.write_bytes(b'changed');assert decode_thumbnail(key) is None
    finally:rt.close()


def test_canvas_refresh_never_calls_sync_and_node_events_deferred():
    root=Path(__file__).resolve().parents[1];tree=ast.parse((root/'app/canvas_ui.py').read_text(encoding='utf-8'))
    for node in ast.walk(tree):
        assert not (isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute) and isinstance(node.func.value,ast.Name) and node.func.value.id=='asset_reuse' and node.func.attr=='sync')
    canvas=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='Canvas');node=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='Node')
    assert node.bases[0].id=='QGraphicsPixmapItem'
    names={n.name for n in node.body if isinstance(n,ast.FunctionDef)}
    assert names=={'__init__','redraw'}
    select=next(n for n in canvas.body if isinstance(n,ast.FunctionDef) and n.name=='selection')
    assert not any(isinstance(n,ast.Attribute) and n.attr in ('show_data','activate','refresh','submit_action') for n in ast.walk(select))

import importlib.util,os,sys,subprocess,pytest
@pytest.mark.skipif(importlib.util.find_spec('PySide6') is None,reason='Real Qt not installed')
def test_hf02_qt_stress():
    root=Path(__file__).resolve().parents[1]
    r=subprocess.run([sys.executable,'-m','app.canvas_hf02_smoke'],cwd=root,env={**os.environ,'QT_QPA_PLATFORM':'offscreen'},capture_output=True,text=True,timeout=120)
    assert r.returncode==0,r.stdout+'\n'+r.stderr
    assert 'CANVAS HF02 GUI STRESS OK' in r.stdout
