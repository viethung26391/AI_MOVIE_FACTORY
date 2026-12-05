import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from test_center_engine_media import FakeSDK
from app.center_engine_media import (MovieCenterMedia, CenterMediaBlocked,
    canonical_center_project, engine_backend, engine_lookup_media)


class NativeProjectScope(unittest.TestCase):
    local='MOV_012345ABCD'
    wire='mov_012345abcd'
    key='J_0123456789AB'

    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve();self.sdk=FakeSDK(self.root)
        self.sdk.project=self.wire
        with closing(sqlite3.connect(self.sdk.db)) as c:
            c.execute('UPDATE ownership SET project=?',(self.wire,));c.commit()

    def test_native_id_mapping(self):
        self.assertEqual(canonical_center_project(self.local),self.wire)

    def test_alias_cannot_be_second_local_project(self):
        with self.assertRaises(CenterMediaBlocked):canonical_center_project(self.wire)

    def test_bad_native_id_denied(self):
        for value in ('MOV_012345abcD','MOV_123','../film','.',None):
            with self.subTest(value=value),self.assertRaises(CenterMediaBlocked):
                canonical_center_project(value)

    def test_native_scope_submit_and_lookup(self):
        port=MovieCenterMedia(self.sdk,self.root,project=self.local)
        self.assertEqual(port.project,self.local)
        self.assertEqual(port.center_project,self.wire)
        self.assertEqual(engine_backend(port,self.local,center_only=True),'HUB')
        result=port.submit(self.key,'video','prompt',approved=True,size='16:9',duration=5)
        job={'project_id':self.local,'id':self.key,'kind':'video','provider_jobid':result['id']}
        self.assertEqual(engine_lookup_media(port,job,center_only=True)['id'],result['id'])
        self.assertEqual(self.sdk.calls.count('submit'),1)

    def test_wrong_wire_scope(self):
        self.sdk.project='film1'
        with self.assertRaisesRegex(CenterMediaBlocked,'PROJECT_SCOPE'):
            MovieCenterMedia(self.sdk,self.root,project=self.local)

    def test_wrong_local_scope(self):
        port=MovieCenterMedia(self.sdk,self.root,project=self.local)
        with self.assertRaisesRegex(CenterMediaBlocked,'PROJECT_SCOPE'):
            engine_backend(port,self.wire,center_only=True)
