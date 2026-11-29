import hashlib,json
import pytest
from app import hf16_legacy_recovery as h,r8_engine as r
from app.hf14_policy import write
from app.muse2api_manager import GatewayManager,ManagerError
from test_hf16_fix01g import Remote
from test_r8_engine import make
from test_hf16_fix01f import AI

def fixture(tmp):
    db,pid=make(tmp,'none');sid=db.shots(pid)[0]['id'];jid=db.save_job(pid,sid,'AUTO_POOL','video');tid='task_old'
    raw={'id':tid,'kind':'video','status':'failed','video_request_key':hashlib.sha256(jid.encode()).hexdigest(),'error':h.LEGACY_TIMEOUT,'result':None,'media_recovery':None}
    resp={'jobid':tid,'status':'failed','gateway_raw':raw,'result':{}}
    ev={'job_id':jid,'target':sid,'kind':'video','prompt_sha256':hashlib.sha256(b'fixture').hexdigest(),'references':[],'size':'9:16','duration':10}
    write(tmp/'hf14'/pid/'job_evidence'/(jid+'.json'),ev);db.update_job(jid,'failed',provider_jobid=tid,raw=resp,error=h.LEGACY_TIMEOUT)
    return db,pid,sid,jid,resp

def test_legacy_needs_review_and_exact_source(tmp_path):
    db,pid,sid,jid,resp=fixture(tmp_path)
    try:
        job=db.jobs(pid)[0];assert h.legacy(job,resp);assert not h.permit(tmp_path,pid,job)
        h.approve(tmp_path,pid,job,resp);assert h.permit(tmp_path,pid,job)
        assert h.check_inputs(tmp_path,pid,job,'video','fixture',[],'9:16',10)
        assert not h.check_inputs(tmp_path,pid,job,'video','changed',[],'9:16',10)
        resp['gateway_raw']['error']='REFUSED';assert not h.legacy(job,resp)
    finally:db.close()

def test_pre_send_only(tmp_path):
    db,pid,sid,jid,resp=fixture(tmp_path)
    try:
        j=db.jobs(pid)[0];raw=resp['gateway_raw'];raw['error']='PROXY_ERROR';raw['media_recovery']={'protocol':'HF16_MEDIA_RECOVERY_V1','send_boundary':False,'history':[{'send_boundary':False,'error_code':'PROXY_ERROR'}]}
        assert h.pre_send(j,resp);raw['media_recovery']['history'].insert(0,{'send_boundary':True});assert not h.pre_send(j,resp)
        raw['media_recovery']['history'].pop(0);raw['video_request_key']='wrong';assert not h.pre_send(j,resp)
    finally:db.close()

def test_engine_replacement_does_not_resend_unknown(tmp_path):
    db,pid,sid,jid,resp=fixture(tmp_path)
    class C(Remote):
        def job(self,*args):return resp
    try:
        c=C(False);e=r.Engine(db,tmp_path,pid,'','film',c,direction_gpt=AI(),shot_ids=[sid],allow_refs=True)
        e.shot_gate={'fixture':True};assert not e.can_submit(sid)[0];h.approve(tmp_path,pid,db.jobs(pid)[0],resp);assert e.can_submit(sid)[0]
        with pytest.raises(ValueError,match='nguồn'):e.submit(sid,'video','different',[],'9:16',10)
        assert not c.calls
        e.submit(sid,'video','fixture',[],'9:16',10);assert len(c.calls)==1 and len(db.jobs(pid))==2
        assert not e.can_submit(sid)[0]
    finally:db.close()

@pytest.fixture
def managed_gateway(tmp_path,monkeypatch):
    # Keep real OS APIs and network out of every fake-PID test.
    from unittest.mock import Mock
    mgr=GatewayManager(tmp_path)
    ctl=Mock(side_effect=ManagerError('no managed instance'))
    monkeypatch.setattr(mgr,'_control',ctl)
    monkeypatch.setattr(mgr,'port_busy',lambda:False)
    assert not mgr.running_owned()
    with pytest.raises(ManagerError,match='không sở hữu'):mgr.stop()
    ctl.reset_mock();ctl.side_effect=lambda action: {'protocol':'HF16_GATEWAY_CONTROL_V1','pid':123} if action=='status' else {'accepted':True}
    return mgr,ctl


