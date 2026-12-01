"""Regression for Windows PowerShell case-insensitive variable binding in B1.

Static source checks complement, not replace, the actual Windows VerifyOnly run.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_receiver_policy_binding_does_not_alias_a_foreach_variable():
    source = (ROOT / 'UPDATE_MAIN_WORKSPACE.ps1').read_text(encoding='utf-8')
    binding = re.search(r'(?mi)^\s*\$(\w+) = Get-Content -LiteralPath \$DPolicy -Raw \| ConvertFrom-Json\s*$', source)
    assert binding
    name = binding.group(1)
    loops = {v.casefold() for v in re.findall(r'(?i)foreach\s*\(\s*\$(\w+)\s+in\b', source)}
    assert name.casefold() not in loops
    assert source.count('$' + name + ' =') == 1
    assert '$ReceiverMuseHome = [string]$' + name + '.muse_home' in source


def test_receiver_preflight_precedes_worktree_and_staging():
    source = (ROOT / 'UPDATE_MAIN_WORKSPACE.ps1').read_text(encoding='utf-8')
    validate = source.index("MUSE RECEIVER SOURCE PATH PREFLIGHT PASS (READ ONLY)")
    assert source.index('[string]::IsNullOrWhiteSpace($ReceiverMuseHome)') < validate
    assert source.index('MUSE RECEIVER SOURCE FILE NOT FOUND:') < validate
    assert validate < source.index('worktree add --detach')
    assert validate < source.index("'STAGE_MUSE_RECEIVER.py'")
    assert source.count('$ReceiverSource =') == 1
    assert 'Join-Path -Path $ReceiverMuseHome' in source
