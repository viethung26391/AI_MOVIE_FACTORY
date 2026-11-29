"""Database-bound identity and read-only idempotency lookup for local clients."""
import uuid
from contextlib import closing

def ensure_identity(db):
    db.execute('CREATE TABLE IF NOT EXISTS gateway_identity (singleton INTEGER PRIMARY KEY CHECK(singleton=1), id TEXT NOT NULL)')
    db.execute('INSERT OR IGNORE INTO gateway_identity VALUES(1,?)',(uuid.uuid4().hex,))
    return db.execute('SELECT id FROM gateway_identity WHERE singleton=1').fetchone()[0]

def lookup_idem(connect,idem):
    with closing(connect()) as db:
        row=db.execute('SELECT id,account,model,project,kind,state,created,updated,error FROM jobs WHERE idem=?',(idem,)).fetchone()
        return dict(row) if row else None
