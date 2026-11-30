from app.cp07_unified_monitor import table_rows,local_snapshot
from test_cp07_native_monitor import fixture

def test_native_visible_current_project(tmp_path):
    fixture(tmp_path,'P','COMPLETED')
    fixture(tmp_path,'OLD','RUNNING')
    data=local_snapshot(tmp_path,['P'],[{'gateway_account_id':'A','label':'Muse 4'}])
    rows=table_rows([{'id':'P','title':'New'},{'id':'OLD','title':'Old'}],'P',False,'ALL',{},True,data,False,[])
    assert any(r[1].startswith('MUSE TEXT') and r[2]=='Muse 4' and 'JSON_RECEIVED' in r[3] for r in rows)
    assert all(r[0]=='New' for r in rows)

def test_scope_and_provider_by_id():
    projects=[{'id':'P','title':'Same'},{'id':'OLD','title':'Same'}]
    gpt={'jobs':[{'id':'old','project':'OLD','state':'RUNNING'},{'id':'new','project':'P','state':'COMPLETED'}]}
    local={'jobs':[dict(project='P',kind='MUSE TEXT · SCREENPLAY',profile='Muse 1',status='RUNNING',id='m',provider='MUSE'),
                   dict(project='P',kind='CLAUDE · ROUTER · SCREENPLAY',profile='C',status='COMPLETED',id='c',provider='CLAUDE')]}
    rows=table_rows(projects,'P',False,'ALL',gpt,False,local,False,[])
    assert [r[4] for r in rows]==['m','new','c']
    rows=table_rows(projects,'P',True,'GPT',gpt,True,local,False,[])
    assert [r[4] for r in rows]==['new','old'] and all(r[3].startswith('[CŨ]') for r in rows)
    assert [r[4] for r in table_rows(projects,'P',False,'CLAUDE',gpt,False,local,True,[]) ]==['c']

def test_unassigned_and_no_project():
    p=[{'id':'P','title':'New'}]
    other=[dict(project='P',kind='Local',profile='—',status='RUNNING',id='x',provider='UNASSIGNED')]
    assert not table_rows(p,None,False,'ALL',{},True,{},True,other)
    assert not table_rows(p,'P',False,'MUSE',{},True,{},True,other)
    assert table_rows(p,'P',False,'ALL',{},True,{},True,other)[0][4]=='x'

def test_refused_priority_not_success():
    p=[{'id':'P','title':'New'}]
    local={'jobs':[dict(project='P',kind='MUSE TEXT · RESEARCH_PLAN',profile='A',status='COMPLETED · JSON_RECEIVED',id='ok',provider='MUSE'),
                   dict(project='P',kind='MUSE TEXT · SCREENPLAY',profile='B',status='COMPLETED · REFUSED',id='no',provider='MUSE')]}
    rows=table_rows(p,'P',False,'ALL',{},True,local,False,[])
    assert [r[4] for r in rows]==['no','ok']
