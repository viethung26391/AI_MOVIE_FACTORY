"""No-credit tests for corrected scheduler and pool evidence."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock,patch
from app import muse_pool_diagnostics as pd, muse_direct_connection as d, muse_movie_pilot as pilot, muse_master_live as m

class PoolDiagnosticsTests(unittest.TestCase):
    def row(self,**extra):
        return {"account_id":"m1","state":"SESSION_OK_RECORDED","busy":False,"cooldown_remaining_sec":0,"job_id":None,**extra}
    def test_old_unverified_is_not_confirmed_active(self):
        pool={"state":"OBSERVED","accounts":[self.row(account_id=str(i)) for i in range(10)]}
        x=pd.metrics(pool,{"local_active":0,"uncertain":20})
        self.assertEqual(x["capacity"],10)
        self.assertEqual(x["uncertain"],20)
        self.assertEqual(pd.metrics(pool,{"local_active":15,"uncertain":20})["capacity"],0)
    def test_missing_fields_and_known_ineligible(self):
        for row,reason in [(self.row(busy=None),"BUSY_UNKNOWN"),(self.row(cooldown_remaining_sec=None),"COOLDOWN_UNKNOWN"),(self.row(eligible=False),"PROVIDER_INELIGIBLE"),(self.row(job_field_invalid=True),"JOB_ID_UNKNOWN"),(self.row(cooldown_remaining_sec=5),"COOLDOWN")]:
            self.assertEqual(pd.account_reason(row),reason)
        self.assertEqual(pd.account_reason(self.row(cooldown_remaining_sec=None,eligible=True)),"READY")
        self.assertEqual(pd.metrics({"state":"UNAVAILABLE","accounts":[]},{"local_active":0})["capacity"],0)
        self.assertEqual(pd.metrics({"state":"OBSERVED","accounts":[self.row()]},{"local_active":0,"scan_errors":1})["capacity"],0)
    def test_explicit_current_id_and_numeric_cooldown(self):
        fake=Mock();fake.pool_health.return_value={"accounts":[self.row(busy="false",cooldown_remaining_sec="0",current_job_id=None,job_id="historical")]}
        with patch.object(d,"_config",fake):
            p=d.pool_snapshot()
        self.assertEqual(p["state"],"OBSERVED")
        self.assertEqual(pd.account_reason(p["accounts"][0]),"READY")
    def test_local_registry_keeps_uncertain_attempt(self):
        with TemporaryDirectory() as td:
            base=Path(td).resolve();root=base/("muse-direct-"+"a"*24);root.mkdir()
            task="master-"+"b"*40
            m.save_jobs(root,{"CHAR":{"task":task,"state":"SUBMISSION_UNVERIFIED"}})
            (root/(task+".submit.json")).write_text("{}")
            r=pd.load_summary(base)
            self.assertEqual((r["local_active"],r["uncertain"],r["scan_errors"]),(0,1,0))
            self.assertTrue((root/(task+".submit.json")).exists())
            self.assertEqual(m.jobs(root)["CHAR"]["state"],"SUBMISSION_UNVERIFIED")
if __name__=="__main__":unittest.main()
