import hashlib,json,sqlite3,tempfile,unittest
from contextlib import closing
from pathlib import Path
from app.center_engine_media import MovieCenterMedia,CenterMediaBlocked

class FakeSDK:
    def __init__(self,root):
        self.root=root;self.tool='movie';self.project='film1';self.db=root/'sdk.db';self.client=self
        self.calls=[];self.uploads={};self.replies={};self.cap={'scope':'MUSE_ONLY','paid_api_enabled':False,'video_options':{'duration':[5,8],'size':['16:9']}}
        with closing(sqlite3.connect(self.db)) as c:
            c.executescript("CREATE TABLE ownership(id INTEGER PRIMARY KEY,tool TEXT,project TEXT);INSERT INTO ownership VALUES(1,'movie','film1');CREATE TABLE receipts(task TEXT PRIMARY KEY,job TEXT,request TEXT,state TEXT);");c.commit()
    def capability(self):return self.cap
    def media_uploads(self,project):return {'uploads':list(self.uploads.values())}
    def stage(self,rid,p,mime):
        self.calls.append('stage');d={'upload_id':rid,'mime':mime,'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'size_bytes':p.stat().st_size,'state':'BYTES_VERIFIED'};self.uploads[rid]=d;return d
    def submit(self,task,kind,prompt,*,references,**kw):
        self.calls.append('submit');job=hashlib.md5(task.encode()).hexdigest();r={'operation':kind,'prompt':prompt,'ordered_references':references,**kw}
        with closing(sqlite3.connect(self.db)) as c:c.execute('INSERT INTO receipts VALUES(?,?,?,?)',(task,job,json.dumps(r),'RUNNING'));c.commit()
        d={'id':job,'tool':self.tool,'project':self.project,'task':task,'provider':'muse','op':kind,'state':'RUNNING'};self.replies[task]=d;return d
    def status(self,task):self.calls.append('status');return self.replies[task]
    def complete(self,task,ext='.mp4'):
        d=self.replies[task];p=self.root/('original'+ext);p.write_bytes(b'fake media bytes for integrity fixture only');h=hashlib.sha256(p.read_bytes()).hexdigest()
        m={'relative_path':p.name,'sha256':h,'size_bytes':p.stat().st_size};d.update(state='SUCCEEDED',result={'artifact':m});return m
    def collect(self,task):self.calls.append('collect');d=self.replies[task];return {'kind':d['op'],'job':d['id'],**d['result']['artifact']}

class T(unittest.TestCase):
    key='J_0123456789AB'
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve();self.sdk=FakeSDK(self.root);self.port=MovieCenterMedia(self.sdk,self.root,project='film1');self.task=self.port.task_id(self.key)
    def submit(self,**kw):return self.port.submit(self.key,'video','prompt',approved=True,size='16:9',duration=5,**kw)
    def test_video_submit(self):self.assertEqual(self.submit()['status'],'started');self.assertEqual(self.sdk.calls,['submit'])
    def test_image_submit(self):self.assertEqual(self.port.submit(self.key,'image','prompt',approved=True,image_options={'format':'png'})['status'],'started')
    def test_no_approval(self):
        with self.assertRaisesRegex(CenterMediaBlocked,'APPROVAL'):self.port.submit(self.key,'image','prompt')
        self.assertEqual(self.sdk.calls,[])
    def test_invalid_key(self):
        with self.assertRaisesRegex(CenterMediaBlocked,'JOB_ID'):self.port.task_id('legacy')
    def test_paid_denied(self):
        self.sdk.cap['paid_api_enabled']=True
        with self.assertRaisesRegex(CenterMediaBlocked,'CAPABILITY'):self.submit()
        self.assertEqual(self.sdk.calls,[])
    def test_unsupported_video_options(self):
        with self.assertRaisesRegex(CenterMediaBlocked,'OPTIONS'):self.port.submit(self.key,'video','prompt',approved=True,duration=10,size='16:9')
    def test_image_size_not_silently_dropped(self):
        with self.assertRaisesRegex(CenterMediaBlocked,'IMAGE_SIZE'):self.port.submit(self.key,'image','prompt',approved=True,size='16:9')
    def test_wrong_project(self):
        with self.assertRaisesRegex(CenterMediaBlocked,'SCOPE'):MovieCenterMedia(self.sdk,self.root,project='other')
    def test_wrong_receipt(self):
        self.submit();self.sdk.replies[self.task]['project']='other'
        with self.assertRaisesRegex(CenterMediaBlocked,'RECEIPT_SCOPE'):self.port.job_by_key(self.key,'video')
    def test_duplicate_no_resend(self):self.assertEqual(self.submit()['id'],self.submit()['id']);self.assertEqual(self.sdk.calls.count('submit'),1)
    def test_changed_prompt(self):
        self.submit()
        with self.assertRaisesRegex(CenterMediaBlocked,'REQUEST_CHANGED'):self.port.submit(self.key,'video','changed',approved=True,size='16:9',duration=5)
        self.assertEqual(self.sdk.calls.count('submit'),1)
    def test_unknown_no_resend(self):
        self.submit()
        with closing(sqlite3.connect(self.sdk.db)) as c:c.execute('UPDATE receipts SET job=NULL');c.commit()
        with self.assertRaisesRegex(CenterMediaBlocked,'UNKNOWN_NO_AUTOMATIC_RESEND'):self.submit()
        self.assertEqual(self.sdk.calls.count('submit'),1)
    def test_legacy_job_not_replayed(self):
        with self.assertRaisesRegex(CenterMediaBlocked,'NOT_OWNED'):self.port.job('a'*32,'video')
        self.assertEqual(self.sdk.calls,[])
    def test_reference_staged(self):
        p=self.root/'ref.png';p.write_bytes(b'reference');h=hashlib.sha256(p.read_bytes()).hexdigest();self.submit(refs=[{'path':p,'sha256':h}]);self.assertEqual(self.sdk.calls,['stage','submit'])
    def test_reference_hash_mismatch(self):
        p=self.root/'ref.png';p.write_bytes(b'reference')
        with self.assertRaisesRegex(CenterMediaBlocked,'REFERENCE_INVALID'):self.submit(refs=[{'path':p,'sha256':'a'*64}])
        self.assertEqual(self.sdk.calls,[])
    def test_reference_outside(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'ref.png';p.write_bytes(b'x')
            with self.assertRaisesRegex(CenterMediaBlocked,'OUTSIDE'):self.submit(refs=[{'path':p,'sha256':'a'*64}])
        self.assertEqual(self.sdk.calls,[])
    def test_success_without_artifact_unknown(self):
        self.submit();self.sdk.replies[self.task]['state']='SUCCEEDED';self.assertEqual(self.port.job_by_key(self.key,'video')['status'],'UNKNOWN')
    def test_download(self):
        self.submit();m=self.sdk.complete(self.task);a=self.port.job_by_key(self.key,'video')['result']['assets'][0]['assetId'];p=self.root/'shots'/'clip.mp4';self.port.download(a,p,'video');self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),m['sha256'])
        with self.assertRaisesRegex(CenterMediaBlocked,'EXISTS'):self.port.download(a,p,'video')
    def test_wrong_extension(self):
        self.submit();self.sdk.complete(self.task);a=self.port.job_by_key(self.key,'video')['result']['assets'][0]['assetId']
        with self.assertRaisesRegex(CenterMediaBlocked,'EXTENSION'):self.port.download(a,self.root/'clip.png','video')
        self.assertNotIn('collect',self.sdk.calls)
    def test_corrupted_download(self):
        self.submit();self.sdk.complete(self.task);a=self.port.job_by_key(self.key,'video')['result']['assets'][0]['assetId'];(self.root/'original.mp4').write_bytes(b'corrupt');p=self.root/'clip.mp4'
        with self.assertRaisesRegex(CenterMediaBlocked,'COLLECT_HASH'):self.port.download(a,p,'video')
        self.assertFalse(p.exists())
    def test_no_wrong_kind(self):
        self.submit();self.sdk.complete(self.task);a=self.port.job_by_key(self.key,'video')['result']['assets'][0]['assetId']
        with self.assertRaisesRegex(CenterMediaBlocked,'ASSET_ID'):self.port.download(a,self.root/'clip.png','image')
    def test_ref_reuse(self):
        p=self.root/'ref.png';p.write_bytes(b'reference');ref={'path':p,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()};self.submit(refs=[ref]);self.port.submit('J_0123456789AC','video','prompt',refs=[ref],approved=True,size='16:9',duration=5);self.assertEqual(self.sdk.calls.count('stage'),1)
    def test_journal_owner(self):
        with closing(sqlite3.connect(self.sdk.db)) as c:c.execute("UPDATE ownership SET tool='aff'");c.commit()
        with self.assertRaisesRegex(CenterMediaBlocked,'JOURNAL_SCOPE'):self.submit()
        self.assertEqual(self.sdk.calls,[])
if __name__=='__main__':unittest.main(verbosity=2)
