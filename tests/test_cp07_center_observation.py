import unittest
from app.cp07_scene_pool import observe_center


class CenterObservationTests(unittest.TestCase):
    def setUp(self):
        self.cap={'scope':'MUSE_ONLY','paid_api_enabled':False,'status':'OBSERVED',
                  'paused':False,'resource_guard':True,'account_count':10,
                  'configured_concurrency':10,'available':4,'busy':3}

    def test_shared_bound(self):
        r=observe_center(self.cap)
        self.assertEqual(r['shared_available'],4)
        self.assertEqual(r['free'],{'image':4,'video':4,'text':4})
        self.assertEqual(r['accounts'],[])
        self.assertEqual(r['ready_or_busy_total'],7)
        self.assertFalse(r['kind_capacity_verified'])

    def test_no_free_slots(self):
        self.cap.update(available=0,busy=10)
        r=observe_center(self.cap)
        self.assertEqual(r['shared_available'],0)
        self.assertEqual(r['busy'],10)

    def test_no_accounts(self):
        self.cap.update(account_count=0,available=0,busy=0)
        self.assertEqual(observe_center(self.cap)['ready_or_busy_total'],0)

    def test_inconsistent_account_count(self):
        self.cap['account_count']=6
        self.assertIsNone(observe_center(self.cap))

    def test_inconsistent_concurrency(self):
        self.cap['configured_concurrency']=6
        self.assertIsNone(observe_center(self.cap))

    def test_bad_health_states(self):
        for key,value in [('scope','OTHER'),('paid_api_enabled',True),('status','UNKNOWN'),
                          ('paused',True),('resource_guard',False)]:
            with self.subTest(key=key):
                self.assertIsNone(observe_center(dict(self.cap,**{key:value})))

    def test_unknown_counts(self):
        for key in ('account_count','configured_concurrency','available','busy'):
            for value in (None,True,-1,'4',1.2):
                with self.subTest(key=key,value=value):
                    self.assertIsNone(observe_center(dict(self.cap,**{key:value})))

    def test_missing_count(self):
        del self.cap['available']
        self.assertIsNone(observe_center(self.cap))

    def test_does_not_invent_account_information(self):
        self.cap['accounts']=[{'token':'not-in-output'}]
        self.assertNotIn('not-in-output',str(observe_center(self.cap)))


class SharedHealthTests(unittest.TestCase):
    def setUp(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from test_center_engine_media import FakeSDK
        from app.center_engine_media import MovieCenterMedia
        from app.cp07_shared_muse_health import SharedMuseHealth
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        root=Path(tmp.name).resolve();self.sdk=FakeSDK(root)
        self.sdk.cap.update(status='OBSERVED',paused=False,resource_guard=True,
                            account_count=10,configured_concurrency=10,available=3,busy=2)
        self.port=MovieCenterMedia(self.sdk,root,project='film1')
        self.reader=SharedMuseHealth(self.port)

    def test_fresh_health_and_bound(self):
        from app.cp07_shared_muse_health import legacy_view
        r=self.reader.refresh();self.assertEqual(r['state'],'OBSERVED')
        v=legacy_view(r['observation']);self.assertEqual(v['shared_available'],3)
        self.assertFalse(v['kind_capacity_verified'])
        self.assertTrue(self.reader.ready('image'));self.assertEqual(self.sdk.calls,[])

    def test_failure_drops_previous_positive(self):
        self.assertTrue(self.reader.ready('video'))
        self.sdk.cap['paused']=True
        self.assertFalse(self.reader.ready('video'))
        self.assertIsNone(self.reader.latest()['observation'])

    def test_error_drops_previous_positive(self):
        self.assertTrue(self.reader.ready('text'))
        def unavailable():raise OSError('offline')
        self.sdk.capability=unavailable
        self.assertFalse(self.reader.ready('text'))
        self.assertEqual(self.reader.latest()['state'],'UNAVAILABLE')

    def test_wrong_client_denied(self):
        from app.cp07_unified_router import RouteError
        with self.assertRaises(RouteError):self.reader.verify_client(object())

    def test_shared_bound_zero(self):
        self.sdk.cap.update(available=0,busy=10)
        self.assertFalse(self.reader.ready('image'))
        self.assertFalse(self.reader.ready('text'))

    def test_snapshot_is_not_mutable(self):
        self.reader.refresh();snapshot=self.reader.latest()
        snapshot['observation']['free']['text']=99
        self.assertEqual(self.reader.latest()['observation']['free']['text'],3)
