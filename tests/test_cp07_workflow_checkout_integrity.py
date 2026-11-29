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
    data, manifest = pack(ROOT / version)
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
