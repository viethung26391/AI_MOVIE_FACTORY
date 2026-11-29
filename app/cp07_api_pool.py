"""FIX03 P1: durable local quota reservation for direct TEXT providers.

One database per Studio home, shared by all projects/processes using this home.
Only non-secret connection IDs and counters. No transport, key, prompt, answer,
provider probe or automatic retry. Config is immutable in P1; rotation and
reconciliation are separate gates. Local budget reservations are not upstream
quota or billing confirmation.
"""
from contextlib import contextmanager
from pathlib import Path
import json
import sqlite3
import time
from .cp07_unified_router import RouteError,digest,require_id,plan_route
from .gpt_gateway_link import SHA

PROVIDERS=('CLAUDE','GEMINI')
LIMITS=('concurrency','rpm','rpd','tpm','tpd')
ACTIVE=('RESERVED','SEND_CLAIMED','UNKNOWN')
HEALTH=('UNVERIFIED','READY','DISABLED','REVOKED','QUOTA_EXHAUSTED','COOLDOWN')


def need(ok,code):
    if not ok:raise RouteError(code)


def limits(value):
    need(isinstance(value,dict) and set(value)==set(LIMITS),'POOL_LIMIT_SCHEMA')
    out={}
    for k in LIMITS:
        v=value[k]
        need((v is None and k!='concurrency') or (type(v) is int and 1<=v<=10**12),
             'POOL_LIMIT_INVALID')
        out[k]=v
    return out


def normalize_config(config):
    need(isinstance(config,dict) and set(config)=={'providers','groups','connections'},'POOL_CONFIG_SCHEMA')
    providers,groups,connections=(config[k] for k in ('providers','groups','connections'))
    need(all(isinstance(x,dict) and x for x in (providers,groups,connections)),'POOL_CONFIG_EMPTY')
    need(set(providers)<=set(PROVIDERS),'POOL_DIRECT_TEXT_ONLY')
    p={k:limits(v) for k,v in providers.items()};g={};c={}
    for gid,row in groups.items():
        require_id(gid)
        need(isinstance(row,dict) and set(row)=={'provider','limits'} and row['provider'] in p,'POOL_GROUP_SCHEMA')
        g[gid]={'provider':row['provider'],'limits':limits(row['limits'])}
    for cid,row in connections.items():
        require_id(cid)
        need(isinstance(row,dict) and set(row)=={'provider','group_id','model_id','limits','enabled'},'POOL_CONNECTION_SCHEMA')
        provider=row['provider'];gid=row['group_id'];model=row['model_id']
        need(provider in p and gid in g and g[gid]['provider']==provider,'POOL_CONNECTION_GROUP')
        need(isinstance(model,str) and 0<len(model)<=200 and model.strip()==model and not any(ord(x)<32 for x in model),'POOL_MODEL')
        need(type(row['enabled']) is bool,'POOL_ENABLED')
        c[cid]={'provider':provider,'group_id':gid,'model_id':model,'limits':limits(row['limits']),'enabled':row['enabled']}
    need(set(p)=={r['provider'] for r in c.values()} and set(g)=={r['group_id'] for r in c.values()},'POOL_UNUSED_SCOPE')
    return {'providers':p,'groups':g,'connections':c}


