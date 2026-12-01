[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$SourceRoot,
    [Parameter(Mandatory=$true)][string]$Commit,
    [switch]$ActivateDStorage,
    [switch]$EnableAIReview
)
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path -LiteralPath $SourceRoot).Path
$Py = Join-Path $Root '.venv\Scripts\python.exe'
$Parent = Split-Path $Root -Parent
$MuseHome = Join-Path $env:USERPROFILE 'Documents\HungPV_AI_Movie_Studio_R1'
$LiveHome = Join-Path $Parent 'CP07_LIVE_FILM_01_DATA'
$GptRoot = Join-Path $Root 'gateway_gpt2api'
$Work = Join-Path $Parent '02. AI_MOVIE_FACTORY_DATA'
if (Test-Path -LiteralPath (Join-Path $Parent '02. DATA\workspace_layout.json') -PathType Leaf) {
    $Work = Join-Path $Parent '07. BACKUPS\MAIN_UPDATES'
}
$Run = Join-Path $Work ('transition_' + (Get-Date -Format 'yyyyMMdd_HHmmss') + '_' + [guid]::NewGuid().ToString('N').Substring(0,8))
function Git-Run {
    & git @args
    if ($LASTEXITCODE -ne 0) { throw ('GIT FAILED: ' + ($args -join ' ')) }
}
function Publish-ReviewTest([string]$Suite,[string]$JUnit,[int]$ExitCode) {
    if (!$ReviewEnabled) { return }
    $ReviewScript = Join-Path $Root 'AI_REVIEW_SYNC.py'
    if (!(Test-Path -LiteralPath $ReviewScript -PathType Leaf)) { return }
    try {
        & $Py $ReviewScript --test-result $Suite --junit $JUnit --exit-code $ExitCode --expected-commit $Commit
        if ($LASTEXITCODE -ne 0) { Write-Warning 'AI REVIEW test projection unavailable; local JUnit retained.' }
    } catch { Write-Warning 'AI REVIEW test projection unavailable; local JUnit retained.' }
}
function Assert-Clean {
    $d = @(Git-Run status --porcelain --untracked-files=normal)
    if ($d.Count) { $d | Write-Host; throw 'DIRTY SOURCE - no overwrite; review local changes.' }
}
function Assert-Ancestor([string]$Old,[string]$New) {
    & git merge-base --is-ancestor $Old $New
    if ($LASTEXITCODE -ne 0) { throw 'DIVERGED HISTORY - no overwrite or force push.' }
}
if ($Commit -notmatch '^[0-9a-f]{40}$') { throw 'Pinned commit required.' }
$ReviewMarker = Join-Path $Parent '02. DATA\ai_review_enabled.json'
$ReviewEnabled = $EnableAIReview -or (Test-Path -LiteralPath $ReviewMarker -PathType Leaf)
$DPolicy = Join-Path $Parent '02. DATA\d_drive_policy.json'
if (Test-Path -LiteralPath $DPolicy -PathType Leaf) {
    $P = Get-Content -LiteralPath $DPolicy -Raw | ConvertFrom-Json
    if ($P.state -ne 'READY') { throw 'D STORAGE POLICY NOT READY' }
    $Heads = @((Join-Path $Parent '02. DATA\LIVE_FILM'))
    if ($P.active_home -ne $Heads[0]) { throw 'D STORAGE HOME MISMATCH' }
} elseif ($ActivateDStorage) {
    # Old C project data is optional for this cutover. Back up the existing
    # active D database; the separate archive step may skip unavailable old data.
    $Heads = @((Join-Path $Parent '02. DATA\LIVE_FILM'))
} else {
    $Heads = @($MuseHome)
    if (Test-Path -LiteralPath (Join-Path $LiveHome 'studio.db') -PathType Leaf) { $Heads += $LiveHome }
}
foreach ($p in @($Py,(Join-Path $MuseHome 'gateway\muse2api\.env'),(Join-Path $MuseHome 'gateway\muse2api\app.py'),(Join-Path $GptRoot 'service.py'))) {
    if (!(Test-Path -LiteralPath $p -PathType Leaf)) { throw "Existing required file not found: $p" }
}
foreach ($h in $Heads) {
    if (!(Test-Path -LiteralPath (Join-Path $h 'studio.db') -PathType Leaf)) { throw 'Existing active database missing' }
}
Push-Location $Root
try {
    Write-Host '===== MAIN WORKSPACE PREFLIGHT =====' -ForegroundColor Cyan
    & $Py -c "import sys,struct,filelock; assert sys.version_info[:2]==(3,12) and struct.calcsize('P')==8; print('PYTHON 3.12 X64 PASS')"
    if ($LASTEXITCODE -ne 0) { throw 'Python preflight failed.' }
    $Top = (Git-Run rev-parse --show-toplevel).Trim()
    if ((Resolve-Path -LiteralPath $Top).Path -ne $Root) { throw 'Wrong repository root.' }
    $Before = (Git-Run rev-parse HEAD).Trim()
    $PreviousBranch = (Git-Run branch --show-current)
    if ($PreviousBranch -and $PreviousBranch -ne 'main') { throw 'Main source is on another task branch; integrate it explicitly first.' }
    Assert-Clean
    $Remote = (Git-Run remote get-url origin).Trim()
    if ($Remote -notmatch '^(https://github\.com/|git@github\.com:)viethung26391/AI_MOVIE_FACTORY(\.git)?/?$') { throw 'Unexpected Git origin.' }
    Git-Run fetch --no-tags origin 'refs/heads/main:refs/remotes/origin/main'
    $RemoteMain = (Git-Run rev-parse refs/remotes/origin/main).Trim()
    $LocalMain = (Git-Run rev-parse refs/heads/main).Trim()
    Assert-Ancestor $Before $Commit
    Assert-Ancestor $LocalMain $Commit
    Assert-Ancestor $RemoteMain $Commit
    New-Item -ItemType Directory -Path $Run -Force | Out-Null
    $Ref = 'refs/hungpv/rollback/main-workspace-' + (Split-Path $Run -Leaf)
    Git-Run update-ref $Ref $Before
    Git-Run bundle create (Join-Path $Run 'source-before.bundle') --all
    Git-Run bundle verify (Join-Path $Run 'source-before.bundle')
    $Before | Set-Content -LiteralPath (Join-Path $Run 'before-head.txt') -Encoding ASCII
    $LocalMain | Set-Content -LiteralPath (Join-Path $Run 'before-main.txt') -Encoding ASCII

    Write-Host '===== SQLITE BACKUP / NO ACCOUNT RELOAD =====' -ForegroundColor Cyan
@'
import sys, sqlite3
from pathlib import Path
from contextlib import ExitStack
from filelock import FileLock
out=Path(sys.argv[1])
homes=list(dict.fromkeys(Path(x).resolve() for x in sys.argv[2:]))
with ExitStack() as stack:
    for h in homes:
        stack.enter_context(FileLock(str(h/"studio_instance.lock"),timeout=0))
    for i,h in enumerate(homes,1):
        path=h/"studio.db"
        src=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=5)
        dest=sqlite3.connect(out/("studio-%d.sqlite3"%i))
        try:
            src.backup(dest)
            assert dest.execute("PRAGMA quick_check").fetchall()==[("ok",)]
        finally:
            src.close()
            dest.close()
        print("DATABASE BACKUP PASS:",i)
