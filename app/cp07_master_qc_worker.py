"""Independent Master QC with exact candidate identity and read-only database.
The coordinator alone selects assets; the Gateway alone owns account leases.
"""
from pathlib import Path
import sqlite3
from .storage import Store
from .hf15_auto import MuseTransport
from .cp07_ufs_auto_master import review_candidate
from .cp07_unified_router import RouteError

def review_batch(db,pid,slot,candidates,client,stop):
    local=Store.__new__(Store)
    local.path=Path(db)
    local.db=sqlite3.connect(local.path.resolve().as_uri()+'?mode=ro',uri=True)
    local.db.row_factory=sqlite3.Row
    local.db.execute('PRAGMA query_only=ON')
    local.db.execute('PRAGMA busy_timeout=5000')
    try:
        muse=MuseTransport(client,scope=pid+'/UFS_MASTER_REVIEW',stop=stop)
        for asset in candidates:
            if stop.is_set():return 'UNCERTAIN',None
            verdict=review_candidate(local,pid,slot,asset,muse,stop)
            if verdict['decision']=='USE':return 'USE',asset['asset_id']
            if verdict['decision']=='UNCERTAIN':return 'UNCERTAIN',None
        return 'REPAIR',None
    finally:
        local.db.close()
        client.session.close()

class NoSend:
    def run(self,*args,**kwargs):
        raise RouteError('MASTER_QC_EVIDENCE_MISSING_NO_RESEND')

def verify_use(store,pid,slot,candidates,aid,stop):
    if stop.is_set():return 'UNCERTAIN'
    from . import native
    current=native.get_slot(store,pid,slot['slot_id'])
    if current!=slot:raise RouteError('MASTER_QC_SLOT_CHANGED')
    asset=next((a for a in candidates if a['asset_id']==aid),None)
    if asset is None:raise RouteError('MASTER_QC_CANDIDATE_CHANGED')
    verdict=review_candidate(store,pid,current,asset,NoSend(),stop)
    if verdict['decision']!='USE':raise RouteError('MASTER_QC_USE_EVIDENCE_REQUIRED')
    native.select_candidate(store,pid,current['slot_id'],aid)
    return 'USE'


def verify_repair(store,pid,slot,candidates,stop):
    from . import native
    if stop.is_set():return 'UNCERTAIN'
    current=native.get_slot(store,pid,slot['slot_id'])
    if current!=slot or not candidates:raise RouteError('MASTER_QC_SLOT_CHANGED')
    for asset in candidates:
        if review_candidate(store,pid,current,asset,NoSend(),stop)['decision']!='REPAIR':
            raise RouteError('MASTER_QC_REPAIR_EVIDENCE_REQUIRED')
    return 'REPAIR'