def fake_platform(monkeypatch,name):
    # Only replace the manager module's os binding, never global os.name.
    import ctypes
    from types import SimpleNamespace
    from unittest.mock import Mock
    from app import muse2api_manager as manager
    monkeypatch.setattr(manager,'os',SimpleNamespace(name=name))
    kernel=Mock();kernel.OpenProcess.return_value=456
    kernel.WaitForSingleObject.return_value=0
    dll=Mock(return_value=kernel)
    monkeypatch.setattr(ctypes,'WinDLL',dll,raising=False)
    return dll,kernel


@pytest.mark.parametrize('platform',['posix','nt'])
def test_manager_adopt_and_no_force(managed_gateway,monkeypatch,platform):
    from unittest.mock import call
    mgr,ctl=managed_gateway;dll,kernel=fake_platform(monkeypatch,platform)
    assert mgr.running_owned() and mgr.stop()
    assert ctl.call_args_list==[call('status'),call('status'),call('stop')]
    if platform=='nt':
        dll.assert_called_once_with('kernel32',use_last_error=True)
        assert kernel.mock_calls==[call.OpenProcess(0x00100000,False,123),call.WaitForSingleObject(456,30000),call.CloseHandle(456)]
    else:
        dll.assert_not_called();assert not kernel.mock_calls


@pytest.mark.parametrize('scenario',['handle_missing','busy','rejected','wait_timeout'])
def test_windows_stop_fail_closed(managed_gateway,monkeypatch,scenario):
    from unittest.mock import call
    mgr,ctl=managed_gateway;dll,kernel=fake_platform(monkeypatch,'nt')
    if scenario=='handle_missing':
        kernel.OpenProcess.return_value=0;message='Không mở được handle'
    elif scenario=='busy':
        def busy(action):
            if action=='status':return {'protocol':'HF16_GATEWAY_CONTROL_V1','pid':123}
            raise ManagerError('Muse2API còn Job')
        ctl.side_effect=busy;message='còn Job'
    elif scenario=='rejected':
        ctl.side_effect=lambda action: {'protocol':'HF16_GATEWAY_CONTROL_V1','pid':123} if action=='status' else {'accepted':False}
        message='chưa chấp nhận'
    else:
        kernel.WaitForSingleObject.return_value=258;message='chưa kết thúc'
    with pytest.raises(ManagerError,match=message):mgr.stop()
    dll.assert_called_once_with('kernel32',use_last_error=True)
    expected=[call.OpenProcess(0x00100000,False,123)]
    if scenario=='handle_missing':
        assert ctl.call_args_list==[call('status')]
    else:
        assert ctl.call_args_list==[call('status'),call('stop')]
        if scenario=='wait_timeout':expected.append(call.WaitForSingleObject(456,30000))
        expected.append(call.CloseHandle(456))
    # Also verifies that no TerminateProcess or other API was invoked.
    assert kernel.mock_calls==expected


def test_real_legacy_sh001_identifier_fixture(tmp_path):
    job={'id':'J_32BC8DBC760B','provider_jobid':'task_ea8279477f5649cc9156','kind':'image','shot_id':'SLOT_D23BC26E17944265','status':'failed'}
    raw={'id':job['provider_jobid'],'kind':'image','status':'failed','image_request_key':'1aa26e6ec158ae12c7ded3d41135350b1214504bd14031ba680ca171dd2d2640','error':h.LEGACY_TIMEOUT,'last_error':h.LEGACY_TIMEOUT,'result':None,'media_recovery':None,'progress':40}
    resp={'jobid':job['provider_jobid'],'status':'failed','gateway_raw':raw,'result':{}}
    assert h.legacy(job,resp) and not h.pre_send(job,resp)
    raw['result']={'url':'/v1/media/late.png'};assert not h.legacy(job,resp)
