import hashlib,json,shutil,subprocess,zipfile
from pathlib import Path
import pytest
from app.hf16_adaptive import timing,thresholds
from app.hf16_skill_pro import capsule
from app.hf16_cinema_qc import inspect
from app.media import file_sha256

def test_actual_dialogue_estimate():
 r=timing(19,2.5,100,7300);assert r['status']=='PASS' and r['overflow_ms']==400 and r['overflow_percent']==5.4795
@pytest.mark.parametrize('n,state',[(110,'PASS'),(111,'WARNING'),(120,'WARNING'),(121,'REVIEW_REQUIRED'),(130,'REVIEW_REQUIRED'),(131,'FAIL')])
def test_thresholds(n,state):assert timing(n,100,0,1000)['status']==state

def test_custom_threshold():
 assert timing(111,100,0,1000,[5,10,15])['status']=='REVIEW_REQUIRED'
 with pytest.raises(ValueError):thresholds([10,9,30])

def test_skill_content():
 c=capsule('SCREENPLAY');assert {'KIT_TASK_TEMPLATE','KIT_RULE_CARDS'}<={x['id'] for x in c['references']}
 for x in c['references']:assert hashlib.sha256(x['text'].encode()).hexdigest()==x['text_sha256']
 assert 'KIT_MUSE_PLAYBOOK' in {x['id'] for x in capsule('SHOT_DIRECTION')['references']}
 assert not capsule('RESEARCH_PLAN')['references']

def test_v84_archive():
 root=Path(__file__).resolve().parents[1];a=root/'workflows/GPT2API_V84.zip';assert a.read_bytes()==(root/'gateway_gpt2api/workflow_v84.zip').read_bytes()
 with zipfile.ZipFile(a) as z:
  assert b'8.4' in z.read('PACK_MANIFEST.json')
  for l in z.read('SHA256SUMS.txt').decode().splitlines():
   h,n=l.split(None,1);assert hashlib.sha256(z.read(n)).hexdigest()==h

@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),reason='FFmpeg required')
def test_actual_media_qc_no_false_approval(tmp_path):
 f=tmp_path/'sample.mp4';subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=black:s=160x120:r=25:d=1','-c:v','mpeg4','-y',str(f)],check=True,timeout=30)
 sh={'id':'S1','media_path':str(f),'media_hash':file_sha256(f),'prompt':'test','production_json':'{}'}
 r,out=inspect(sh,tmp_path/'qc');assert r['decode']=='PASS' and r['status']=='REVIEW_REQUIRED' and len(r['frames'])>=2
 assert (out/'report.json').is_file()
 sh['production_json']=json.dumps({'dialogue_lock':[{'text':'Hello'}]});r,_=inspect(sh,tmp_path/'qc');assert r['status']=='REGENERATE' and 'LOCKED_DIALOGUE_NO_AUDIO_STREAM' in r['flags']
 sh['media_hash']='x'
 with pytest.raises(Exception,match='MEDIA_HASH_CHANGED'):inspect(sh,tmp_path/'qc')
