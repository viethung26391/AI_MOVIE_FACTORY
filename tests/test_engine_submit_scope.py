import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from test_center_engine_media import FakeSDK
from app.center_engine_media import (MovieCenterMedia, CenterMediaBlocked, engine_backend,
    engine_prepare_media, engine_submit_media, engine_lookup_media)


class EngineSubmitScope(unittest.TestCase):
    key = 'J_0123456789AB'

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.sdk = FakeSDK(self.root)
        self.port = MovieCenterMedia(self.sdk, self.root, project='film1',
            image_options_by_size={'16:9':{'fixture_option':'verified_value'}})

    def submit(self, kind='video', size='16:9', project='film1', refs=(), allow_refs=True):
        return engine_submit_media(self.port,project,self.key,kind,'prompt',refs,size,5,
                                   allow_refs=allow_refs,center_only=True)

    def test_video_options_preserved(self):
        self.assertEqual(self.submit()['status'],'started')
        row = self.port._row('task',self.port.task_id(self.key))
        import json
        self.assertEqual(json.loads(row['request'])['duration'],5)
        self.assertEqual(json.loads(row['request'])['size'],'16:9')

    def test_image_mapping_exact(self):
        self.submit('image')
        import json
        row = self.port._row('task',self.port.task_id(self.key))
        self.assertEqual(json.loads(row['request'])['image_options'],{'fixture_option':'verified_value'})

    def test_image_mapping_required(self):
        with self.assertRaisesRegex(CenterMediaBlocked,'IMAGE_OPTIONS_UNVERIFIED'):
            self.submit('image','9:16')
        self.assertEqual(self.sdk.calls,[])

    def test_center_only_no_legacy(self):
        with self.assertRaises(CenterMediaBlocked):
            engine_backend(object(),'film1',center_only=True)

    def test_wrong_project(self):
        with self.assertRaisesRegex(CenterMediaBlocked,'PROJECT_SCOPE'):
            self.submit(project='other')
        self.assertEqual(self.sdk.calls,[])

    def test_reference_approval(self):
        with self.assertRaisesRegex(CenterMediaBlocked,'APPROVAL'):
            self.submit(refs=[{'local_path':'x','sha256':'a'*64}],allow_refs=False)
        self.assertEqual(self.sdk.calls,[])

    def test_lookup_exact_job(self):
        r = self.submit()
        j = {'project_id':'film1','id':self.key,'kind':'video','provider_jobid':r['id']}
        self.assertEqual(engine_lookup_media(self.port,j,center_only=True)['id'],r['id'])
        self.assertEqual(self.sdk.calls.count('submit'),1)

    def test_lookup_wrong_local_job(self):
        r = self.submit()
        j = {'project_id':'film1','id':'J_0123456789AC','kind':'video','provider_jobid':r['id']}
        with self.assertRaisesRegex(CenterMediaBlocked,'LOCAL_JOB_MISMATCH'):
            engine_lookup_media(self.port,j,center_only=True)
        self.assertEqual(self.sdk.calls,['submit'])

    def test_lookup_unknown_no_resend(self):
        j = {'project_id':'film1','id':self.key,'kind':'video','provider_jobid':''}
        with self.assertRaisesRegex(CenterMediaBlocked,'NO_RESEND'):
            engine_lookup_media(self.port,j,center_only=True)
        self.assertEqual(self.sdk.calls,[])

    def test_legacy_compatibility(self):
        class Legacy:
            def image(self,prompt,**kwargs):
                return kwargs
        r = engine_submit_media(Legacy(),'film1',self.key,'image','prompt',[], '16:9',0,
                                allow_refs=True,center_only=False)
        self.assertEqual(r,{'references':[],'size':'16:9','idempotency_key':self.key})

if __name__ == '__main__':
    unittest.main()
