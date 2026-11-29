import pytest
pytest.importorskip('PySide6.QtWidgets')

def test_canvas_workspace(tmp_path,monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    from PySide6.QtWidgets import QApplication
    from app import ui
    app=QApplication.instance() or QApplication([])
    monkeypatch.setattr(ui,'APP_HOME',tmp_path)
    st=ui.Studio(legacy_workspace=True);st.show();app.processEvents();assert st.tabs.count()==4
    pid=st.store.create_project('Canvas','Idea');st.refresh_projects(pid)
    st.tabs.setCurrentIndex(1);st.workspace_groups[1].setCurrentIndex(0);app.processEvents()
    assert 'movie' in st.canvas.items
    for i in range(10):st.open_legacy(i)
    st.tabs.setCurrentIndex(1);st.workspace_groups[1].setCurrentIndex(0)
    st.canvas.items['movie'].setPos(10,20);st.canvas.save_positions()
    assert st.canvas.posfile().is_file();st.close()
