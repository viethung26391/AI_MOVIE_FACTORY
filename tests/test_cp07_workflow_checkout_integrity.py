"""Verify raw workflow/skill hashes after a Git checkout or full-source extraction."""
import hashlib
import json
from pathlib import Path

import pytest

from app.hf16_rules import pack

ROOT = Path(__file__).resolve().parents[1] / "workflows"
VERSIONS = ("V8", "V81", "V82", "V83", "V84", "V85", "V86")
SKILLS = ("TASK_PROMPTS.md", "MUSE_PLAYBOOK.md", "RULE_CARDS.json",
          "ACCEPTANCE_GATES.md", "SKILL_POLICY.md")


@pytest.mark.parametrize("version", VERSIONS)
def test_rule_pack_raw_sha256(version):
    root = ROOT / version
    if version in ("V8", "V81", "V82", "V83"):
        data, manifest = pack(root)
    else:
        # These workflow overlays deliberately retain the immutable V83 pack.
        # Their manifest version denotes the workflow bundle, not the rule payload.
        data, provenance = pack(ROOT / "V83")
        raw = (root / "RULE_PACK.json").read_bytes()
        manifest = json.loads((root / "PACK_MANIFEST.json").read_text(encoding="utf-8"))
        assert raw == (ROOT / "V83" / "RULE_PACK.json").read_bytes()
        assert hashlib.sha256(raw).hexdigest() == manifest["rule_pack_sha256"]
        assert manifest["rule_pack_sha256"] == provenance["rule_pack_sha256"]
        assert json.loads(raw)["version"] == provenance["version"]
        assert manifest["version"] == "8.4.0-fix02-preview.3.2"
        if version == "V86":
            assert manifest["workflow_version"] == "8.6"
    assert len(data["rules"]) == manifest["rule_count"]


@pytest.mark.parametrize("filename", SKILLS)
def test_skill_library_raw_sha256(filename):
    root = ROOT / "SKILL_LIBRARY_V84"
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    assert hashlib.sha256((root / filename).read_bytes()).hexdigest() == manifest[filename]["sha256"]


def test_crlf_conversion_is_still_rejected(tmp_path):
    root = ROOT / "V81"
    raw = (root / "RULE_PACK.json").read_bytes()
    assert b"\r\n" not in raw and b"\n" in raw
    (tmp_path / "PACK_MANIFEST.json").write_bytes((root / "PACK_MANIFEST.json").read_bytes())
    (tmp_path / "RULE_PACK.json").write_bytes(raw.replace(b"\n", b"\r\n"))
    with pytest.raises(ValueError, match="HF16 rule pack hash mismatch"):
        pack(tmp_path)
