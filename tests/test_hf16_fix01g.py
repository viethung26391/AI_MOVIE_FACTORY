"""FIX01G Studio tests; fake providers, no live AI."""
from app import r8_engine as r, production_control as control
from app.hf16_pool_view import pool_snapshot
from test_r8_engine import make,FakeMuse
from test_hf16_fix01f import AI

class Remote(FakeMuse):
    def __init__(self,completed):super().__init__();self.gets=[];self.completed=completed
    def job(self,id,kind):
        self.gets.append((id,kind));return {'jobid':id,'status':'completed' if self.completed else 'failed','result':{'assets':[{'type':kind,'assetId':'/v1/media/fixture.png'}]} if self.completed else {},'error':'RESULT_TIMEOUT'}

def test_scoped_failed_lookup_only(tmp_path):
    db,pid=make(tmp_path,'none');sid=db.shots(pid)[0]['id'];jid=db.save_job(pid,sid,'AUTO_POOL','video');db.update_job(jid,'failed',provider_jobid='task_old',error='timeout');cl=Remote(False)
    try:
        e=r.Engine(db,tmp_path,pid,'','film',cl,direction_gpt=AI(),shot_ids=[sid]);e.collect({sid});e.collect({sid});assert cl.gets==[('task_old','video')];assert not cl.calls and not e.can_submit(sid)[0]
        cl2=Remote(True);e2=r.Engine(db,tmp_path,pid,'','film',cl2,direction_gpt=AI(),shot_ids=[sid]);moved,_,_=e2.collect({sid});assert moved and db.one('SELECT status FROM muse_jobs WHERE id=?',(jid,))['status']=='completed';assert not cl2.calls
    finally:db.close()

def test_new_media_account_binding_waits_terminal(tmp_path):
    db,pid=make(tmp_path,'none');sid=db.shots(pid)[0]['id'];jid=db.save_job(pid,sid,'AUTO_POOL','video')
    try:
        # Multiple account attempts may be visible before success; do not bind early.
        control.bind_identity(db,jid,{'gateway_raw':{'status':'processing','account':'A','media_recovery':{'protocol':'HF16_MEDIA_RECOVERY_V1'}}})
        assert not db.one('SELECT * FROM r8_job_identity WHERE job_id=?',(jid,))
    finally:db.close()

def test_pool_capability_snapshot():
    class C:
        def _request(self,*a,**kw):return {'protocol':'HF16_POOL_HEALTH_V1','media_protocol':'HF16_MEDIA_RECOVERY_V1','accounts':[{'account_id':'A','state':'SESSION_OK_RECORDED','busy':False,'cooldown_remaining_sec':0,'proxy_error_count':0,'media_health':{'image':{'state':'COOLDOWN','cooldown_remaining_sec':299,'failures':1,'password':'PRIVATE'}}}]}
    got=pool_snapshot(C());assert got['media_protocol'] and got['accounts'][0]['image']=='COOLDOWN 299s' and 'PRIVATE' not in str(got)
