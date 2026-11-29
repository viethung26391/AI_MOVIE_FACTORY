"""Real Qt paint/zoom/gallery regression on a TEMP database. No Muse calls."""
import os
import pytest
pytest.importorskip('PySide6.QtWidgets')

def test_canvas2_render_zoom_gallery(tmp_path,monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QImage,QPainter,QColor
    from PySide6.QtCore import Qt,QRectF
    from PIL import Image
    from app import ui
    from app.canvas_ui import Node,W,H
    app=QApplication.instance() or QApplication([])
    monkeypatch.setattr(ui,'APP_HOME',tmp_path);st=ui.Studio(legacy_workspace=True);st.resize(1500,900);st.show();app.processEvents()
    try:
        pid=st.store.create_project('Test Canvas','Ý tưởng');eid=st.store.add_environment(pid,'Sân trước nhà','Bối cảnh');cid=st.store.add_character(pid,'Bé An','Nhân vật');sid=st.store.add_scene(pid,'S01E01','Cảnh 1','Nội dung',10,[cid],eid);st.store.add_shot(pid,sid,'Prompt',10,[cid],eid)
        f=tmp_path/'a.webp';Image.new('RGB',(200,150),'#e95d25').save(f);aid=st.store.register_media_asset(pid,'environment',eid,f)
        st.refresh_projects(pid);st.tabs.setCurrentIndex(1);st.workspace_groups[1].setCurrentIndex(0);app.processEvents();cv=st.canvas
        assert eid in cv.items and cv.sc==sid
        n=cv.items[eid]
        from PySide6.QtTest import QTest
        cv.view.centerOn(n)
        for _ in range(60):
            if n.pix is not None:break
            cv.background_tick();QTest.qWait(50)
        assert isinstance(n,Node) and n.pix is not None
        # Render the actual QGraphicsScene node to a pixel buffer: check title and image are painted.
        image=QImage(W+4,H+4,QImage.Format_RGB32);image.fill(QColor('#000000'));paint=QPainter(image);cv.scene.render(paint,QRectF(0,0,W+4,H+4),n.sceneBoundingRect());paint.end()
        assert any(image.pixelColor(x,y).red()>180 and image.pixelColor(x,y).green()>180 and image.pixelColor(x,y).blue()>180 for x in range(12,W-12) for y in range(25,50))
        assert any(image.pixelColor(x,y).red()>180 and image.pixelColor(x,y).green()<140 for x in range(30,W-30,4) for y in range(65,175,4))
        cv.view.scale(12,12);cv.fit();z=cv.view.transform().m11();assert .1<=z<=3;cv.view.zoom_by(1/1.15);assert cv.view.transform().m11()<=z;cv.view.zoom_by(1.15);assert cv.view.transform().m11()>=.1
        n.setSelected(True);QTest.qWait(100);assert cv.selected['id']==eid;before=cv.assets.currentData();cv.refresh(True);assert cv.selected['id']==eid and cv.assets.currentData()==before
        st.open_legacy(3);tbl,_,_,master=st.masters['environments'];tbl.selectRow(0);app.processEvents();assert st.galleries['environments']['list'].currentItem().data(Qt.UserRole)['asset_id']==aid
        st.refresh_masters();assert st.galleries['environments']['list'].currentItem().data(Qt.UserRole)['asset_id']==aid
        assert master.text()==''
        monkeypatch.setattr(st,'confirm',lambda _:True);monkeypatch.setattr(st,'error',lambda msg:pytest.fail(str(msg)))
        # Invoke exactly the legacy approve button that failed on the real machine.
        from PySide6.QtWidgets import QPushButton
        btn=next(x for x in st.legacy_pages[3].findChildren(QPushButton) if x.text()=='DUYỆT MASTER ĐÃ CHỌN');btn.click();app.processEvents()
        assert st.store.environments(pid)[0]['status']=='APPROVED'
        st.tabs.setCurrentIndex(1);st.workspace_groups[1].setCurrentIndex(0);cv.mode.setCurrentIndex(1);assert cv.list.count()==1;cv.mode.setCurrentIndex(2);assert cv.list.count()>=1;cv.mode.setCurrentIndex(0)
        if os.environ.get('HUNGPV_CANVAS_TEST_SCREENSHOT'):st.grab().save(os.environ['HUNGPV_CANVAS_TEST_SCREENSHOT'])
    finally:st.close();app.processEvents()
