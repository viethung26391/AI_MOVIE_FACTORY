"""SDK-spy fixtures; no network or provider generation."""
import hashlib
import tempfile
import unittest
from pathlib import Path
from app.cp07_hub_boundary import HubNotReady, inspect_movie_center, stage_center_file, recover_center_muse


class SDK:
    base = 'http://127.0.0.1:18702'
    def __init__(self):
        self.tool = 'movie'
        self.calls = []
        self.uploads = []
        self.data = b'fake-media'
        self.manifest = {'project':'film', 'provider':'muse', 'task_id':'task_1',
                         'kind':'video', 'state':'MEDIA_VERIFIED',
                         'logical_name':'clip.mp4', 'mime':'video/mp4',
                         'sha256':hashlib.sha256(self.data).hexdigest(),
                         'size_bytes':len(self.data)}
        self.ack = True

    def inspect(self):
        return {'health':{'tool_id':self.tool}, 'capabilities':{'providers':{'muse':{},'flow':{}}}}

    def monitor(self):
        return {'tool_id':self.tool, 'hub_status':'ONLINE'}

    def contract(self):
        return {'contract_version':'1.1-staging', 'dispatch_enabled':False,'production_ready':False}

    def media_uploads(self, project):
        return {'project':project,'uploads':self.uploads}

    def media_upload(self, project, upload_id, source, mime):
        self.calls.append('upload')
        data = source.read_bytes()
        m = {'project':project,'upload_id':upload_id,'logical_name':source.name,'mime':mime,
             'size_bytes':len(data),'sha256':hashlib.sha256(data).hexdigest(),
             'state':'BYTES_VERIFIED','provider_input_verified':False}
        self.uploads.append(m)
        return m

    def media_download_staged(self, *args):
        raise AssertionError('unexpected staging download')

    def muse_assets(self, project):
        return {'project':project,'items':[self.manifest]}

    def muse_download(self, project, task, root, relative):
        self.calls.append('download')
        p = root / relative
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(self.data)
        return {'task_id':task,'kind':'MUSE_VERIFIED_RESULT','relative_path':relative,
                'sha256':self.manifest['sha256'],'size_bytes':self.manifest['size_bytes'],
                'acknowledged':self.ack}

    def submit(self, *args):
        raise AssertionError('provider generation prohibited')


class CenterTransferTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.sdk = SDK()
        self.source = self.root / 'prompt.txt'
        self.source.write_text('A short film', encoding='utf-8')
        self.sha = hashlib.sha256(self.source.read_bytes()).hexdigest()

    def stage(self, relative='prompt.txt', expected=None):
        return stage_center_file(self.sdk, 'film', self.root, relative,
                                 expected_sha256=self.sha if expected is None else expected)

    def recover(self):
        return recover_center_muse(self.sdk, 'film', 'task_1', self.root, expected_kind='video')

    def test_observe_not_dispatch(self):
        info = inspect_movie_center(self.sdk)
        self.assertFalse(info['generation_authorized'])
        self.assertFalse(info['dispatch_enabled'])
        self.assertTrue(info['staging_methods'])
        self.assertEqual(self.sdk.calls, [])

    def test_wrong_tool(self):
        self.sdk.tool = 'aff'
        with self.assertRaises(HubNotReady):
            self.stage()
        self.assertEqual(self.sdk.calls, [])

    def test_wrong_port(self):
        self.sdk.base = 'http://127.0.0.1:18708'
        with self.assertRaises(HubNotReady):
            inspect_movie_center(self.sdk)

    def test_stage_reuses_id(self):
        a,b = self.stage(),self.stage()
        self.assertEqual(a['upload_id'], b['upload_id'])
        self.assertTrue(b['reused'])
        self.assertEqual(self.sdk.calls,['upload'])
        self.assertFalse(a['provider_input_verified'])

    def test_bad_hash(self):
        with self.assertRaises(HubNotReady):
            self.stage(expected='a'*64)
        self.assertEqual(self.sdk.calls,[])

    def test_traversal(self):
        for path in ('../prompt.txt','/prompt.txt','x/../prompt.txt','x\\prompt.txt','CON.txt'):
            with self.subTest(path=path), self.assertRaises(HubNotReady):
                self.stage(path)
        self.assertEqual(self.sdk.calls,[])

    def test_conflicting_receipt(self):
        self.stage()
        self.sdk.uploads[0]['size_bytes'] += 1
        with self.assertRaises(HubNotReady):
            self.stage()
        self.assertEqual(self.sdk.calls,['upload'])

    def test_muse_recovery(self):
        r = self.recover()
        self.assertEqual(Path(r['path']).read_bytes(),self.sdk.data)
        self.assertTrue(r['acknowledged'])
        self.assertTrue(r['qc_required'])
        self.assertFalse(r['new_generation'])

    def test_wrong_project_manifest(self):
        self.sdk.manifest['project'] = 'other'
        with self.assertRaises(HubNotReady):
            self.recover()
        self.assertEqual(self.sdk.calls,[])

    def test_wrong_kind(self):
        self.sdk.manifest['kind'] = 'image'
        with self.assertRaises(HubNotReady):
            self.recover()
        self.assertEqual(self.sdk.calls,[])

    def test_missing_ack(self):
        self.sdk.ack = False
        with self.assertRaises(HubNotReady):
            self.recover()

    def test_corrupt_download(self):
        self.sdk.data = b'wrong-data'
        with self.assertRaises(HubNotReady):
            self.recover()

    def test_no_overwrite(self):
        r = self.recover()
        Path(r['path']).write_bytes(b'conflict')
        with self.assertRaises(HubNotReady):
            self.recover()
        self.assertEqual(self.sdk.calls,['download'])

if __name__ == '__main__':
    unittest.main()
