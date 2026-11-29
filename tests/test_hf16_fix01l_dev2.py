from pathlib import Path
from types import SimpleNamespace
import shutil,subprocess,zipfile
import pytest
from app import hf15_render as fr,hf16_fix01j as j,hf16_fix01l_input as inp
from app.media import file_sha256

def test_input_text_docx(tmp_path):
    f=tmp_path/'test.md';f.write_text('Một câu chuyện Việt Nam',encoding='utf-8');assert inp.read_document(f)=='Một câu chuyện Việt Nam'
    d=tmp_path/'test.docx'
    with zipfile.ZipFile(d,'w') as z:z.writestr('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Thoại gốc</w:t></w:r></w:p></w:body></w:document>')
    assert inp.read_document(d)=='Thoại gốc';assert inp.project_input('SCRIPT',inp.read_document(d)).endswith('Thoại gốc')
    with pytest.raises(ValueError):inp.project_input('VIDEO','sample')

@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),reason='FFmpeg required')
def test_render_81_intervals(tmp_path,monkeypatch):
    # Actual 81 segments; small frame sizes to exercise batch code without a large fixture.
    src=tmp_path/'src.mp4';subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=64x64:rate=25','-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','4','-c:v','libx264','-threads','1','-c:a','aac',str(src)],check=True)
    sha=file_sha256(src);row={'shot_id':'S','sha256':sha,'duration_ms':4000,'path':str(src),'scene_id':'C','uncertain_audio':False,'locked_dialogue':[],'aligned_dialogue':[]}
    inv={'schema':'HF12_EDIT_V1','project_id':'P','episode':'E','revision':1,'target_ms':3240,'aspect':'1:1','subtitles':'NONE','shots':[row]}
    plan={k:inv[k] for k in ('schema','project_id','episode','revision')}|{'clips':[{'shot_id':'S','sha256':sha,'in_ms':i*40,'out_ms':(i+1)*40,'reason':'synthetic one-frame test'} for i in range(81)]}
    assert j.validate_edit(inv,plan)[2]==3240
    # Seam extraction is independent, exercised by existing regression tests. Avoid 162 extra decodes here.
    monkeypatch.setattr('app.hf16_dynamic.cut_evidence',lambda *a:{'status':'TEST_NOT_RUN'})
    rec=fr.render(SimpleNamespace(path=tmp_path/'studio.db'),inv,plan,mode='RANGE')
    assert rec['frame_qc']['actual_frames']==81 and rec['frame_qc']['render_parts']>=5
    assert rec['frame_qc']['audio_samples_before_encoding']==155520
    assert abs(rec['duration_ms']-3240)<=50 and file_sha256(src)==sha

def test_segment_review_offsets_and_uncertainty(tmp_path,monkeypatch):
    import json
    from app import hf16_fix01l_final as f
    src=tmp_path/'film.mp4';src.write_bytes(b'fixture');att={'sha256':file_sha256(src),'duration_ms':11000,'path':str(src)}
    chunks=[]
    for i,(a,b) in enumerate([(0,6000),(5000,11000)]):
        path=tmp_path/f'chunk{i}.mp4';path.write_bytes(str(i).encode());chunks.append({'file':path.name,'sha256':file_sha256(path),'start_ms':a,'end_ms':b,'actual_duration_ms':6000})
    monkeypatch.setattr(f,'proxy_set',lambda *a:(tmp_path,{'chunks':chunks}))
    class Muse:
        def run(self,path,prompt,*args):
            c=json.loads(prompt.splitlines()[-1]);return json.dumps({'sha256':c['attachment_sha256'],'status':'PASS','issues':[{'start_ms':500,'end_ms':1000,'observation':'fixture'}]}),[]
    result=f.segmented_review(att,Muse(),tmp_path)
    assert result['status']=='UNCERTAIN' and result['issues'][1]['start_ms']==5500 and len(result['segments'])==2

def test_unavailable_qc_is_note_not_verified(tmp_path,monkeypatch):
    from app import hf16_fix01k_p1 as p
    from test_hf16_fix01k_p1 import data
    store,sh,line,report,att=data(tmp_path)
    monkeypatch.setattr(j,'attachment',lambda *a:att);monkeypatch.setattr(j,'approved_lines',lambda *a:[line])
    r=p.unavailable_review(store,'P',sh,report,j.DEFAULT,'timeout')
    assert r['fix01k_p1']['decision']=='PASS_WITH_NOTE' and r['fix01k_p1']['video_check']=='UNCERTAIN'
    assert r['fix01k_p1']['aligned_dialogue'][0]['start_ms']==1000
    with pytest.raises(ValueError,match='identity mismatch'):p.unavailable_review(store,'P',sh,dict(report,media_hash='wrong'),j.DEFAULT,'timeout')

def test_filter_file_option_modern_and_legacy(monkeypatch,tmp_path):
    binary=tmp_path/'ffmpeg';binary.write_bytes(b'fixture');calls=[]
    def run(args,**kw):
        opt=next(a for a in args if a in ('-/filter_complex','-filter_complex_script'))
        calls.append(opt)
        assert Path(args[args.index(opt)+1]).read_text()=='[0:v]null[v]'
        return SimpleNamespace(returncode=0,stderr=b'')
    monkeypatch.setattr(fr.subprocess,'run',run)
    fr._probe_filter_file_option.cache_clear()
    try:
        assert fr.filter_file_option(binary)=='-/filter_complex'
        assert fr.filter_file_option(binary)=='-/filter_complex'
        assert calls==['-/filter_complex']
        def old(args,**kw):
            if '-/filter_complex' in args:return SimpleNamespace(returncode=1,stderr=b"Unrecognized option '/filter_complex'.")
            return SimpleNamespace(returncode=0,stderr=b'')
        monkeypatch.setattr(fr.subprocess,'run',old);fr._probe_filter_file_option.cache_clear()
        assert fr.filter_file_option(binary)=='-filter_complex_script'
        def broken(args,**kw):return SimpleNamespace(returncode=1,stderr=b'No such filter: null')
        monkeypatch.setattr(fr.subprocess,'run',broken);fr._probe_filter_file_option.cache_clear()
        with pytest.raises(fr.pp.MediaError,match='capability check failed'):fr.filter_file_option(binary)
    finally:fr._probe_filter_file_option.cache_clear()
