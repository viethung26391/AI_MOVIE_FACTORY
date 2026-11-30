"""P2B: durable reviewed model-task evidence, not remote attestation.

Existing unified receipts prove local result integrity, not live execution,
provider reasoning, exact outbound size, or creative acceptance. Those
additional facts must be explicitly reviewed by an operator. This registry
never promotes a completed receipt or health probe automatically. No I/O to AI.
"""
from pathlib import Path
import time
from filelock import FileLock
from . import gpt_gateway_link as link
from .cp07_model_selection import acceptance,identity,stamp,age_ok,EVIDENCE_MAX_AGE,recommend
from .cp07_unified_router import require_id,digest,plan_route
from .cp07_intelligence import require
from .cp07_api_pool import PROBE_PROJECT

SCHEMA='CP07_MODEL_REGISTRY_V1'
MAX_RECORDS=10000

class ModelRegistry:
    def __init__(self,home,*,clock=time.time):
        self.home=Path(home).resolve();self.clock=clock
        self.path=self.home/'hf16'/'model_capability_registry_v1.json'
        self.path.parent.mkdir(parents=True,exist_ok=True)

    def _now(self):
        n=self.clock()
        require(type(n) in (int,float) and 0<=n<10**11,'MODEL_REGISTRY_CLOCK')
        return int(n)

    def _lock(self):
        return FileLock(str(self.path)+'.lock',timeout=5)

    @staticmethod
    def _empty():
        return {'schema':SCHEMA,'revision':0,'records':{},'revoked':{}}

    @staticmethod
    def _row(body):
        return {**body['acceptance'],'evidence_sha256':digest(body)}

    def _load(self):
        if not self.path.exists():return self._empty()
        obj=link.load(self.path)
        require(isinstance(obj,dict) and set(obj)==set(self._empty())|{'sha256'},'MODEL_REGISTRY_SCHEMA')
        body={k:v for k,v in obj.items() if k!='sha256'}
        require(body['schema']==SCHEMA and type(body['revision']) is int and body['revision']>=0 and
                digest(body)==obj['sha256'],'MODEL_REGISTRY_INTEGRITY')
        records=body['records'];revoked=body['revoked']
        require(isinstance(records,dict) and len(records)<=MAX_RECORDS and isinstance(revoked,dict) and
                set(revoked)<=set(records),'MODEL_REGISTRY_RECORDS')
        for rid,row in records.items():
            require(isinstance(row,dict) and set(row)=={'project_id','task_id','receipt_sha256','result_sha256',
                    'acceptance','reviewed_at','transport_evidence_sha256','review_basis'},'MODEL_REGISTRY_RECORD')
            require(rid==self.record_id(row['project_id'],row['task_id']),'MODEL_REGISTRY_IDENTITY')
            require(row['review_basis']=='OPERATOR_ATTESTED_LOCAL_RECEIPT' and stamp(row['reviewed_at']),
                    'MODEL_REGISTRY_REVIEW')
            require(all(isinstance(row[k],str) and link.SHA.fullmatch(row[k]) for k in
                        ('receipt_sha256','result_sha256','transport_evidence_sha256')),'MODEL_REGISTRY_HASH')
            a=self._row(row);acceptance(a)
            require(a['source'] in ('LIVE_TASK_ACCEPTANCE','OFFLINE_FIXTURE') and
                    a['observed_at']<=row['reviewed_at'],'MODEL_REGISTRY_REVIEW')
        for rid,rev in revoked.items():
            require(isinstance(rev,dict) and set(rev)=={'at','reason'} and stamp(rev['at']) and
                    rev['reason'] in ('INVALID_EVIDENCE','MODEL_CHANGED','OPERATOR_REVOKED'),
                    'MODEL_REGISTRY_REVOCATION')
        return body

    def _save(self,body):
        link.save(self.path,dict(body,sha256=digest(body)))

    @staticmethod
    def record_id(project_id,task_id):
        require_id(project_id);require_id(task_id)
        require(project_id!=PROBE_PROJECT,'MODEL_REGISTRY_HEALTH_NOT_ACCEPTANCE')
        return 'CAP_'+digest({'project_id':project_id,'task_id':task_id})[:48]

    def inspect_completion(self,project_id,task_id):
        """Read exact existing local result under its router receipt lock."""
        self.record_id(project_id,task_id)
        root=self.home/'hf16'/project_id/'unified_text_v1'
        path=root/(task_id+'.json');result=root/(task_id+'.result.json')
        require(root.resolve()==root and path.resolve()==path and result.resolve()==result,
                'MODEL_REGISTRY_SOURCE_SCOPE')
        require(path.is_file() and result.is_file(),'MODEL_REGISTRY_SOURCE_MISSING')
        with FileLock(str(path)+'.lock',timeout=3):
            rec=link.load(path);value=link.load(result)
            require(isinstance(rec,dict) and rec.get('schema')=='CP07_UNIFIED_TEXT_V1' and
                    rec.get('task_id')==task_id and rec.get('state')=='COMPLETED',
                    'MODEL_REGISTRY_COMPLETION_REQUIRED')
            require(isinstance(value,dict) and digest(value)==rec.get('result_sha256'),
                    'MODEL_REGISTRY_RESULT_INTEGRITY')
            plan=rec.get('plan')
            require(isinstance(plan,dict),'MODEL_REGISTRY_PLAN')
            exact=plan_route(plan['mode'],plan['task'],enabled_providers=plan['selected'],priority=plan['order'])
            require(exact==plan and plan['kind']=='TEXT' and rec.get('provider') in plan['order'],
                    'MODEL_REGISTRY_PLAN')
            model={'provider':rec.get('provider'),'model_id':rec.get('model_id'),'connection_id':rec.get('connection_id')}
            identity(model)
            return dict(model,task=plan['task'],project_id=project_id,task_id=task_id,
                        receipt_sha256=digest(rec),result_sha256=digest(value))

    def register_review(self,project_id,task_id,*,expected_revision,expected_receipt_sha256,
                        expected_result_sha256,source,observed_at,input_bytes,output_budget_tokens,
                        requested_reasoning,applied_reasoning,transport_evidence_sha256,
                        task_accepted,live_confirmed=False):
        """Explicit operator review, no automatic live promotion.

        The external transport evidence digest is a reference supplied by the
        reviewer, not a verified artifact in this checkpoint. Reviewers must
        confirm exact outbound size, requested cap, effort and live execution.
        Original source is retained by its owning project; no prompt/result
        or API key is copied to the registry. One immutable record per task.
        """
        rid=self.record_id(project_id,task_id)
        require(task_accepted is True and type(live_confirmed) is bool,'MODEL_REGISTRY_REVIEW_REQUIRED')
        require(source in ('LIVE_TASK_ACCEPTANCE','OFFLINE_FIXTURE') and
                live_confirmed==(source=='LIVE_TASK_ACCEPTANCE'),'MODEL_REGISTRY_LIVE_ATTESTATION')
        require(isinstance(transport_evidence_sha256,str) and link.SHA.fullmatch(transport_evidence_sha256),
                'MODEL_REGISTRY_TRANSPORT_EVIDENCE')
        now=self._now()
        require(stamp(observed_at) and observed_at<=now,'MODEL_REGISTRY_OBSERVED_TIME')
        with self._lock():
            db=self._load()
            require(type(expected_revision) is int and expected_revision==db['revision'],'MODEL_REGISTRY_REVISION_CONFLICT')
            proof=self.inspect_completion(project_id,task_id)
            require(proof['receipt_sha256']==expected_receipt_sha256 and proof['result_sha256']==expected_result_sha256,
                    'MODEL_REGISTRY_SOURCE_CHANGED')
            row={'project_id':project_id,'task_id':task_id,
                 'receipt_sha256':proof['receipt_sha256'],'result_sha256':proof['result_sha256'],
                 'transport_evidence_sha256':transport_evidence_sha256,
                 'review_basis':'OPERATOR_ATTESTED_LOCAL_RECEIPT','reviewed_at':now,
                 'acceptance':{**{k:proof[k] for k in ('provider','model_id','connection_id','task')},
                               'source':source,'observed_at':observed_at,'input_bytes':input_bytes,
                               'output_budget_tokens':output_budget_tokens,'requested_reasoning':requested_reasoning,
                               'applied_reasoning':applied_reasoning}}
            acceptance(self._row(row))
            require(rid not in db['revoked'],'MODEL_REGISTRY_REVOKED')
            if rid in db['records']:
                old=db['records'][rid]
                require({k:v for k,v in old.items() if k!='reviewed_at'}==
                        {k:v for k,v in row.items() if k!='reviewed_at'},'MODEL_REGISTRY_IMMUTABLE_REVIEW')
                return {'record_id':rid,'revision':db['revision'],'acceptance':self._row(old)}
            require(len(db['records'])<MAX_RECORDS,'MODEL_REGISTRY_CAPACITY')
            db['records'][rid]=row;db['revision']+=1;self._save(db)
            return {'record_id':rid,'revision':db['revision'],'acceptance':self._row(row)}

    def revoke(self,record_id,*,expected_revision,reason='OPERATOR_REVOKED'):
        require_id(record_id)
        require(reason in ('INVALID_EVIDENCE','MODEL_CHANGED','OPERATOR_REVOKED'),'MODEL_REGISTRY_REVOCATION')
        with self._lock():
            db=self._load()
            require(type(expected_revision) is int and expected_revision==db['revision'],'MODEL_REGISTRY_REVISION_CONFLICT')
            require(record_id in db['records'],'MODEL_REGISTRY_NOT_FOUND')
            if record_id not in db['revoked']:
                db['revoked'][record_id]={'at':self._now(),'reason':reason};db['revision']+=1;self._save(db)
            return db['revision']

    def snapshot(self):
        """Revalidate source every time. Never refresh acceptance age on read."""
        with self._lock():
            db=self._load();now=self._now();rows=[]
            for rid,body in sorted(db['records'].items()):
                a=self._row(body)
                if rid in db['revoked']:state='REVOKED'
                elif not age_ok(a['observed_at'],now,EVIDENCE_MAX_AGE):state='STALE_OR_FUTURE'
                else:
                    try:
                        proof=self.inspect_completion(body['project_id'],body['task_id'])
                        same=all(proof[k]==body[k] for k in ('receipt_sha256','result_sha256')) and all(
                             proof[k]==a[k] for k in ('provider','model_id','connection_id','task'))
                        state=('LIVE_ATTESTED' if a['source']=='LIVE_TASK_ACCEPTANCE' else 'OFFLINE_ONLY') if same else 'SOURCE_CHANGED'
                    except Exception:state='SOURCE_UNAVAILABLE'
                rows.append({'record_id':rid,'state':state,'project_id':body['project_id'],'task_id':body['task_id'],
                             'reviewed_at':body['reviewed_at'],'acceptance':a,'review_basis':body['review_basis']})
            return {'schema':SCHEMA,'revision':db['revision'],'as_of':now,'records':rows,
                    'independent_transport_verification':False,'dispatch_authorized':False}

    def recommend(self,policy,task,approved,availability,*,accept_operator_attestations=False,**kwargs):
        require(type(accept_operator_attestations) is bool,'MODEL_REGISTRY_ATTESTATION_POLICY')
        snap=self.snapshot()
        rows=[x['acceptance'] for x in snap['records'] if x['state']=='LIVE_ATTESTED' and accept_operator_attestations]
        return recommend(policy,task,approved,rows,availability,now=snap['as_of'],**kwargs)
