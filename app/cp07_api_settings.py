"""P5A: local Settings service; no network, no READY inference.

Vault and pool writes have separate durability boundaries. A failed sync
leaves a detectable mismatch, never a plaintext fallback. Recovery is
explicit: preserve stored caps and fill new scopes with conservative defaults.
"""
from copy import deepcopy
from .cp07_pool_config import PoolConfiguration
from .cp07_api_pool import DirectApiPool,normalize_config,limits,need
from .cp07_api_vault import meta,valid_key,MAX_CONNECTIONS,MAX_RETIRED
from .cp07_unified_router import digest,require_id

def default_limits():
    # Local concurrency only; None means no configured local budget, not
    # unlimited provider quota. New connections remain UNVERIFIED.
    return dict(concurrency=1,rpm=None,rpd=None,tpm=None,tpd=None)

class ApiSettings:
    def __init__(self,home,*,configuration=None):
        self.service=configuration or PoolConfiguration(home)
        from pathlib import Path
        need(self.service.home==Path(home).resolve(),'POOL_CONFIG_HOME_MISMATCH')
        self.vault=self.service.vault

    def _pool(self):
        if not self.service.path.exists():return None
        return DirectApiPool(self.service.home,self.service._stored(),**self.service.kw)

    def _state(self,obj,pool):
        snap=self.vault._public(obj)
        config=deepcopy(pool.config) if pool else {'providers':{},'groups':{},'connections':{}}
        binding=pool.binding() if pool else None
        synced=(binding is not None and binding['vault_sha256']==digest(snap))
        if synced:
            self.service._match(config,snap)
        return {'vault':snap,'config':config,'binding':binding,'synced':synced,
                'pool':pool.snapshot() if pool else None}

    def snapshot(self):
        with self.vault._lock():
            return self._state(self.vault._read(),self._pool())

    def _check(self,obj,pool,revision,binding):
        self.vault._revision(obj,revision)
        need((pool.binding() if pool else None)==binding,'POOL_BINDING_CONFLICT')
        if pool:
            with pool._tx() as db:
                need(not db.execute("SELECT 1 FROM leases WHERE state IN ('RESERVED','SEND_CLAIMED') LIMIT 1").fetchone(),
                     'POOL_INFLIGHT_CONFIG_BUSY')

    def _derive(self,obj,pool):
        c=deepcopy(pool.config) if pool else {'providers':{},'groups':{},'connections':{}}
        for cid,m in self.vault._public(obj)['connections'].items():
            p=m['provider'];g=m['group_id']
            c['providers'].setdefault(p,default_limits())
            c['groups'].setdefault(g,{'provider':p,'limits':default_limits()})
            need(c['groups'][g]['provider']==p,'POOL_GROUP_REASSIGN_FORBIDDEN')
            row=c['connections'].setdefault(cid,{'provider':p,'group_id':g,'model_id':m['model_id'],
                                                   'enabled':m['enabled'],'limits':default_limits()})
            need(all(row[k]==m[k] for k in ('provider','group_id','model_id')),'POOL_CONNECTION_REASSIGN_FORBIDDEN')
            row['enabled']=m['enabled']
        for cid in set(c['connections'])-set(obj['connections']):
            need(cid in obj['retired'],'POOL_VAULT_SELECTION_MISMATCH')
            c['connections'][cid]['enabled']=False
        if not c['connections']:return c
        c=normalize_config(c);self.service._match(c,self.vault._public(obj));return c

    def _commit(self,obj,pool,config,*,write_vault):
        if not config['connections']:
            return self._state(obj,pool)
        # Validate everything before changing either durable store.
        config=normalize_config(config);self.service._match(config,self.vault._public(obj))
        if write_vault:self.vault._write(obj)
        try:
            if pool is None:pool=DirectApiPool(self.service.home,config,**self.service.kw)
            pool.reconfigure(config,vault_sha256=digest(self.vault._public(obj)))
        except Exception:
            raise ValueError('POOL_SYNC_REQUIRED_AFTER_SAVE · Kho Key có thể đã lưu; tải lại và Đồng bộ.') from None
        return self._state(obj,DirectApiPool(self.service.home,config,**self.service.kw))

    def mutate(self,action,*,revision,binding,cid='',key=None,metadata=None,enabled=None,scope=None,scope_id=None,budget=None):
        """Explicit CAS, one operation. Never accepts key data for other actions."""
        with self.vault._lock():
            obj=self.vault._read();pool=self._pool();self._check(obj,pool,revision,binding)
            if action!='sync':
                need(pool is None or pool.binding()['vault_sha256']==digest(self.vault._public(obj)),
                     'POOL_VAULT_SYNC_REQUIRED')
            changed=False
            if action=='add':
                require_id(cid)
                need(cid not in obj['connections'] and cid not in obj['retired'],'VAULT_CONNECTION_ID_USED')
                need(valid_key(key),'VAULT_KEY_INVALID')
                need(all(row['key']!=key for row in obj['connections'].values()),'VAULT_DUPLICATE_KEY')
                need(len(obj['connections'])<MAX_CONNECTIONS,'VAULT_CAPACITY')
                m=meta(**metadata);need(not m['enabled'],'VAULT_NEW_KEY_DISABLED')
                obj['connections'][cid]={'metadata':m,'key':key};changed=True
            elif action=='enable':
                require_id(cid);need(type(enabled) is bool and cid in obj['connections'],'VAULT_CONNECTION_NOT_FOUND')
                m=obj['connections'][cid]['metadata']
                if m['enabled']!=enabled:m['enabled']=enabled;changed=True
            elif action=='retire':
                require_id(cid);need(cid in obj['connections'],'VAULT_CONNECTION_NOT_FOUND')
                need(not obj['connections'][cid]['metadata']['enabled'],'VAULT_DISABLE_FIRST')
                need(len(obj['retired'])<MAX_RETIRED,'VAULT_CAPACITY')
                del obj['connections'][cid];obj['retired'].append(cid);changed=True
            elif action not in ('sync','limits'):
                raise ValueError('POOL_SETTINGS_ACTION_INVALID')
            if changed:obj['revision']+=1
            config=self._derive(obj,pool)
            if action=='limits':
                need(scope in ('providers','groups','connections') and scope_id in config[scope],'POOL_SCOPE')
                value=limits(budget)
                if scope=='providers':config[scope][scope_id]=value
                else:config[scope][scope_id]['limits']=value
            return self._commit(obj,pool,config,write_vault=changed)
