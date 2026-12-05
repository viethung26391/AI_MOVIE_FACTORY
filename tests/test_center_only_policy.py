import importlib
import os
import unittest
from unittest.mock import patch
from app import center_only_policy as policy

class CenterOnlyPolicyTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"HUNGPV_MOVIE_CENTER_ONLY": "0"})
        self.env.start()
        self.addCleanup(self.env.stop)
        importlib.reload(policy)
        self.addCleanup(importlib.reload, policy)

    def test_inactive_candidate(self):
        self.assertFalse(policy.center_only())
        policy.require_legacy_allowed("OFFLINE_COMPATIBILITY")

    def test_environment_activation(self):
        with patch.dict(os.environ, {"HUNGPV_MOVIE_CENTER_ONLY": "1"}):
            self.assertTrue(policy.center_only())
            with self.assertRaises(policy.CenterOnlyError):
                policy.require_legacy_allowed("MUSE_DIRECT")

    def test_explicit_activation_persists(self):
        policy.activate_center_only()
        self.assertTrue(policy.center_only())
        with self.assertRaises(policy.CenterOnlyError):
            policy.require_legacy_allowed("GPT_LEGACY_GATEWAY")

    def test_operations_denied(self):
        policy.activate_center_only()
        for name in ("GEMINI_DIRECT", "MUSE_DIRECT", "MUSE_DIRECT_DOWNLOAD",
                     "DIRECT_HTTP_PROVIDER", "GPT_LEGACY_GATEWAY",
                     "MUSE_LOCAL_INSTALL", "MUSE_LOCAL_START", "MUSE_LOCAL_STOP",
                     "MUSE_LOCAL_CONCURRENCY", "MUSE_LOCAL_CONTROL",
                     "GPT_LOCAL_MANAGEMENT", "LOCAL_PROXY_TEST", "MUSE_LOCAL_LOGIN",
                     "MUSE_LOCAL_MONITOR"):
            with self.subTest(name=name), self.assertRaises(policy.CenterOnlyError):
                policy.require_legacy_allowed(name)

    def test_hub_receipt(self):
        self.assertEqual(policy.require_center_job("HUB"), "HUB")

    def test_legacy_local_history_only(self):
        for backend in (None, "LEGACY"):
            self.assertEqual(policy.require_center_job(backend, status_only=True), "LOCAL_HISTORY_ONLY")

    def test_legacy_replay_denied(self):
        for backend in (None, "LEGACY", "UNKNOWN", "OTHER"):
            with self.subTest(backend=backend), self.assertRaises(policy.CenterOnlyError):
                policy.require_center_job(backend)

    def test_unknown_even_for_status_denied(self):
        with self.assertRaises(policy.CenterOnlyError):
            policy.require_center_job("UNKNOWN", status_only=True)