'@ | & $Py - $Run @Heads
    if ($LASTEXITCODE -ne 0) { throw 'Close both Studio windows; database backup did not pass.' }
    Assert-Clean
    Write-Host '===== UPDATE EXISTING MAIN DIRECTORY =====' -ForegroundColor Cyan
    $GatewayDiff = @(Git-Run diff --name-only $Before $Commit -- gateway_gpt2api)
    if ($GatewayDiff.Count) {
        Write-Host 'Gateway source changes (running service is NOT restarted):'
        $GatewayDiff | Write-Host
    }
    $Switched = $false
    try {
        Git-Run checkout --detach --no-overwrite-ignore --no-recurse-submodules $Commit
        $Switched = $true
        $TestHome = Join-Path $Run 'isolated-test-data'
        $TestTemp = Join-Path $Run 'test-temp'
        New-Item -ItemType Directory -Path $TestTemp | Out-Null
        $Vars = @{
            HUNGPV_MOVIE_HOME = $TestHome
            HUNGPV_GPT_GATEWAY_ROOT = (Join-Path $TestHome 'gpt')
            HUNGPV_MUSE_GATEWAY_HOME = (Join-Path $TestHome 'muse')
            HUNGPV_MUSE_KEY_SOURCE_HOME = $null
            HUNGPV_DISABLE_AUTO_GATEWAYS = '1'
            HUNGPV_WORKSPACE_LAYOUT_ACTIVE = $null
            HUNGPV_D_STORAGE_ROOT = $null
            HUNGPV_GATEWAY_LOG_ROOT = $null
            TEMP = $TestTemp
            TMP = $TestTemp
            TMPDIR = $TestTemp
            PYTHONDONTWRITEBYTECODE = '1'
            QT_QPA_PLATFORM = 'offscreen'
        }
        $Old = @{}
        try {
            foreach ($k in $Vars.Keys) {
                $Old[$k] = [Environment]::GetEnvironmentVariable($k,'Process')
                [Environment]::SetEnvironmentVariable($k,$Vars[$k],'Process')
            }
            Write-Host '===== PINNED SOURCE SHA256 / PYTHON SYNTAX =====' -ForegroundColor Cyan
            & $Py (Join-Path $Root 'workspace_media_audit.py') --root $Root --ref $Commit --sha256-report (Join-Path $Run 'SHA256SUMS_COMMITTED_SOURCE.txt')
            if ($LASTEXITCODE -ne 0) { throw 'PINNED SOURCE INTEGRITY FAILED' }
            Write-Host '===== TARGETED TEST =====' -ForegroundColor Cyan
            $Targeted = @('tests/test_cp07_mega07_recovery.py','tests/test_workspace_media_audit.py','tests/test_main_storage_layout.py','tests/test_d_storage.py')
            if (Test-Path -LiteralPath (Join-Path $Root 'tests/test_release_integrity.py')) { $Targeted += 'tests/test_release_integrity.py' }
            if (Test-Path -LiteralPath (Join-Path $Root 'tests/test_ai_review_sync.py')) { $Targeted += 'tests/test_ai_review_sync.py' }
            if (Test-Path -LiteralPath (Join-Path $Root 'tests/test_fix01d1_chat_policy.py')) { $Targeted += 'tests/test_fix01d1_chat_policy.py' }
            if (Test-Path -LiteralPath (Join-Path $Root 'tests/test_cp07_system_preflight.py')) { $Targeted += 'tests/test_cp07_system_preflight.py' }
            if (Test-Path -LiteralPath (Join-Path $Root 'tests/test_cp08_document_intake.py')) { $Targeted += 'tests/test_cp08_document_intake.py' }
            $TargetXml = Join-Path $Run 'targeted-junit.xml'
            & $Py -m pytest -q @Targeted --basetemp (Join-Path $Run 'pytest-targeted') --junitxml $TargetXml
            $TargetExit = $LASTEXITCODE
            Publish-ReviewTest 'TARGETED' $TargetXml $TargetExit
            if ($TargetExit -ne 0) { throw 'TARGETED TEST FAILED' }
            Write-Host '===== FULL REGRESSION =====' -ForegroundColor Cyan
            $FullXml = Join-Path $Run 'full-junit.xml'
            & $Py -m pytest -q tests --basetemp (Join-Path $Run 'pytest-full') --junitxml $FullXml
            $FullExit = $LASTEXITCODE
            Publish-ReviewTest 'FULL' $FullXml $FullExit
            if ($FullExit -ne 0) { throw 'FULL REGRESSION FAILED' }
            # The Studio test directory does not collect Gateway-local unittest
            # modules. Reuse its existing interpreter; never install or start
            # the production service. The offline HF10 tests use ephemeral ports.
            $GatewayPolicyTest = Join-Path $GptRoot 'test_fix01d1_chat_policy.py'
            if ($GatewayDiff.Count -and (Test-Path -LiteralPath $GatewayPolicyTest -PathType Leaf)) {
                Write-Host '===== GPT2API OFFLINE REGRESSION / CHAT ONLY =====' -ForegroundColor Cyan
                $GatewayPy = Join-Path $GptRoot '.venv\Scripts\python.exe'
                if (!(Test-Path -LiteralPath $GatewayPy -PathType Leaf)) { throw 'EXISTING GPT2API TEST ENVIRONMENT REQUIRED; no automatic setup.' }
                $GatewayLocal = Join-Path $TestHome 'gateway-localappdata'
                New-Item -ItemType Directory -Path $GatewayLocal -Force | Out-Null
                $OldGatewayLocal = [Environment]::GetEnvironmentVariable('LOCALAPPDATA','Process')
                $OldNoProxy = [Environment]::GetEnvironmentVariable('NO_PROXY','Process')
                Push-Location $GptRoot
                try {
                    [Environment]::SetEnvironmentVariable('LOCALAPPDATA',$GatewayLocal,'Process')
                    [Environment]::SetEnvironmentVariable('NO_PROXY','localhost,127.0.0.1','Process')
                    & $GatewayPy -c "import sys,struct,jwt; assert sys.version_info[:2]==(3,12) and struct.calcsize('P')==8"
                    if ($LASTEXITCODE -ne 0) { throw 'GPT2API OFFLINE TEST PREFLIGHT FAILED' }
                    & $GatewayPy -m unittest -v test_gateway_hf10 test_hf16_fix01_stream test_fix01d1_chat_policy
                    if ($LASTEXITCODE -ne 0) { throw 'GPT2API OFFLINE REGRESSION FAILED' }
                    Write-Host 'GPT2API OFFLINE REGRESSION PASS; existing service unchanged.'
                } finally {
                    [Environment]::SetEnvironmentVariable('LOCALAPPDATA',$OldGatewayLocal,'Process')
                    [Environment]::SetEnvironmentVariable('NO_PROXY',$OldNoProxy,'Process')
                    Pop-Location
                }
            }
        } finally {
            foreach ($k in $Old.Keys) { [Environment]::SetEnvironmentVariable($k,$Old[$k],'Process') }
        }
        Write-Host '===== EXISTING KEY SOURCE / PATH CHECK =====' -ForegroundColor Cyan
        if (!$ActivateDStorage) {
            foreach ($h in $Heads) {
                & (Join-Path $Root 'OPEN_MAIN_WORKSPACE.ps1') -CheckOnly -DataHome $h -MuseHome $MuseHome -GptRoot $GptRoot
            }
        } else {
            Write-Host 'D storage preflight follows source promotion, before push.'
        }
        Write-Host '===== LOCAL STORAGE / GIT MEDIA AUDIT =====' -ForegroundColor Cyan
        & $Py (Join-Path $Root 'workspace_media_audit.py') --root $Root --ref $Commit --report (Join-Path $Run 'MEDIA_AUDIT_LOCAL.json')
        if ($LASTEXITCODE -ne 0) { throw 'MEDIA AUDIT FAILED' }
        Assert-Clean
    } catch {
        if ($Switched) {
            try {
                Assert-Clean
                if ($PreviousBranch -eq 'main') {
                    Git-Run checkout --no-overwrite-ignore --no-recurse-submodules main
                } else {
                    Git-Run checkout --detach --no-overwrite-ignore --no-recurse-submodules $Before
                }
                Write-Host 'SOURCE ROLLBACK OK' -ForegroundColor Yellow
            } catch { Write-Warning "Rollback needs review; backup ref: $Ref" }
        }
        throw
    }

    # Only a verified fast-forward is allowed. No force push; a remote change
    # after the initial fetch will be rejected by ordinary git push.
    Write-Host '===== PROMOTE MAIN =====' -ForegroundColor Cyan
    Assert-Clean
    if ((Git-Run rev-parse refs/heads/main).Trim() -ne $LocalMain) { throw 'LOCAL MAIN CHANGED - stop before integration.' }
    Assert-Ancestor $LocalMain $Commit
    Git-Run branch -f main $Commit
    Git-Run checkout --no-overwrite-ignore --no-recurse-submodules main
    if ($ActivateDStorage) {
        Write-Host '===== ACTIVATE PHYSICAL D STORAGE =====' -ForegroundColor Cyan
        $PreviousBytecode = $env:PYTHONDONTWRITEBYTECODE
        try {
            $env:PYTHONDONTWRITEBYTECODE = '1'
            & $Py (Join-Path $Root 'ACTIVATE_D_STORAGE.py') --apply --copy-legacy
            if ($LASTEXITCODE -ne 0) { throw 'D STORAGE ACTIVATION FAILED; no push or C fallback.' }
            & (Join-Path $Root 'OPEN_MAIN_WORKSPACE.ps1') -CheckOnly
        } finally {
            $env:PYTHONDONTWRITEBYTECODE = $PreviousBytecode
        }
        Assert-Clean
    }
    Git-Run push origin refs/heads/main:refs/heads/main
    if ($ReviewEnabled) {
        Write-Host '===== AI REVIEW SOURCE / REPORT PUBLICATION =====' -ForegroundColor Cyan
        try {
            $PrevReviewBytecode = $env:PYTHONDONTWRITEBYTECODE
            try {
                $env:PYTHONDONTWRITEBYTECODE = '1'
                & $Py (Join-Path $Root 'AI_REVIEW_SYNC.py') --publish
                if ($LASTEXITCODE -ne 0) { Write-Warning 'AI REVIEW publication incomplete; source update remains accepted.' }
            } finally { $env:PYTHONDONTWRITEBYTECODE = $PrevReviewBytecode }
        } catch { Write-Warning 'AI REVIEW publication incomplete; source update remains accepted.' }
    }
    Write-Host '===== MAIN WORKSPACE TRANSITION PASS =====' -ForegroundColor Green
    Write-Host "MAIN: $Commit"
    Write-Host "BACKUP AND LOCAL AUDIT: $Run"
    if ($ActivateDStorage) { Write-Host 'D STORAGE ACTIVE; legacy ORIGINAL archive only.' }
    Write-Host 'Original data and gateways preserved; no originals deleted.'
    Write-Host 'Open active workspace: OPEN_MAIN_WORKSPACE.ps1'
    Write-Host 'Open existing live film: OPEN_MAIN_WORKSPACE.ps1 -LiveFilm'
} finally {
    Pop-Location
}
