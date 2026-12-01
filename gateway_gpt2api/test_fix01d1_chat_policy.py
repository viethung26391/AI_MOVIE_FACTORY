"""Gateway-side checks with no real account or upstream connection."""
import unittest
from unittest.mock import patch
import auth_base as auth
from gateway import inference,Engine
from stream_probe import ProbeError

class ChatPolicyTest(unittest.TestCase):
 def test_catalog(self):
  raw={'models':[{'visibility':'list','slug':x} for x in ('gpt-6.2-astra','gpt-CODEX','gpt-WORK')]}
  self.assertEqual(auth.get_models(raw),[('gpt-6.2-astra','gpt-6.2-astra')])
 def test_inference_denied_before_upstream(self):
  with patch.object(auth,'remote') as remote:
   with self.assertRaises(ProbeError):inference('unused','GPT-CODEX','test','high',None,{})
   remote.assert_not_called()
 def test_low_level_denied_before_upstream(self):
  with patch.object(auth.OPENER,'open') as opened:
   with self.assertRaises(ProbeError):auth.remote(auth.RESOURCE+'/responses',payload={'model':'gpt-work'})
   opened.assert_not_called()
 def test_submit_denied_before_catalog(self):
  with self.assertRaises(ProbeError):Engine.submit(None,{'model':'gpt-codex'})
