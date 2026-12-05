import hashlib
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from test_center_engine_media import FakeSDK
from app.center_engine_media import MovieCenterMedia,CenterMediaBlocked


class TextSDK(FakeSDK):
    base='http://127.0.0.1:18702'
    def __init__(self,root):
        super().__init__(root)
        self.cap.update(status='OBSERVED',paused=False,resource_guard=True,account_count=10,
                        configured_concurrency=10,available=4,busy=3)
        self.reply='{"scene":"ready"}'
    def media_uploads(self,project):
        return {'project':project,'uploads':list(self.uploads.values())}
    def submit(self,task,kind,prompt,*,references,**kw):
        d=super().submit(task,kind,prompt,references=references,**kw)
        d.update(state='SUCCEEDED',receipt='provider-receipt',result={'kind':'text','text':self.reply})
        return d
    def collect(self,task):
        self.calls.append('collect');d=self.replies[task]
        return {'job':d['id'],'receipt':d['receipt'],'kind':'text','text':d['result']['text']}
    def wait(self,task,**kw):return self.status(task)


class CenterFactory:
    def __init__(self,sdk):
        self.sdk=sdk;self.calls=[]
        self.info={'tool':'movie','center':'http://127.0.0.1:18702','paid_api_enabled':False,
                   'providers':{'muse':{'granted':True,'production':True}}}
    def discover(self):return self.info
    def muse(self,project,root):
        self.calls.append((project,root));return self.sdk


class TextAndFactoryTests(unittest.TestCase):
    key='a'*64
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name).resolve()
        self.sdk=TextSDK(self.root);self.factory=CenterFactory(self.sdk)
        self.port=MovieCenterMedia(self.sdk,self.root,project='film1')
        self.task='chat-'+self.key

    def send(self,**kw):return self.port.text_chat(self.key,'exact script instruction',**kw)

    def test_factory_primary(self):
        p=MovieCenterMedia.from_center(self.factory,self.root,project='film1')
        self.assertIs(p.client,self.sdk);self.assertEqual(self.factory.calls,[('film1',self.root)])
        self.assertEqual(self.sdk.calls,[])

    def test_factory_wrong_identity(self):
        self.factory.info['tool']='aff'
        with self.assertRaises(CenterMediaBlocked):MovieCenterMedia.from_center(self.factory,self.root,project='film1')
        self.assertEqual(self.factory.calls,[])

    def test_factory_wrong_port(self):
        self.factory.info['center']='http://127.0.0.1:18708'
        with self.assertRaises(CenterMediaBlocked):MovieCenterMedia.from_center(self.factory,self.root,project='film1')
        self.assertEqual(self.factory.calls,[])

    def test_factory_unverified_muse(self):
        self.factory.info['providers']['muse']['production']=False
        with self.assertRaises(CenterMediaBlocked):MovieCenterMedia.from_center(self.factory,self.root,project='film1')
        self.assertEqual(self.factory.calls,[])

    def test_factory_scope_mismatch(self):
        self.sdk.media_uploads=lambda p:{'project':'other','uploads':[]}
        with self.assertRaisesRegex(CenterMediaBlocked,'GRANT_UNVERIFIED'):
            MovieCenterMedia.from_center(self.factory,self.root,project='film1')

    def test_text_submit_and_resume(self):
        a=self.send(approved=True);b=self.send()
        self.assertEqual(a,b);self.assertEqual(a['state'],'COMPLETED')
        self.assertEqual(a['output_sha256'],hashlib.sha256(self.sdk.reply.encode()).hexdigest())
        self.assertEqual(self.sdk.calls.count('submit'),1)

    def test_no_approval(self):
        with self.assertRaisesRegex(CenterMediaBlocked,'NO_RESEND'):self.send()
        self.assertEqual(self.sdk.calls,[])

    def test_bad_health(self):
        self.sdk.cap['paused']=True
        with self.assertRaisesRegex(CenterMediaBlocked,'NOT_READY'):self.send(approved=True)
        self.assertEqual(self.sdk.calls,[])

    def test_known_result_read_even_paused(self):
        a=self.send(approved=True);self.sdk.cap['paused']=True
        self.assertEqual(a,self.send())
        self.assertEqual(self.sdk.calls.count('submit'),1)

    def test_changed_prompt(self):
        self.send(approved=True)
        with self.assertRaisesRegex(CenterMediaBlocked,'REQUEST_CHANGED'):
            self.port.text_chat(self.key,'changed',approved=True)
        self.assertEqual(self.sdk.calls.count('submit'),1)

    def test_unknown_no_resend(self):
        self.send(approved=True)
        with closing(sqlite3.connect(self.sdk.db)) as c:
            c.execute('UPDATE receipts SET job=NULL');c.commit()
        with self.assertRaisesRegex(CenterMediaBlocked,'UNKNOWN_NO_RESEND'):self.send(approved=True)
        self.assertEqual(self.sdk.calls.count('submit'),1)

    def test_bad_result_scope(self):
        self.send(approved=True);self.sdk.replies[self.task]['project']='other'
        with self.assertRaisesRegex(CenterMediaBlocked,'RECEIPT_SCOPE'):self.send()

    def test_collect_text_mismatch(self):
        self.send(approved=True);original=self.sdk.collect
        self.sdk.collect=lambda t:{**original(t),'text':'wrong'}
        with self.assertRaisesRegex(CenterMediaBlocked,'COLLECT_MISMATCH'):self.send()

    def test_prompt_not_truncated(self):
        with self.assertRaisesRegex(CenterMediaBlocked,'PROMPT_LIMIT'):
            self.port.text_chat(self.key,'x'*200001,approved=True)
        self.assertEqual(self.sdk.calls,[])

    def test_unknown_status_no_new_submit(self):
        self.send(approved=True);self.sdk.replies[self.task]['state']='UNKNOWN'
        with self.assertRaisesRegex(CenterMediaBlocked,'NOT_COMPLETE_NO_RESEND'):self.send(approved=True)
        self.assertEqual(self.sdk.calls.count('submit'),1)
