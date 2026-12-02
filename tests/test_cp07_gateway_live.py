"""Read-only real monitor contract with synthetic local gateway replies."""
import time
import pytest
from app import gpt_gateway_link as link
from app.cp07_gateway_live import gateway_snapshot,account_rows,known_jobs,gpt_counts
from app.hf16_live import Poller

J='a'*64;H='b'*64
class Gateway:
    def __init__(self,wrong=False):self.calls=[];self.wrong=wrong
    def _request(self,method,path,**kw):
        assert method=='GET';self.calls.append(path)
        if path.endswith('/health'):
            return {'protocol':'HF16_POOL_HEALTH_V1','accounts':[
                {'account_id':'A','state':'BUSY','busy':True,'cooldown_remaining_sec':0,'proxy_error_count':0,'cookie':'SECRET'},
                {'account_id':'B','state':'PROXY_COOLDOWN','busy':False,'cooldown_remaining_sec':42,'proxy_error_count':1}],
                'persistence_error':False,'media_protocol':'HF16_MEDIA_RECOVERY_V1'}
        return {'id':J,'prompt_sha256':'c'*64 if self.wrong else H,'state':'RUNNING','account_id':'A','stage':'WAITING_RESPONSE','text':'PRIVATE'}

def receipt(home):
    p=home/'hf16'/'P'/'muse'/(J+'.json')
    link.save(p,{'id':J,'provider':'MUSE','task':'SHOT_DIRECTION','prompt_sha256':H,'state':'RUNNING','outbound_prompt':'SECRET'})
    return p

def test_actual_gets_and_account_mapping(tmp_path):
    p=receipt(tmp_path);before=p.read_bytes();g=Gateway()
    data=gateway_snapshot(g,tmp_path,['P'])
    assert g.calls==['/v1/hf16/pool/health','/v1/hf16/text/jobs/'+J]
    rows=account_rows(data,[{'gateway_account_id':'A','label':'Muse 4'},{'gateway_account_id':'B','label':'Muse 7'}])
    assert rows[0]['profile']=='Muse 4' and rows[0]['task'].startswith('SHOT_DIRECTION')
    assert rows[1]['cooldown']==42 and rows[1]['proxy_errors']==1
    assert data['media_protocol'] is True
    assert 'SECRET' not in str(data) and 'PRIVATE' not in str(data) and p.read_bytes()==before

def test_identity_mismatch_not_assigned(tmp_path):
    receipt(tmp_path);data=gateway_snapshot(Gateway(True),tmp_path,['P'])
    assert data['lookup_errors']==1 and data['jobs']==[]
    assert account_rows(data,[])[0]['task']=='Chưa xác định'

def test_stale_and_duplicate_profiles(tmp_path):
    receipt(tmp_path);data=gateway_snapshot(Gateway(),tmp_path,['P'])
    rows=account_rows(data,[{'gateway_account_id':'A','label':'Muse 1'},{'gateway_account_id':'A','label':'Muse 2'}],now=data['pool_at']+16)
    assert rows[0]['profile']=='Gateway ID A' and rows[0]['stale'] and rows[0]['task']=='Chưa xác định'

def test_scan_bound_and_no_other_project(tmp_path):
    receipt(tmp_path)
    assert known_jobs(tmp_path,['Q'])[0]==[]
    rows,truncated,_=known_jobs(tmp_path,['P'],scan_limit=1)
    assert truncated

def test_gpt_snapshot_counts():
    d={'jobs':[{'id':'A','state':'RUNNING'},{'id':'B','state':'QUEUED'}]}
    assert gpt_counts(d,False)=={'running':1,'queued':1} and gpt_counts(d,True) is None

def test_prepare_on_caller_and_error_not_leaked():
    p=Poller(label='Muse')
    def prepare():raise RuntimeError('PRIVATE')
    p.tick(None,prepare=prepare)
    assert not p.busy and p.stale and 'Muse' in p.state and 'PRIVATE' not in p.state

