import unittest
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from test_center_engine_media import FakeSDK
from app.center_engine_media import MovieCenterMedia, CenterMediaBlocked, engine_download_suffix


class EngineDownloadScope(unittest.TestCase):
    key = 'J_0123456789AB'

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.sdk = FakeSDK(self.root)
        self.port = MovieCenterMedia(self.sdk, self.root, project='film1')

    def completed(self, kind, ext):
        opts = {'size':'16:9','duration':5} if kind == 'video' else {}
        self.port.submit(self.key,kind,'prompt',approved=True,**opts)
        self.sdk.complete(self.port.task_id(self.key),ext)
        r = self.port.job_by_key(self.key,kind)
        return r['id'], r['result']['assets'][0]['assetId']

    def test_native_extensions(self):
        job, asset = self.completed('image','.jpg')
        self.assertEqual(engine_download_suffix(self.port,'film1',self.key,job,asset,'image',center_only=True),'.jpg')

    def test_legacy_extension_unchanged(self):
        self.assertEqual(engine_download_suffix(object(),'film1',self.key,'old','/v1/media/a','image'),'.png')

    def test_center_only_legacy_blocked(self):
        with self.assertRaises(CenterMediaBlocked):
            engine_download_suffix(object(),'film1',self.key,'old','/v1/media/a','image',center_only=True)

    def test_center_asset_cannot_use_legacy_client(self):
        job, asset = self.completed('video','.webm')
        with self.assertRaises(CenterMediaBlocked):
            engine_download_suffix(object(),'film1',self.key,job,asset,'video')

    def test_wrong_local_job(self):
        job, asset = self.completed('video','.mp4')
        with self.assertRaisesRegex(CenterMediaBlocked,'LOCAL_JOB_MISMATCH'):
            engine_download_suffix(self.port,'film1','J_0123456789AC',job,asset,'video',center_only=True)

    def test_wrong_project(self):
        job, asset = self.completed('video','.mp4')
        with self.assertRaisesRegex(CenterMediaBlocked,'PROJECT_SCOPE'):
            engine_download_suffix(self.port,'other',self.key,job,asset,'video')

    def test_wrong_asset_job(self):
        job, asset = self.completed('video','.mp4')
        with self.assertRaisesRegex(CenterMediaBlocked,'ASSET_JOB_MISMATCH'):
            engine_download_suffix(self.port,'film1',self.key,job,'center:'+'0'*32+':video:mp4','video')

    def test_wrong_kind(self):
        job, asset = self.completed('video','.mp4')
        with self.assertRaisesRegex(CenterMediaBlocked,'JOB_KIND_MISMATCH'):
            engine_download_suffix(self.port,'film1',self.key,job,asset,'image')

    def test_different_collected_manifest(self):
        job, asset = self.completed('video','.mp4')
        orig = self.sdk.collect
        def changed(task):
            r = orig(task)
            p = self.root / r['relative_path']
            p.write_bytes(b'other bytes')
            return {**r,'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'size_bytes':p.stat().st_size}
        self.sdk.collect = changed
        dest = self.root/'target.mp4'
        with self.assertRaisesRegex(CenterMediaBlocked,'COLLECT_MANIFEST_MISMATCH'):
            self.port.download(asset,dest,'video')
        self.assertFalse(dest.exists())

if __name__ == '__main__':
    unittest.main()
