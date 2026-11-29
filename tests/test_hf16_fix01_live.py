import time,threading
from app.hf16_live import job_rows,Poller

def test_rows_show_running_screenplay_and_model():
 snap={'accounts':[{'id':'a','label':'GPT 01'}],'jobs':[{'id':'old','kind':'MOVIE_DRAFT','project':'P','model':'m','state':'FAILED','error':'STREAM_TOO_LARGE'},{'id':'new','kind':'MOVIE_DRAFT','task':'SCREENPLAY','project':'P','account':'a','model':'gpt-6.2-sol','effort':'high','state':'RUNNING'},{'id':'new','kind':'MOVIE_DRAFT'}]};rows=job_rows(snap,[{'id':'P','title':'The Body Files'}]);assert len(rows)==2;assert rows[0]==('The Body Files','GPT · Biên kịch','GPT 01 · gpt-6.2-sol / high','RUNNING','new');assert 'STREAM_TOO_LARGE' in rows[1][3]
def test_rows_other_project_and_tasks():
 rows=job_rows({'jobs':[{'id':'1','project':'other','task':'DIRECTION_FIX','state':'QUEUED'},{'id':'2','task':'EDIT_DECISION','state':'COMPLETED'}]},[]);assert rows[0][0]=='other';assert rows[0][1]=='GPT · Sửa chỉ đạo';assert rows[1][1]=='GPT · Cắt dựng'
def wait(p,fetch):
 deadline=time.monotonic()+2
 while p.busy and time.monotonic()<deadline:p.tick(fetch);time.sleep(.01)
 assert not p.busy
def test_poll_retains_old_snapshot_on_failure():
 now=[10];p=Poller(clock=lambda:now[0]);fetch=lambda:{'jobs':[{'id':'a'}]};p.tick(fetch);wait(p,fetch);assert not p.stale;assert p.snapshot['jobs'][0]['id']=='a';now[0]+=6
 def fail():raise OSError('private detail')
 p.tick(fail);wait(p,fail);assert p.stale;assert p.snapshot['jobs'][0]['id']=='a';assert 'private' not in p.state
def test_poll_one_inflight():
 now=[10];p=Poller(clock=lambda:now[0]);release=threading.Event();calls=[]
 def slow():calls.append(1);release.wait(1);return {'jobs':[]}
 p.tick(slow);now[0]+=20
 for _ in range(10):p.tick(slow)
 release.set();deadline=time.monotonic()+1
 while p.results.empty() and time.monotonic()<deadline:time.sleep(.01)
 assert calls==[1];p.next_at=100;p.tick(slow);assert not p.busy
