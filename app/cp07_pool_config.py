"""P3B: explicitly synchronize encrypted vault metadata and durable quota scopes.

No key material goes into SQLite. Vault mutations and SQLite config commits
are separate transactions; a mismatch fails closed until explicitly synced.
The bound pool must be opened by this service before Studio dispatch in P4.
"""
import json
import sqlite3
from contextlib import closing,contextmanager
from pathlib import Path
from .cp07_api_pool import DirectApiPool,normalize_config,need
from .cp07_api_vault import ApiVault
from .cp07_unified_router import digest

class PoolConfiguration:
    def __init__(self,home,*,clock=None):
        self.home=Path(home).resolve();self.vault=ApiVault(self.home)
        self.path=self.home/'hf16'/'direct_api_pool_v1.sqlite'
        self.kw={} if clock is None else {'clock':clock}

    def _stored(self):
        need(self.path.is_file(),'POOL_NOT_CONFIGURED')
        try:
            with closing(sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True,timeout=5)) as db:
                row=db.execute('SELECT config,sha FROM meta WHERE id=1').fetchone()
            need(row is not None,'POOL_CONFIG_MISSING')
            config=normalize_config(json.loads(row[0]))
            need(digest(config)==row[1],'POOL_CONFIG_INTEGRITY')
            return config
        except Exception:raise ValueError('POOL_CONFIG_CANNOT_READ') from None

    @staticmethod
    def _match(config,snapshot):
        live=snapshot['connections'];retired=set(snapshot['retired_ids'])
        rows=config['connections']
        need(set(live)<=set(rows) and set(rows)<=set(live)|retired,'POOL_VAULT_SELECTION_MISMATCH')
        for cid,m in live.items():
            need(all(rows[cid][k]==m[k] for k in ('provider','group_id','model_id','enabled')),
                 'POOL_VAULT_METADATA_MISMATCH')
        need(all(not rows[cid]['enabled'] for cid in set(rows)-set(live)),'POOL_RETIRED_KEY_ENABLED')

    def synchronize(self,config,*,expected_vault_revision,expected_binding=None):
        """Explicit CAS. Pass the full retained config including tombstones."""
        config=normalize_config(config)
        with self.vault._lock():
            obj=self.vault._read();self.vault._revision(obj,expected_vault_revision)
            snap=self.vault._public(obj);self._match(config,snap)
            if self.path.exists():
                pool=DirectApiPool(self.home,self._stored(),**self.kw)
                need(expected_binding==pool.binding(),'POOL_BINDING_CONFLICT')
            else:
                need(expected_binding is None,'POOL_BINDING_CONFLICT')
                pool=DirectApiPool(self.home,config,**self.kw)
            pool.reconfigure(config,vault_sha256=digest(snap))
            return DirectApiPool(self.home,config,**self.kw)

    def open(self):
        with self.vault._lock():
            return self._open_locked()

    def _open_locked(self):
        snap=self.vault._public(self.vault._read())
        config=self._stored();self._match(config,snap)
        pool=DirectApiPool(self.home,config,**self.kw)
        need(pool.binding()['vault_sha256']==digest(snap),'POOL_VAULT_SYNC_REQUIRED')
        return pool

    @contextmanager
    def guard(self,pool):
        """Hold vault lock while preparing/claiming a lease, never during HTTP.

        A stale in-memory key set cannot cross the next send boundary.
        Actual integration with PoolEndpoint is P4.
        """
        with self.vault._lock():
            current=self._open_locked()
            need(pool.path==current.path and pool.binding()==current.binding(),'POOL_BINDING_CONFLICT')
            yield
