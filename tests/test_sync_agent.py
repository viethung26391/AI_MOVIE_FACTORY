"""Offline P2 tests: fake GitHub, no real HTTP or Windows commands."""
import datetime as dt
import json
import tempfile
import unittest
import uuid
from pathlib import Path
from tools.sync_agent import AgentError,Journal,OWNER_ID,REPORT_ISSUE,parse_comment,flush,now,record_source_status,diagnostics,execute_task

def command(agent,kind='STATUS',ident=None,expires=None,author=OWNER_ID,cid=1,**extra):
    payload={'schema':1,'id':ident or uuid.uuid4().hex,'target':agent,'kind':kind,
             'expires_at':(expires or now()+dt.timedelta(minutes=10)).strftime('%Y-%m-%dT%H:%M:%SZ')}
    payload.update(extra)
    return {'id':cid,'user':{'id':author},'body':json.dumps(payload)}

class FakeGitHub:
    def __init__(self): self.posts=[];self.uncertain=False
    def send(self,body):
        self.posts.append({'id':len(self.posts)+1,'body':body,'user':{'id':OWNER_ID}})
        if self.uncertain: self.uncertain=False;raise AgentError('NETWORK')
        return self.posts[-1]
    def comments(self,number):
        assert number==REPORT_ISSUE
        return iter(self.posts)

class AgentTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.path=Path(self.tmp.name)/'journal.sqlite3'
        self.j=Journal(self.path)
    def tearDown(self):
        self.j.close(); self.tmp.cleanup()
    def test_exact_target_and_author(self):
        self.assertIsNone(parse_comment(command(self.j.agent,author=0),self.j.agent,now()))
        self.assertIsNone(parse_comment(command(uuid.uuid4().hex),self.j.agent,now()))
        self.assertEqual(parse_comment(command(self.j.agent),self.j.agent,now())['kind'],'STATUS')
    def test_no_shell_or_extra_fields(self):
        for c in (command(self.j.agent,kind='POWERSHELL'),command(self.j.agent,cmd='anything')):
            with self.assertRaises(AgentError):parse_comment(c,self.j.agent,now())
        self.assertIsNone(parse_comment({'user':{'id':OWNER_ID},'body':'powershell'},self.j.agent,now()))
    def test_expiry(self):
        for delta in (-1,1441):
            with self.assertRaises(AgentError):
                parse_comment(command(self.j.agent,expires=now()+dt.timedelta(minutes=delta)),self.j.agent,now())
    def test_dedup_and_durable_recovery(self):
        c=command(self.j.agent)
        t=self.j.claim(c);self.assertIsNotNone(t)
        self.assertIsNone(self.j.claim(c))
        self.assertIsNone(self.j.claim(command(self.j.agent,ident=t['id'],cid=2)))
        self.j.transition(t,'RUNNING')
        self.j.close();self.j=Journal(self.path);self.j.recover()
        self.assertEqual(self.j.db.execute('SELECT state FROM tasks').fetchone()[0],'UNKNOWN')
        self.assertIsNone(self.j.claim(c))
    def test_outbox_uncertain_receipt(self):
        with self.j.db:self.j.event('HEARTBEAT')
        remote=FakeGitHub();remote.uncertain=True
        with self.assertRaises(AgentError):flush(self.j,remote)
        self.assertEqual(self.j.db.execute('SELECT delivered FROM events').fetchone()[0],0)
        flush(self.j,remote)
        self.assertEqual(len(remote.posts),1)
        self.assertEqual(self.j.db.execute('SELECT delivered FROM events').fetchone()[0],1)
    def test_rejection_report(self):
        self.assertIsNone(self.j.claim(command(self.j.agent,kind='EXEC')))
        payload=json.loads(self.j.db.execute('SELECT payload FROM events').fetchone()[0])
        self.assertEqual(payload['state'],'REJECTED')
        self.assertNotIn('EXEC',json.dumps(payload))

    def test_source_status_task(self):
        t=self.j.claim(command(self.j.agent,kind='SOURCE_SYNC_STATUS'))
        self.assertEqual(t['kind'],'SOURCE_SYNC_STATUS')
        with self.assertRaises(AgentError):
            diagnostics('SOURCE_SYNC_STATUS',Path(self.tmp.name))
    def test_source_status_change_only(self):
        state={'code':'SYNCED','local_head':'a'*40,'github_main':'a'*40,'dirty':False}
        self.assertTrue(record_source_status(self.j,state))
        self.assertFalse(record_source_status(self.j,state))
        self.assertTrue(record_source_status(self.j,dict(state,code='SOURCE_DIRTY',dirty=True)))
        self.assertEqual(self.j.db.execute('SELECT count(*) FROM events').fetchone()[0],2)

    def test_remote_selftest_disabled(self):
        t=self.j.claim(command(self.j.agent,kind='RUN_CONTROL_SELFTEST'))
        execute_task(self.j,FakeGitHub(),t,Path(self.tmp.name))
        self.assertEqual(self.j.db.execute('SELECT state FROM tasks').fetchone()[0],'BLOCKED')
    def test_report_before_execution(self):
        from unittest.mock import patch
        t=self.j.claim(command(self.j.agent,kind='STATUS'));remote=FakeGitHub()
        with patch('tools.sync_agent.diagnostics') as diag:
            remote.uncertain=True
            with self.assertRaises(AgentError):
                execute_task(self.j,remote,t,Path(self.tmp.name))
            diag.assert_not_called()
        self.assertEqual(self.j.db.execute('SELECT state FROM tasks').fetchone()[0],'BLOCKED')
    def test_selftest_reports_counts(self):
        from unittest.mock import patch
        t=self.j.claim(command(self.j.agent,kind='RUN_CONTROL_SELFTEST'));remote=FakeGitHub()
        with patch('tools.remote_tasks.run_selftest',return_value={'code':'SELFTEST_PASS','run':27}) as runner:
            execute_task(self.j,remote,t,Path(self.tmp.name),True)
            runner.assert_called_once_with(True)
        self.assertEqual(self.j.db.execute('SELECT state FROM tasks').fetchone()[0],'PASS')
        self.assertIn('RUNNING',str(remote.posts))

if __name__=='__main__':unittest.main()
