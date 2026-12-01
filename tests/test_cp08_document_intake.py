from pathlib import Path
import pytest
from app import hf16_fix01l_input as src,hf16_genres as genre

def test_ordered_multi_source(tmp_path):
    a=tmp_path/'Chương 10.txt';a.write_text('Đoàn tụ',encoding='utf-8')
    b=tmp_path/'Chương 2.md';b.write_text('Gặp gỡ',encoding='utf-8')
    text=src.read_documents([a,b])
    assert text.index('Gặp gỡ')<text.index('Đoàn tụ')
    assert 'SOURCE DOCUMENT 001: Chương 2.md' in text
    assert src.read_documents([a])=='Đoàn tụ'
    idea=genre.annotate(src.project_input('STORY',text),'DRAMA')
    assert 'SOURCE MODE: STORY' in idea
    assert genre.profile({'project':{'title':'Test','idea':idea,'style':'3D'}})['primary']=='DRAMA'

def test_reject_duplicates_and_total_not_truncate(tmp_path,monkeypatch):
    a=tmp_path/'A.txt';a.write_text('a'*80,encoding='utf-8')
    sub=tmp_path/'other';sub.mkdir()
    b=sub/'a.TXT';b.write_text('b',encoding='utf-8')
    with pytest.raises(ValueError,match='trùng'):src.read_documents([a,b])
    c=tmp_path/'B.txt';c.write_text('c'*80,encoding='utf-8')
    monkeypatch.setattr(src,'MAX_CHARS',100)
    with pytest.raises(ValueError,match='Tổng văn bản'):src.read_documents([a,c])
    with pytest.raises(ValueError):src.read_documents([])
