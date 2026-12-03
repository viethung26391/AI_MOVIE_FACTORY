import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from tools.source_sync import BASE, REMOTE, SyncError, make_plan, publish, safe_path, sync_status

class FakeRemote:
    def __init__(self, base, tree, candidate_tree):
        self.base=base; self.tree=tree; self.candidate_tree=candidate_tree
        self.calls=[];self.refs={};self.uncertain=False
    def api(self,path,body=None):
        self.calls.append((path,body))
        if path==BASE+'/git/ref/heads/main':return {'object':{'sha':self.base}}
        if path==BASE+'/git/commits/'+self.base:return {'tree':{'sha':self.tree}}
        if path==BASE+'/git/trees':return {'sha':self.candidate_tree}
        if path==BASE+'/git/commits' and body:return {'sha':'b'*40}
        if path==BASE+'/git/commits/'+'b'*40:return {'tree':{'sha':self.candidate_tree},'parents':[{'sha':self.base}]}
        if path==BASE+'/git/refs':
            if body['ref'] in self.refs:raise ValueError('exists')
            result={'ref':body['ref'],'object':{'sha':body['sha']}}
            self.refs[body['ref']]=result
            if self.uncertain:raise OSError('network')
            return result
        if path.startswith(BASE+'/git/ref/heads/sync/'):return self.refs['refs/'+path.split('/git/ref/',1)[1]]
        raise AssertionError(path)

class SourceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.git('init','-q');self.git('config','user.email','test@example.invalid');self.git('config','user.name','Test')
        self.git('remote','add','origin',REMOTE)
        (self.root/'app').mkdir();(self.root/'app/main.py').write_text('print(1)\n')
        self.git('add','.');self.git('commit','-qm','base')
        self.base=self.git('rev-parse','HEAD');self.tree=self.git('rev-parse','HEAD^{tree}')
    def tearDown(self):self.tmp.cleanup()
    def git(self,*args):return subprocess.check_output(['git',*args],cwd=self.root,text=True).strip()
    def remote(self):return FakeRemote(self.base,self.tree,self.git('rev-parse','HEAD^{tree}'))
    def change(self,text='print(2)\n'):
        (self.root/'app/main.py').write_text(text);self.git('add','.');self.git('commit','-qm','change')
    def test_status(self):
        self.assertEqual(sync_status(self.root,self.remote())['code'],'SYNCED')
        (self.root/'app/main.py').write_text('dirty')
        self.assertEqual(sync_status(self.root,self.remote())['code'],'SOURCE_DIRTY')
    def test_plan_and_publish(self):
        self.change();remote=self.remote();summary,digest,entries=make_plan(self.root,remote)
        self.assertEqual(summary['files'][0]['path'],'app/main.py');self.assertNotIn('content',summary['files'][0])
        result=publish(self.root,remote,digest);self.assertEqual(result['code'],'REVIEW_BRANCH_CONFIRMED')
        self.assertTrue(result['ref'].startswith('refs/heads/sync/windows-review/'))
        self.assertEqual(len(remote.refs),1)
    def test_wrong_approval(self):
        self.change();remote=self.remote()
        with self.assertRaisesRegex(SyncError,'APPROVAL_MISMATCH'):publish(self.root,remote,'0'*64)
        self.assertFalse(any(body for _,body in remote.calls))
    def test_secret_and_private_paths(self):
        self.change('api_key = "fake-test-credential-123456"\n')
        with self.assertRaisesRegex(SyncError,'POTENTIAL_SECRET'):make_plan(self.root,self.remote())
        for path in ('../app/a.py','app/cookie.py','app/data.db','app/.env','media/x.mp4'):
            with self.assertRaises(SyncError):safe_path(path)
    def test_multiple_commits_and_dirty(self):
        self.change();(self.root/'app/main.py').write_text('dirty')
        with self.assertRaisesRegex(SyncError,'SOURCE_DIRTY'):make_plan(self.root,self.remote())
        self.change('print(3)\n')
        with self.assertRaisesRegex(SyncError,'REBASE_OR_REVIEW'):make_plan(self.root,self.remote())
    def test_deleted_file_blocked(self):
        self.git('rm','app/main.py');self.git('commit','-qm','delete')
        with self.assertRaisesRegex(SyncError,'DELETE_OR_SPECIAL'):make_plan(self.root,self.remote())
    def test_uncertain_receipt(self):
        self.change();remote=self.remote();_,digest,_=make_plan(self.root,remote);remote.uncertain=True
        result=publish(self.root,remote,digest)
        self.assertEqual(result['code'],'REVIEW_BRANCH_CONFIRMED');self.assertEqual(len(remote.refs),1)
    def test_remote_tree_mismatch(self):
        self.change();remote=self.remote();remote.candidate_tree='c'*40;_,digest,_=make_plan(self.root,remote)
        with self.assertRaisesRegex(SyncError,'REMOTE_TREE_MISMATCH'):publish(self.root,remote,digest)
        self.assertFalse(remote.refs)

if __name__=='__main__':unittest.main()
