import unittest
from app.center_engine_media import recorded_job_backend, preserve_job_backend, engine_lookup_media, CenterMediaBlocked

class BackendBindingTests(unittest.TestCase):
    def test_old_unclassified(self):
        self.assertIsNone(recorded_job_backend({'response_json':'{}'}))

    def test_center_asset(self):
        self.assertEqual(recorded_job_backend({'asset_id':'center:abc:video:mp4'}),'HUB')

    def test_conflict_and_invalid(self):
        for row in ({'response_json':'[]'},{'response_json':'not json'},
                    {'response_json':'{"backend":"OTHER"}'},
                    {'response_json':'{"backend":"LEGACY"}','asset_id':'center:abc:video:mp4'}):
            with self.subTest(row=row):
                self.assertEqual(recorded_job_backend(row),'UNKNOWN')

    def test_bound_backend_survives_status(self):
        self.assertEqual(preserve_job_backend({'response_json':'{"backend":"HUB"}'},{'status':'started'}),{'backend':'HUB','status':'started'})

    def test_no_backend_mutation(self):
        with self.assertRaises(CenterMediaBlocked):
            preserve_job_backend({'response_json':'{"backend":"HUB"}'},{'backend':'LEGACY'})

    def test_no_mutation_on_malformed_evidence(self):
        with self.assertRaises(CenterMediaBlocked):
            preserve_job_backend({'response_json':'broken'},{'status':'started'})

    def test_legacy_compatibility(self):
        self.assertEqual(preserve_job_backend({'response_json':'{}'},{'status':'started'}),{'status':'started'})

    def test_hub_never_legacy_lookup(self):
        class Legacy:
            def job(self,*a):raise AssertionError('must not contact legacy')
        job={'project_id':'film1','provider_jobid':'abc','id':'J_0123456789AB','kind':'video','response_json':'{"backend":"HUB"}'}
        with self.assertRaisesRegex(CenterMediaBlocked,'BACKEND_MISMATCH'):
            engine_lookup_media(Legacy(),job,center_only=False)

    def test_corrupt_never_legacy_lookup(self):
        class Legacy:
            def job(self,*a):raise AssertionError('must not contact legacy')
        job={'project_id':'film1','provider_jobid':'abc','id':'J_0123456789AB','kind':'video','response_json':'bad'}
        with self.assertRaisesRegex(CenterMediaBlocked,'BACKEND_MISMATCH'):
            engine_lookup_media(Legacy(),job,center_only=False)