def test_gui_gateway_pane(tmp_path,monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    pytest.importorskip('PySide6')
    from PySide6.QtWidgets import QApplication
    from types import SimpleNamespace
    from app.cp07_gateway_live_ui import GatewayPane
    app=QApplication.instance() or QApplication([])
    receipt(tmp_path);data=gateway_snapshot(Gateway(),tmp_path,['P'])
    st=SimpleNamespace(store=SimpleNamespace(path=tmp_path/'studio.db',login_profiles=lambda:[{'gateway_account_id':'A','label':'Muse 4'}]))
    pane=GatewayPane();pane.scope=(str(tmp_path),('P',));pane.poller.snapshot=data;pane.poller.stale=False
    pane.poller.tick=lambda *a,**kw:None
    gpt=SimpleNamespace(snapshot={'jobs':[{'id':'G','state':'RUNNING'}]},stale=False)
    pane.tick(st,gpt,('P',),visible=True)
    assert pane.table.rowCount()==2 and pane.table.item(0,0).text()=='Muse 4'
    assert '1/2 lease bận' in pane.summary.text() and pane.jobs.rowCount()==1
    assert 'FIX01G media receipt' in pane.status.text()
    assert pane.jobs.item(0,3).text()=='Muse 4'
    # Manual refresh only reschedules the shared poller; no second worker.
    original=pane.poller;original.next_at=999999
    pane.refresh_button.click()
    assert pane.poller is original and original.next_at==0 and not pane.refresh_button.isEnabled()
    pane.close()


def test_native_claim_is_observed_by_exact_id(tmp_path):
    from test_cp07_native_monitor import fixture
    folder,q=fixture(tmp_path,'P','RUNNING')
    fixture(tmp_path,'OTHER','RUNNING')
    rows,_,_=known_jobs(tmp_path,['P'])
    assert len(rows)==1 and rows[0]['id']==q['id'] and rows[0]['sha256']==q['prompt_sha256']
    class NativeGateway(Gateway):
        def _request(self,method,path,**kw):
            if path.endswith('/health'):return super()._request(method,path,**kw)
            assert method=='GET' and path.endswith(q['id'])
            self.calls.append(path)
            return {'id':q['id'],'prompt_sha256':q['prompt_sha256'],'state':'RUNNING','account_id':'A','stage':'CLARIFICATION_SEND_BOUNDARY'}
    g=NativeGateway();snap=gateway_snapshot(g,tmp_path,['P'])
    assert len(g.calls)==2 and snap['jobs'][0]['id']==q['id']
    assert account_rows(snap,[])[0]['task'].startswith('SCREENPLAY')
    claim=link.load(folder/'request.json');claim['request']['prompt']='changed';link.save(folder/'request.json',claim)
    assert known_jobs(tmp_path,['P'])[0]==[]


def test_settings_muse_check_updates_shared_readout_without_ready_claim(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    pytest.importorskip('PySide6')
    from types import SimpleNamespace
    from app.ui import Studio
    messages=[];labels=[];calls=[]
    client=SimpleNamespace(admin_key='fixture',
        health=lambda:calls.append('models') or {'gateway_models':{'data':[{}, {}, {}]}},
        accounts=lambda:calls.append('accounts') or {'accounts':[{} for _ in range(10)]})
    st=SimpleNamespace(muse_client=lambda:client,info=messages.append,error=messages.append,
        gateway_control=SimpleNamespace(muse_status=SimpleNamespace(setText=labels.append)))
    st.tracked_worker=lambda category,label,item,work,done,fail:done(work(None))
    Studio.do_verify_muse(st)
    assert calls==['models','accounts']
    assert 'Model: 3' in labels[-1] and 'Tài khoản đã đọc: 10' in labels[-1]
    assert 'Chưa xác minh phiên / tạo media' in labels[-1]
    assert 'chứng minh có video thật' in messages[-1] and not st._muse_verify_inflight
    st.tracked_worker=lambda category,label,item,work,done,fail:fail('fixture failure')
    Studio.do_verify_muse(st)
    assert 'thất bại' in labels[-1] and not st._muse_verify_inflight


def test_settings_muse_check_unknown_counts_and_duplicate_inflight(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    pytest.importorskip('PySide6')
    from types import SimpleNamespace
    from app.ui import Studio
    labels=[];pending=[]
    client=SimpleNamespace(admin_key='fixture',health=lambda:{'gateway_models':{}},accounts=lambda:{})
    st=SimpleNamespace(muse_client=lambda:client,info=lambda msg:None,error=lambda msg:None,
        gateway_control=SimpleNamespace(muse_status=SimpleNamespace(setText=labels.append)))
    st.tracked_worker=lambda *args:pending.append(args)
    Studio.do_verify_muse(st)
    Studio.do_verify_muse(st)
    assert len(pending)==1 and st._muse_verify_inflight
    work,done=pending[0][3:5]
    done(work(None))
    assert 'Model: unknown' in labels[-1] and 'Tài khoản đã đọc: unknown' in labels[-1]
    assert not st._muse_verify_inflight