class DirectApiPool:
    def __init__(self,home,config,*,clock=time.time):
        self.path=Path(home).resolve()/'hf16'/'direct_api_pool_v1.sqlite'
        self.path.parent.mkdir(parents=True,exist_ok=True)
        self.config=normalize_config(config);self.config_sha256=digest(self.config);self.clock=clock
        with self._tx(initial=True) as db:
            db.execute("CREATE TABLE IF NOT EXISTS meta (id INTEGER PRIMARY KEY CHECK(id=1),config TEXT NOT NULL,sha TEXT NOT NULL,last_time INTEGER NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS health (connection_id TEXT PRIMARY KEY,state TEXT NOT NULL,until_time INTEGER NOT NULL)")
            db.execute("""CREATE TABLE IF NOT EXISTS leases (
                lease_id TEXT PRIMARY KEY,project_id TEXT NOT NULL,task_id TEXT NOT NULL,task TEXT NOT NULL,
                provider TEXT NOT NULL,group_id TEXT NOT NULL,connection_id TEXT NOT NULL,model_id TEXT NOT NULL,
                payload_sha256 TEXT NOT NULL,plan_sha256 TEXT NOT NULL,reserved_at INTEGER NOT NULL,
                reserved_tokens INTEGER NOT NULL,accounted_tokens INTEGER NOT NULL,state TEXT NOT NULL,
                UNIQUE(project_id,task_id))""")
            for k in ('provider','group_id','connection_id'):
                db.execute(f'CREATE INDEX IF NOT EXISTS lease_{k} ON leases({k},reserved_at,state)')
            row=db.execute('SELECT * FROM meta WHERE id=1').fetchone()
            if row is None:
                db.execute('INSERT INTO meta VALUES(1,?,?,?)',(json.dumps(self.config,sort_keys=True),self.config_sha256,self._now()))
                db.executemany("INSERT INTO health VALUES(?,'UNVERIFIED',0)",[(cid,) for cid in self.config['connections']])
            else:self._check_config(row)

    def _now(self):
        value=self.clock()
        need(type(value) in (int,float) and 0<=value<10**11,'POOL_CLOCK_INVALID')
        return int(value)

    def _check_config(self,row):
        need(row is not None and row['sha']==self.config_sha256 and
             digest(json.loads(row['config']))==self.config_sha256 and digest(self.config)==self.config_sha256,'POOL_CONFIG_CHANGED_REVIEW_REQUIRED')

    @contextmanager
    def _tx(self,initial=False):
        db=sqlite3.connect(self.path,timeout=5,isolation_level=None)
        db.row_factory=sqlite3.Row
        try:
            db.execute('BEGIN IMMEDIATE')
            if not initial:self._check_config(db.execute('SELECT * FROM meta WHERE id=1').fetchone())
            yield db
            db.commit()
        except BaseException:
            db.rollback();raise
        finally:db.close()

    def _time(self,db):
        now=self._now()
        last=db.execute('SELECT last_time FROM meta WHERE id=1').fetchone()[0]
        need(now>=last,'POOL_CLOCK_ROLLBACK')
        db.execute('UPDATE meta SET last_time=? WHERE id=1',(now,))
        return now

    def set_health(self,cid,state,*,until=0):
        """Explicit caller-supplied status, not a network verification."""
        require_id(cid)
        need(cid in self.config['connections'] and state in HEALTH and type(until) is int and until>=0,'POOL_HEALTH_INVALID')
        with self._tx() as db:
            now=self._time(db)
            need((state=='COOLDOWN' and until>now) or (state!='COOLDOWN' and until==0),'POOL_COOLDOWN_INVALID')
            db.execute('UPDATE health SET state=?,until_time=? WHERE connection_id=?',(state,until,cid))

    def _usage(self,db,column,value,now):
        need(column in ('provider','group_id','connection_id'),'POOL_SCOPE')
        active=db.execute(f"SELECT count(*) FROM leases WHERE {column}=? AND state IN ('RESERVED','SEND_CLAIMED','UNKNOWN')",(value,)).fetchone()[0]
        out={'concurrency':active}
        for window,suffix in ((60,'m'),(86400,'d')):
            row=db.execute(f"""SELECT count(*),coalesce(sum(accounted_tokens),0) FROM leases
                         WHERE {column}=? AND reserved_at>? AND state!='CANCELLED'""",(value,now-window)).fetchone()
            out['rp'+suffix]=row[0];out['tp'+suffix]=row[1]
        return out

    @staticmethod
    def _fits(usage,cap,tokens):
        for k in LIMITS:
            increment=tokens if k.startswith('tp') else 1
            if cap[k] is not None and usage[k]+increment>cap[k]:return False
        return True

    def reserve(self,project_id,task_id,task,payload_sha256,*,provider,model_id,reserved_tokens,mode,enabled_providers=None,priority=None):
        require_id(project_id);require_id(task_id)
        need(isinstance(payload_sha256,str) and SHA.fullmatch(payload_sha256),'POOL_PAYLOAD_SHA')
        need(type(reserved_tokens) is int and 1<=reserved_tokens<=10**9,'POOL_TOKEN_RESERVATION')
        plan=plan_route(mode,task,enabled_providers=enabled_providers,priority=priority)
        need(plan['kind']=='TEXT' and provider in PROVIDERS and provider in plan['order'] and provider in self.config['providers'],'POOL_PROVIDER_NOT_ALLOWED')
        need(isinstance(model_id,str) and bool(model_id),'POOL_MODEL')
        with self._tx() as db:
            now=self._time(db)
            need(db.execute('SELECT 1 FROM leases WHERE project_id=? AND task_id=?',(project_id,task_id)).fetchone() is None,
                 'POOL_TASK_ALREADY_RESERVED_NO_RESEND')
            pu=self._usage(db,'provider',provider,now)
            if not self._fits(pu,self.config['providers'][provider],reserved_tokens):return None
            candidates=[]
            for cid,c in self.config['connections'].items():
                if c['provider']!=provider or c['model_id']!=model_id or not c['enabled']:continue
                h=db.execute('SELECT state,until_time FROM health WHERE connection_id=?',(cid,)).fetchone()
                # Expired cooldown requires explicit recheck; never infer READY.
                if h is None or h['state']!='READY':continue
                gu=self._usage(db,'group_id',c['group_id'],now)
                ku=self._usage(db,'connection_id',cid,now)
                if self._fits(gu,self.config['groups'][c['group_id']]['limits'],reserved_tokens) and self._fits(ku,c['limits'],reserved_tokens):
                    candidates.append((ku['concurrency'],ku['rpd'],cid,c))
            if not candidates:return None
            _,_,cid,c=min(candidates,key=lambda x:x[:3])
            lid='LEASE_'+digest({'project':project_id,'task_id':task_id})[:48]
            db.execute('INSERT INTO leases VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (lid,project_id,task_id,plan['task'],provider,c['group_id'],cid,model_id,payload_sha256,digest(plan),now,reserved_tokens,reserved_tokens,'RESERVED'))
            return dict(db.execute('SELECT * FROM leases WHERE lease_id=?',(lid,)).fetchone())

    def transition(self,lease_id,state,*,actual_tokens=None):
        require_id(lease_id)
        allowed={'RESERVED':{'SEND_CLAIMED','CANCELLED'},'SEND_CLAIMED':{'COMPLETED','FAILED_CONFIRMED','UNKNOWN'}}
        with self._tx() as db:
            self._time(db)
            row=db.execute('SELECT * FROM leases WHERE lease_id=?',(lease_id,)).fetchone()
            need(row is not None and state in allowed.get(row['state'],set()),'POOL_LEASE_TRANSITION_NO_RESEND')
            if actual_tokens is not None:
                need(state=='COMPLETED' and type(actual_tokens) is int and 0<=actual_tokens<=10**9,'POOL_ACTUAL_TOKENS_INVALID')
            if state=='SEND_CLAIMED':
                # No paid dispatch after key was disabled/health changed.
                h=db.execute('SELECT state FROM health WHERE connection_id=?',(row['connection_id'],)).fetchone()
                need(h is not None and h['state']=='READY','POOL_NOT_READY_BEFORE_SEND')
            tokens=row['reserved_tokens'] if actual_tokens is None else actual_tokens
            if state=='CANCELLED':tokens=0
            db.execute('UPDATE leases SET state=?,accounted_tokens=? WHERE lease_id=?',(state,tokens,lease_id))
            return dict(db.execute('SELECT * FROM leases WHERE lease_id=?',(lease_id,)).fetchone())

    def snapshot(self):
        """Counters and configured statuses only; no keys or requests."""
        with self._tx() as db:
            now=self._time(db)
            connections={}
            for cid,c in self.config['connections'].items():
                h=db.execute('SELECT state,until_time FROM health WHERE connection_id=?',(cid,)).fetchone()
                connections[cid]={'provider':c['provider'],'group_id':c['group_id'],'model_id':c['model_id'],
                    'state':'DISABLED' if not c['enabled'] else h['state'],
                    'cooldown_remaining_sec':max(0,h['until_time']-now),
                    'usage':self._usage(db,'connection_id',cid,now),'limits':c['limits']}
            return {'schema':'CP07_DIRECT_API_POOL_V1','config_sha256':self.config_sha256,'as_of':now,
                    'quota_source':'LOCAL_RESERVATIONS_ONLY',
                    'providers':{p:{'usage':self._usage(db,'provider',p,now),'limits':v} for p,v in self.config['providers'].items()},
                    'groups':{g:{'usage':self._usage(db,'group_id',g,now),'limits':v['limits']} for g,v in self.config['groups'].items()},
                    'connections':connections}
