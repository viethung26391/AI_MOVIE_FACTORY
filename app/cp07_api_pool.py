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
MAX_ATTEMPTS=3
PROBE_PROJECT='CP07_API_HEALTH'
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
        self.epoch=None
        with self._tx(initial=True) as db:
            db.execute("CREATE TABLE IF NOT EXISTS meta (id INTEGER PRIMARY KEY CHECK(id=1),config TEXT NOT NULL,sha TEXT NOT NULL,last_time INTEGER NOT NULL)")
            meta_cols={x['name'] for x in db.execute('PRAGMA table_info(meta)')}
            if 'epoch' not in meta_cols:db.execute('ALTER TABLE meta ADD COLUMN epoch INTEGER NOT NULL DEFAULT 0')
            if 'vault_sha' not in meta_cols:db.execute('ALTER TABLE meta ADD COLUMN vault_sha TEXT')
            db.execute("CREATE TABLE IF NOT EXISTS health (connection_id TEXT PRIMARY KEY,state TEXT NOT NULL,until_time INTEGER NOT NULL)")
            db.execute("""CREATE TABLE IF NOT EXISTS leases (
                lease_id TEXT PRIMARY KEY,project_id TEXT NOT NULL,task_id TEXT NOT NULL,task TEXT NOT NULL,
                provider TEXT NOT NULL,group_id TEXT NOT NULL,connection_id TEXT NOT NULL,model_id TEXT NOT NULL,
                payload_sha256 TEXT NOT NULL,plan_sha256 TEXT NOT NULL,reserved_at INTEGER NOT NULL,
                reserved_tokens INTEGER NOT NULL,accounted_tokens INTEGER NOT NULL,state TEXT NOT NULL,
                UNIQUE(project_id,task_id))""")
            # Additive migration; keep original lease identity and config intact.
            cols={x['name'] for x in db.execute('PRAGMA table_info(leases)')}
            if 'quota_at' not in cols:
                db.execute('ALTER TABLE leases ADD COLUMN quota_at INTEGER')
                db.execute('UPDATE leases SET quota_at=reserved_at')
            db.execute('''CREATE TABLE IF NOT EXISTS rejections (
                lease_id TEXT PRIMARY KEY,project_id TEXT NOT NULL,task_id TEXT NOT NULL,
                provider TEXT NOT NULL,group_id TEXT NOT NULL,connection_id TEXT NOT NULL,
                model_id TEXT NOT NULL,payload_sha256 TEXT NOT NULL,plan_sha256 TEXT NOT NULL,
                rejected_at INTEGER NOT NULL,accounted_tokens INTEGER NOT NULL,
                status INTEGER NOT NULL,code TEXT NOT NULL,retry_after_sec INTEGER NOT NULL)''')
            for k in ('provider','group_id','connection_id'):
                db.execute(f'CREATE INDEX IF NOT EXISTS lease_{k} ON leases({k},reserved_at,state)')
            row=db.execute('SELECT * FROM meta WHERE id=1').fetchone()
            if row is None:
                db.execute('INSERT INTO meta (id,config,sha,last_time) VALUES(1,?,?,?)',(json.dumps(self.config,sort_keys=True),self.config_sha256,self._now()))
                db.executemany("INSERT INTO health VALUES(?,'UNVERIFIED',0)",[(cid,) for cid in self.config['connections']])
            else:self._check_config(row)
            self.epoch=db.execute('SELECT epoch FROM meta WHERE id=1').fetchone()[0]

    def _now(self):
        value=self.clock()
        need(type(value) in (int,float) and 0<=value<10**11,'POOL_CLOCK_INVALID')
        return int(value)

    def _check_config(self,row):
        need(row is not None and row['sha']==self.config_sha256 and
             digest(json.loads(row['config']))==self.config_sha256 and digest(self.config)==self.config_sha256 and
             (self.epoch is None or row['epoch']==self.epoch),'POOL_CONFIG_CHANGED_REVIEW_REQUIRED')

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

    def binding(self):
        with self._tx() as db:
            row=db.execute('SELECT epoch,vault_sha FROM meta WHERE id=1').fetchone()
            return {'epoch':row['epoch'],'vault_sha256':row['vault_sha'],'config_sha256':self.config_sha256}

    def reconfigure(self,config,*,vault_sha256):
        """Commit a new config without deleting any quota/history rows.

        Caller holds the vault lock and validates the exact encrypted metadata.
        Old instances become stale even if the configuration returns to its
        original hash. No changes while a reserved or sent request is in flight.
        """
        need(isinstance(vault_sha256,str) and SHA.fullmatch(vault_sha256),'POOL_VAULT_IDENTITY')
        new=normalize_config(config);newsha=digest(new)
        with self._tx() as db:
            now=self._time(db)
            current=db.execute('SELECT epoch,vault_sha FROM meta WHERE id=1').fetchone()
            if newsha==self.config_sha256 and current['vault_sha']==vault_sha256:
                return False
            need(not db.execute("SELECT 1 FROM leases WHERE state IN ('RESERVED','SEND_CLAIMED') LIMIT 1").fetchone(),
                 'POOL_INFLIGHT_CONFIG_BUSY')
            old=self.config
            # Retain scopes, including disabled/retired key IDs, permanently.
            for name in ('providers','groups','connections'):
                need(set(old[name])<=set(new[name]),'POOL_SCOPE_REMOVAL_FORBIDDEN')
            for gid,row in old['groups'].items():
                need(new['groups'][gid]['provider']==row['provider'],'POOL_GROUP_REASSIGN_FORBIDDEN')
            for cid,row in old['connections'].items():
                need(all(new['connections'][cid][k]==row[k] for k in ('provider','group_id','model_id')),
                     'POOL_CONNECTION_REASSIGN_FORBIDDEN')
            for cid,row in new['connections'].items():
                if cid in old['connections']:continue
                # New siblings cannot bypass a recorded shared-group cooldown.
                peers=[k for k,v in old['connections'].items() if v['group_id']==row['group_id']]
                states=[db.execute('SELECT state,until_time FROM health WHERE connection_id=?',(k,)).fetchone() for k in peers]
                need(all(x is not None for x in states),'POOL_HEALTH_MISSING')
                if any(x['state']=='QUOTA_EXHAUSTED' for x in states):state,until='QUOTA_EXHAUSTED',0
                elif any(x['state']=='COOLDOWN' for x in states):
                    state,until='COOLDOWN',max(x['until_time'] for x in states if x['state']=='COOLDOWN')
                else:state,until='UNVERIFIED',0
                db.execute('INSERT INTO health VALUES(?,?,?)',(cid,state,until))
            db.execute('UPDATE meta SET config=?,sha=?,vault_sha=?,epoch=epoch+1 WHERE id=1',
                       (json.dumps(new,sort_keys=True),newsha,vault_sha256))
            return True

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
                         WHERE {column}=? AND state NOT IN ('CANCELLED','SAFE_REJECTED')
                         AND (quota_at>? OR state IN ('RESERVED','SEND_CLAIMED','UNKNOWN'))""",(value,now-window)).fetchone()
            rejected=db.execute(f"""SELECT count(*),coalesce(sum(accounted_tokens),0) FROM rejections
                         WHERE {column}=? AND rejected_at>?""",(value,now-window)).fetchone()
            out['rp'+suffix]=row[0]+rejected[0];out['tp'+suffix]=row[1]+rejected[1]
        return out

    @staticmethod
    def _fits(usage,cap,tokens):
        for k in LIMITS:
            increment=tokens if k.startswith('tp') else 1
            if cap[k] is not None and usage[k]+increment>cap[k]:return False
        return True

    def reserve(self,project_id,task_id,task,payload_sha256,*,provider,model_id,reserved_tokens,mode,enabled_providers=None,priority=None,_probe_connection=None):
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
            if _probe_connection is None:
                need(project_id!=PROBE_PROJECT,'POOL_PROBE_SCOPE')
                chosen=self._choose(db,provider,model_id,reserved_tokens,now)
            else:
                need(project_id==PROBE_PROJECT and plan['task']=='TEXT','POOL_PROBE_SCOPE')
                chosen=self._choose_probe(db,_probe_connection,provider,model_id,reserved_tokens,now)
            if chosen is None:return None
            cid,c=chosen
            lid='LEASE_'+digest({'project':project_id,'task_id':task_id})[:48]
            db.execute('''INSERT INTO leases (lease_id,project_id,task_id,task,provider,group_id,connection_id,
                         model_id,payload_sha256,plan_sha256,reserved_at,reserved_tokens,accounted_tokens,state,quota_at)
                         VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                       (lid,project_id,task_id,plan['task'],provider,c['group_id'],cid,model_id,payload_sha256,digest(plan),now,reserved_tokens,reserved_tokens,'RESERVED',now))
            return dict(db.execute('SELECT * FROM leases WHERE lease_id=?',(lid,)).fetchone())

    def _probe_health_ok(self,db,cid,now):
        c=self.config['connections'].get(cid)
        if not c or not c['enabled']:return False
        h=db.execute('SELECT state,until_time FROM health WHERE connection_id=?',(cid,)).fetchone()
        if not h:return False
        # An expired cooldown permits a single explicit check, not an
        # automatic READY transition. Quota exhaustion without a reset
        # time and revoked keys require external reconciliation.
        if not (h['state'] in ('UNVERIFIED','READY') or
                (h['state']=='COOLDOWN' and h['until_time']<=now)):return False
        for peer,row in self.config['connections'].items():
            if row['group_id']!=c['group_id']:continue
            ph=db.execute('SELECT state,until_time FROM health WHERE connection_id=?',(peer,)).fetchone()
            if not ph or ph['state']=='QUOTA_EXHAUSTED' or (ph['state']=='COOLDOWN' and ph['until_time']>now):return False
        return True

    def _choose_probe(self,db,cid,provider,model,tokens,now):
        require_id(cid)
        c=self.config['connections'].get(cid)
        if not c or c['provider']!=provider or c['model_id']!=model or not self._probe_health_ok(db,cid,now):return None
        # Never start another check while the selected key has an unresolved
        # task. Normal production may still use other admissible keys.
        if self._usage(db,'connection_id',cid,now)['concurrency']:return None
        for column,identity,cap in (('provider',provider,self.config['providers'][provider]),
             ('group_id',c['group_id'],self.config['groups'][c['group_id']]['limits']),
             ('connection_id',cid,c['limits'])):
            if not self._fits(self._usage(db,column,identity,now),cap,tokens):return None
        return cid,c

    def _choose(self,db,provider,model_id,tokens,now,excluded_keys=(),excluded_groups=()):
        if not self._fits(self._usage(db,'provider',provider,now),self.config['providers'][provider],tokens):return None
        candidates=[]
        for cid,c in self.config['connections'].items():
            if (c['provider']!=provider or c['model_id']!=model_id or not c['enabled'] or
                    cid in excluded_keys or c['group_id'] in excluded_groups):continue
            h=db.execute('SELECT state,until_time FROM health WHERE connection_id=?',(cid,)).fetchone()
            if h is None or h['state']!='READY':continue
            gu=self._usage(db,'group_id',c['group_id'],now)
            ku=self._usage(db,'connection_id',cid,now)
            if self._fits(gu,self.config['groups'][c['group_id']]['limits'],tokens) and self._fits(ku,c['limits'],tokens):
                candidates.append((ku['concurrency'],ku['rpd'],cid,c))
        if not candidates:return None
        _,_,cid,c=min(candidates,key=lambda x:x[:3])
        return cid,c

    def reject(self,lease_id,evidence):
        """Record a structured rejection from the HTTP transport; no dispatch."""
        from .cp07_api_rejection import valid
        require_id(lease_id)
        need(valid(evidence),'POOL_REJECTION_EVIDENCE_REQUIRED')
        with self._tx() as db:
            now=self._time(db)
            row=db.execute('SELECT * FROM leases WHERE lease_id=?',(lease_id,)).fetchone()
            need(row is not None and row['state']=='SEND_CLAIMED' and row['provider']==evidence.provider,
                 'POOL_REJECTION_BOUNDARY_NO_RESEND')
            db.execute('INSERT INTO rejections VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       tuple(row[k] for k in ('lease_id','project_id','task_id','provider','group_id','connection_id',
                                             'model_id','payload_sha256','plan_sha256'))+
                       (now,row['reserved_tokens'],evidence.status,evidence.code,evidence.retry_after_sec))
            db.execute("UPDATE leases SET state='SAFE_REJECTED',quota_at=? WHERE lease_id=?",(now,lease_id))
            if evidence.code=='AUTH_REJECTED':
                db.execute("UPDATE health SET state='REVOKED',until_time=0 WHERE connection_id=? AND state NOT IN ('DISABLED')",(row['connection_id'],))
            else:
                ids=[k for k,v in self.config['connections'].items() if v['group_id']==row['group_id']]
                state='COOLDOWN' if evidence.retry_after_sec else 'QUOTA_EXHAUSTED'
                until=now+evidence.retry_after_sec if evidence.retry_after_sec else 0
                for cid in ids:
                    # Do not shorten a prior cooldown or clear an auth/disabled state.
                    db.execute("""UPDATE health SET state=?,until_time=? WHERE connection_id=?
                               AND state NOT IN ('DISABLED','REVOKED','QUOTA_EXHAUSTED')
                               AND (state!='COOLDOWN' OR ?='QUOTA_EXHAUSTED' OR until_time<=?)""",(state,until,cid,state,until))
            return dict(db.execute('SELECT * FROM leases WHERE lease_id=?',(lease_id,)).fetchone())

    def retry_rejected(self,lease_id):
        """Allocate a different key only after durable safe rejection.
        Same provider/model/payload/policy. Bounded, atomic, no implicit resend.
        """
        require_id(lease_id)
        with self._tx() as db:
            now=self._time(db)
            row=db.execute('SELECT * FROM leases WHERE lease_id=?',(lease_id,)).fetchone()
            need(row is not None and row['state']=='SAFE_REJECTED' and row['project_id']!=PROBE_PROJECT,'POOL_RETRY_BOUNDARY_NO_RESEND')
            prior=db.execute('SELECT * FROM rejections WHERE project_id=? AND task_id=? ORDER BY rowid',
                             (row['project_id'],row['task_id'])).fetchall()
            need(bool(prior) and prior[-1]['lease_id']==lease_id and all(
                 all(x[k]==row[k] for k in ('provider','model_id','payload_sha256','plan_sha256')) for x in prior),
                 'POOL_REJECTION_HISTORY_MISMATCH')
            need(len(prior)<MAX_ATTEMPTS,'POOL_RETRY_LIMIT')
            chosen=self._choose(db,row['provider'],row['model_id'],row['reserved_tokens'],now,
                                {x['connection_id'] for x in prior},
                                {x['group_id'] for x in prior if x['code']=='GROUP_QUOTA_REJECTED'})
            if chosen is None:return None
            cid,c=chosen
            lid='LEASE_'+digest({'project':row['project_id'],'task_id':row['task_id'],'attempt':len(prior)+1})[:48]
            db.execute("""UPDATE leases SET lease_id=?,group_id=?,connection_id=?,reserved_at=?,quota_at=?,
                       accounted_tokens=reserved_tokens,state='RESERVED' WHERE lease_id=?""",(lid,c['group_id'],cid,now,now,lease_id))
            return dict(db.execute('SELECT * FROM leases WHERE lease_id=?',(lid,)).fetchone())

    def transition(self,lease_id,state,*,actual_tokens=None):
        require_id(lease_id)
        allowed={'RESERVED':{'SEND_CLAIMED','CANCELLED'},'SEND_CLAIMED':{'COMPLETED','FAILED_CONFIRMED','UNKNOWN'}}
        with self._tx() as db:
            now=self._time(db)
            row=db.execute('SELECT * FROM leases WHERE lease_id=?',(lease_id,)).fetchone()
            need(row is not None and state in allowed.get(row['state'],set()),'POOL_LEASE_TRANSITION_NO_RESEND')
            if actual_tokens is not None:
                need(state=='COMPLETED' and type(actual_tokens) is int and 0<=actual_tokens<=10**9,'POOL_ACTUAL_TOKENS_INVALID')
            if state=='SEND_CLAIMED':
                # No paid dispatch after key was disabled/health changed.
                h=db.execute('SELECT state FROM health WHERE connection_id=?',(row['connection_id'],)).fetchone()
                ready=(self._probe_health_ok(db,row['connection_id'],now) if row['project_id']==PROBE_PROJECT else
                       h is not None and h['state']=='READY' and self.config['connections'][row['connection_id']]['enabled'])
                need(ready,'POOL_NOT_READY_BEFORE_SEND')
            tokens=row['reserved_tokens'] if actual_tokens is None else actual_tokens
            if state=='CANCELLED':tokens=0
            db.execute('UPDATE leases SET state=?,accounted_tokens=?,quota_at=? WHERE lease_id=?',(state,tokens,now,lease_id))
            return dict(db.execute('SELECT * FROM leases WHERE lease_id=?',(lease_id,)).fetchone())

    def finish_probe(self,lease_id,*,passed,actual_tokens=None):
        """Atomically commit probe result and health, never release UNKNOWN."""
        need(type(passed) is bool,'POOL_PROBE_RESULT')
        need(actual_tokens is None or (type(actual_tokens) is int and 0<=actual_tokens<=10**9),'POOL_ACTUAL_TOKENS_INVALID')
        require_id(lease_id)
        with self._tx() as db:
            now=self._time(db)
            row=db.execute('SELECT * FROM leases WHERE lease_id=?',(lease_id,)).fetchone()
            need(row is not None and row['project_id']==PROBE_PROJECT and row['state']=='SEND_CLAIMED','POOL_PROBE_BOUNDARY')
            state='COMPLETED' if passed else 'FAILED_CONFIRMED'
            tokens=row['reserved_tokens'] if actual_tokens is None else actual_tokens
            db.execute('UPDATE leases SET state=?,accounted_tokens=?,quota_at=? WHERE lease_id=?',(state,tokens,now,lease_id))
            if passed and self._probe_health_ok(db,row['connection_id'],now):
                db.execute("UPDATE health SET state='READY',until_time=0 WHERE connection_id=?",(row['connection_id'],))
            elif not passed:
                db.execute("UPDATE health SET state='UNVERIFIED',until_time=0 WHERE connection_id=? AND state='READY'",(row['connection_id'],))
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
            jobs=[dict(x) for x in db.execute("SELECT project_id,task_id,task,provider,group_id,connection_id,model_id,state,reserved_at FROM leases WHERE state IN ('RESERVED','SEND_CLAIMED','UNKNOWN') ORDER BY reserved_at,lease_id LIMIT 201")]
            return {'jobs':jobs[:200],'jobs_truncated':len(jobs)>200,'schema':'CP07_DIRECT_API_POOL_V1','config_sha256':self.config_sha256,'as_of':now,
                    'quota_source':'LOCAL_RESERVATIONS_ONLY',
                    'providers':{p:{'usage':self._usage(db,'provider',p,now),'limits':v} for p,v in self.config['providers'].items()},
                    'groups':{g:{'usage':self._usage(db,'group_id',g,now),'limits':v['limits']} for g,v in self.config['groups'].items()},
                    'connections':connections}
