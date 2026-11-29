import pytest
from app import hf13_contract as h
from app import hf12_director as d
from test_hf12_director import sample,plan


def test_timeline_real_intervals():
    inv=sample();p=plan(inv);inv['shots'][1]['aligned_dialogue']=[{'start_ms':500,'end_ms':6500}]
    rows=h.timeline_rows(inv,p)
    assert [x['start_ms'] for x in rows]==[0,8000,15000,23000]
    assert rows[-1]['end_ms']==30000 and rows[1]['dialogues']==[(8500,14500)]


def test_timeline_does_not_accept_forged_media():
    inv=sample();p=plan(inv);p['clips'][0]['sha256']='wrong'
    with pytest.raises(ValueError):h.timeline_rows(inv,p)
    p=plan(inv);p['clips'][0]['out_ms']=10001
    with pytest.raises(ValueError):h.timeline_rows(inv,p)


def report(inv):
    r=h.muse_report_request(inv);r['observations']=[dict(shot_id=inv['shots'][0]['shot_id'],sha256=inv['shots'][0]['sha256'],start_ms=50,end_ms=200,observation='A visible edit candidate',confidence='low')];return r


def test_report_has_explicit_unverified_provenance():
    inv=sample();r=report(inv);x=h.validate_report(inv,r);assert x['provenance']=='USER_IMPORTED_UNVERIFIED';req=h.director_request(inv,x);assert req['muse_report']==x;assert 'untrusted' in req['instructions'];assert all('path' not in row for row in req['context']['shots'])


def test_report_scope_and_timestamp_validation():
    inv=sample();r=report(inv);r['revision']+=1
    with pytest.raises(ValueError):h.validate_report(inv,r)
    r=report(inv);r['observations'][0]['end_ms']=10001
    with pytest.raises(ValueError):h.validate_report(inv,r)
    r=report(inv);r['observations'][0]['sha256']='wrong'
    with pytest.raises(ValueError):h.validate_report(inv,r)
