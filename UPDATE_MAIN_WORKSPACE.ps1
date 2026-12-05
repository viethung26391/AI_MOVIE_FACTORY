[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$SourceRoot,
    [Parameter(Mandatory=$true)][string]$Commit,
    [switch]$ActivateDStorage,
    [switch]$EnableAIReview,
    [switch]$VerifyOnly,
    [switch]$SR01,
    [switch]$SR02,
    [switch]$SR03,
    [switch]$SR04,
    [switch]$CenterCandidate,
    [string]$UFSBundle
)
$ErrorActionPreference = 'Stop'
if ($CenterCandidate -and (!$VerifyOnly -or !$SR04)) { throw 'CenterCandidate requires VerifyOnly and SR04; no install or production.' }
if ($SR04 -and !$VerifyOnly) { throw 'SR04 UFS is an acceptance candidate; release requires verified full Windows and LIVE evidence first.' }
if ($SR04 -and [string]::IsNullOrWhiteSpace($UFSBundle)) { throw 'SR04 requires the approved original UFS ZIP.' }
if ($VerifyOnly -and $ActivateDStorage) { throw 'VerifyOnly cannot activate or migrate storage.' }
if (($SR01 -or $SR02 -or $SR03) -and $ActivateDStorage) { throw 'SR acceptance cannot migrate storage.' }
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
    if (!$ReviewEnabled) { return $true }
    $ReviewScript = Join-Path $TestRoot 'AI_REVIEW_SYNC.py'
    if (!(Test-Path -LiteralPath $ReviewScript -PathType Leaf)) { return $false }
    try {
        $ReviewArgs = @('--test-result',$Suite,'--junit',$JUnit,'--exit-code',$ExitCode,'--expected-commit',$Commit)
        if ($VerifyOnly) { $ReviewArgs += @('--workspace-source',$Root) }
        & $Py $ReviewScript @ReviewArgs | Out-Host
        if ($LASTEXITCODE -ne 0) { Write-Warning 'AI REVIEW test projection unavailable; local JUnit retained.'; return $false }
        return $true
    } catch { Write-Warning 'AI REVIEW test projection unavailable; local JUnit retained.'; return $false }
}
function Assert-Clean {
    $d = @(Git-Run status --porcelain --untracked-files=normal)
    if ($d.Count) { $d | Write-Host; throw 'DIRTY SOURCE - no overwrite; review local changes.' }
}
function Assert-Ancestor([string]$Old,[string]$New) {
    & git merge-base --is-ancestor $Old $New
    if ($LASTEXITCODE -ne 0) { throw 'DIVERGED HISTORY - no overwrite or force push.' }
}
function Test-CompleteJUnit([string]$JUnit,[int]$Minimum) {
    # Exit code zero alone is insufficient for an all-PASS claim.
    & $Py -c "import sys,json; from AI_REVIEW_SYNC import test_summary; r=test_summary(sys.argv[1]); print('JUNIT COUNTS:',json.dumps({k:r.get(k) for k in ('state','tests','failures','errors','skipped','counts_consistent')})); sys.exit(0 if r.get('state')=='PARSED' and r.get('counts_consistent') is True and r.get('tests',0)>=int(sys.argv[2]) and all(r.get(k)==0 for k in ('failures','errors','skipped')) else 1)" $JUnit $Minimum | Out-Host
    return ($LASTEXITCODE -eq 0)
}
function Invoke-OfflineChecks {
    param([string]$TestRoot)
    Push-Location $TestRoot
    try {
        $TestHome = Join-Path $Run 'isolated-test-data'
        $TestTemp = Join-Path $Run 'test-temp'
        $TestProfile = Join-Path $TestHome 'profile'
        $TestLocal = Join-Path $TestProfile 'AppData\Local'
        $TestRoaming = Join-Path $TestProfile 'AppData\Roaming'
        foreach ($p in @($TestTemp,$TestLocal,$TestRoaming)) { New-Item -ItemType Directory -Path $p -Force | Out-Null }
        $Failures = @()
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
            # Keep the real Windows profile for Studio Python Store/venv
            # spawn resolution. App homes, temp and cache are isolated above.
            # Gateway-only tests get a separate LOCALAPPDATA below.
            HF_HOME = (Join-Path $TestHome 'hf-cache')
            TORCH_HOME = (Join-Path $TestHome 'torch-cache')
            XDG_CACHE_HOME = (Join-Path $TestHome 'xdg-cache')
            PYTHONPYCACHEPREFIX = $null
            NO_PROXY = 'localhost,127.0.0.1'
        }
        $Old = @{}
        try {
            foreach ($k in $Vars.Keys) {
                $Old[$k] = [Environment]::GetEnvironmentVariable($k,'Process')
                [Environment]::SetEnvironmentVariable($k,$Vars[$k],'Process')
            }
            Write-Host '===== PINNED SOURCE SHA256 / PYTHON SYNTAX =====' -ForegroundColor Cyan
            & $Py (Join-Path $TestRoot 'workspace_media_audit.py') --root $TestRoot --ref $Commit --sha256-report (Join-Path $Run 'SHA256SUMS_COMMITTED_SOURCE.txt')
            if ($LASTEXITCODE -ne 0) { throw 'PINNED SOURCE INTEGRITY FAILED' }
            if ($VerifyOnly -or $SR01 -or $SR02 -or $SR03) {
                Write-Host '===== ACTUAL D STORAGE ROOTS / READ ONLY =====' -ForegroundColor Cyan
                & $Py -c "import sys; from pathlib import Path; from app.d_storage import read_policy,active_roots; s=Path(sys.argv[1]); assert read_policy(s) is not None; r=active_roots(s); print('ACTUAL D ROOTS PASS:',len(r)); print('DIAGNOSTICS BINDING VERIFIED')" $Root
                if ($LASTEXITCODE -ne 0) { $Failures += 'ACTUAL_D_STORAGE_ROOTS' }
            }
            if ($SR04) {
                Write-Host '===== APPROVED UFS ARCHIVE / ALL FOUR RECIPES =====' -ForegroundColor Cyan
                $BundlePath = (Resolve-Path -LiteralPath $UFSBundle).Path
                if ((Get-FileHash -LiteralPath $BundlePath -Algorithm SHA256).Hash.ToLowerInvariant() -ne '4f8293465895fb0dad04d1de4dee12040623ba98a1dbc7d9adf0b50c2600656d') { throw 'UFS ARCHIVE SHA256 MISMATCH' }
                & $Py -B -c "import sys; from pathlib import Path; from app.film_skill_recipe import audit_bundle,compile_research_recipe; raw=Path(sys.argv[1]).read_bytes(); d=audit_bundle(raw); assert set(d['recipes'])=={'HH3D_US','LATMAT_VN','PHIMBO_VN','GENERAL_FILM'}; print('APPROVED UFS ARCHIVE PASS / 4 RECIPES')" $BundlePath
                if ($LASTEXITCODE -ne 0) { throw 'UFS SOURCE AUDIT FAILED' }
                Write-Host '===== UFS ORIGINAL SOURCE RETRIEVAL / ALL RECIPES =====' -ForegroundColor Cyan
                & $Py -B -c "import sys; from pathlib import Path; from app.cp07_ufs_source_retrieval import from_bundle; raw=Path(sys.argv[1]).read_bytes(); stages=('bible','screenplay','script_review','masters','shot_direction','keyframe','video','continuity'); rows=[(r,from_bundle(raw,r,stages,{},budget=36000,quality=True)) for r in ('GENERAL_FILM','HH3D_US','LATMAT_VN','PHIMBO_VN')]; assert all(v['selected_sections']>0 and any(x['group']=='B' for x in v['sections']) for r,v in rows); print([(r,v['indexed_documents'],v['selected_sections']) for r,v in rows])" $BundlePath
                if ($LASTEXITCODE -ne 0) { throw 'UFS ORIGINAL SOURCE RETRIEVAL FAILED' }
                $UfsTests = @('tests/test_film_skill_recipe.py','tests/test_ufs_curated_recipe.py','tests/test_sr04_scene_turns.py','tests/test_cp07_ufs_setup.py','tests/test_cp07_ufs_project_inputs.py','tests/test_cp07_ufs_resume.py','tests/test_cp07_ufs_serial.py','tests/test_cp07_ufs_batch.py','tests/test_cp07_ufs_batch_run.py','tests/test_cp07_ufs_episode_context.py','tests/test_cp07_ufs_serial_author.py','tests/test_cp07_ufs_props.py','tests/test_cp07_ufs_prop_master.py','tests/test_cp07_ufs_frame_review.py','tests/test_cp07_ufs_review_integrity.py','tests/test_cp07_ufs_master_seed.py','tests/test_cp07_ufs_auto.py','tests/test_ufs_publication.py','tests/test_ufs_visual.py','tests/test_ufs_completion.py','tests/test_cp07_studio_candidate.py','tests/test_native_r6.py','tests/test_cp07_master_reference_plan.py','tests/test_cp07_scene_pool.py','tests/test_cp07_film_delivery.py','tests/test_ufs_prompt_engine.py','tests/test_ufs_live_receive_recovery.py','tests/test_cp07_auto_reconnect.py','tests/test_ufs_source_retrieval.py','tests/test_cp07_master_qc_update.py')
                foreach ($f in $UfsTests) { if (!(Test-Path -LiteralPath (Join-Path $TestRoot $f) -PathType Leaf)) { throw ('REQUIRED SR04 TEST MISSING: ' + $f) } }
                $UfsXml = Join-Path $Run 'sr04-ufs-junit.xml'
                & $Py -m pytest -q @UfsTests --basetemp (Join-Path $Run 'pytest-sr04-ufs') --junitxml $UfsXml
                $UfsExit = $LASTEXITCODE
                if (!(Publish-ReviewTest 'SR04_UFS' $UfsXml $UfsExit)) { $Failures += 'REVIEW_SR04_UFS' }
                if ($UfsExit -ne 0 -or !(Test-CompleteJUnit $UfsXml 277)) { $Failures += 'SR04_UFS_INCOMPLETE' }
            }
            Write-Host '===== TARGETED TEST =====' -ForegroundColor Cyan
            $Targeted = @('tests/test_cp07_mega07_recovery.py','tests/test_workspace_media_audit.py','tests/test_main_storage_layout.py','tests/test_d_storage.py','tests/test_r8_hf03_reliability.py')
            if (Test-Path -LiteralPath (Join-Path $TestRoot 'tests/test_release_integrity.py')) { $Targeted += 'tests/test_release_integrity.py' }
            if (Test-Path -LiteralPath (Join-Path $TestRoot 'tests/test_ai_review_sync.py')) { $Targeted += 'tests/test_ai_review_sync.py' }
            if (Test-Path -LiteralPath (Join-Path $TestRoot 'tests/test_fix01d1_chat_policy.py')) { $Targeted += 'tests/test_fix01d1_chat_policy.py' }
            if (Test-Path -LiteralPath (Join-Path $TestRoot 'tests/test_cp07_system_preflight.py')) { $Targeted += 'tests/test_cp07_system_preflight.py' }
            if (Test-Path -LiteralPath (Join-Path $TestRoot 'tests/test_py312_setup.py')) { $Targeted += 'tests/test_py312_setup.py' }
            if (Test-Path -LiteralPath (Join-Path $TestRoot 'tests/test_cp08_document_intake.py')) { $Targeted += 'tests/test_cp08_document_intake.py' }
            $Targeted += @('tests/test_mega10_receiver_preflight.py','tests/test_cp07_zero_extra_credit.py','tests/test_cp07_native_output.py','tests/test_cp07_native_monitor.py','tests/test_cp07_gateway_live.py','tests/test_cp07_scene_advice_recovery.py','tests/test_cp07_conversation_integration.py','tests/test_cp07_native_studio.py','tests/test_cp07_unified_router.py','tests/test_cp07_screenplay_collaboration.py','tests/test_cp07_sr01_release.py','tests/test_cp07_sr02_acceptance.py','tests/test_cp07_conversation.py','tests/test_cp07_conversation_review.py','tests/test_cp07_native_conversation.py','tests/test_cp07_mega01_conversation.py','tests/test_cp07_mega01_release.py','tests/test_muse_monitor_profile_recovery.py','tests/test_cp07_sr02_readiness.py','tests/test_cp07_native_recovery.py','tests/test_cp07_sr03_recovery.py')
            if ($CenterCandidate) { $Targeted += @('tests/test_cp07_hub_boundary.py','tests/test_cp07_center_probe.py','tests/test_cp07_runtime.py') }
            $TargetXml = Join-Path $Run 'targeted-junit.xml'
            & $Py -m pytest -q @Targeted --basetemp (Join-Path $Run 'pytest-targeted') --junitxml $TargetXml
            $TargetExit = $LASTEXITCODE
            if (!(Publish-ReviewTest 'TARGETED' $TargetXml $TargetExit)) { $Failures += 'REVIEW_TARGETED' }
            if ($TargetExit -ne 0) { $Failures += 'TARGETED' }
            elseif (($VerifyOnly -or $SR01 -or $SR02 -or $SR03) -and !(Test-CompleteJUnit $TargetXml 358)) { $Failures += 'TARGETED_INCOMPLETE' }
            Write-Host '===== FULL REGRESSION =====' -ForegroundColor Cyan
            $FullXml = Join-Path $Run 'full-junit.xml'
            & $Py -m pytest -q tests --basetemp (Join-Path $Run 'pytest-full') --junitxml $FullXml
            $FullExit = $LASTEXITCODE
            if (!(Publish-ReviewTest 'FULL' $FullXml $FullExit)) { $Failures += 'REVIEW_FULL' }
            if ($FullExit -ne 0) { $Failures += 'FULL' }
            elseif ($SR04 -and !(Test-CompleteJUnit $FullXml $(if ($CenterCandidate) {1861} else {1807}))) { $Failures += 'FULL_INCOMPLETE' }
            elseif (!$SR04 -and ($VerifyOnly -or $SR01 -or $SR02 -or $SR03) -and !(Test-CompleteJUnit $FullXml 1576)) { $Failures += 'FULL_INCOMPLETE' }
            # Run all five Gateway modules with existing environments, no installation.
            $TestGptRoot = Join-Path $TestRoot 'gateway_gpt2api'
            $GatewayPolicyTest = Join-Path $TestGptRoot 'test_fix01d1_chat_policy.py'
            if ($CenterCandidate) {
                Write-Host 'LEGACY GPT2API INSTALLED RUNTIME TEST: NOT RUN (CENTER CANDIDATE ONLY)' -ForegroundColor Yellow
            } elseif ($VerifyOnly -or $SR01 -or $SR02 -or $SR03 -or ($GatewayDiff.Count -and (Test-Path -LiteralPath $GatewayPolicyTest -PathType Leaf))) {
                Write-Host '===== GPT2API OFFLINE REGRESSION / ALL FIVE MODULES =====' -ForegroundColor Cyan
                $GatewayPy = Join-Path $GptRoot '.venv\Scripts\python.exe'
                $GatewayXml = Join-Path $Run 'gateway-junit.xml'
                $StudioPackages = Join-Path $Root '.venv\Lib\site-packages'
                $GatewayExit = 1
                $SavedGatewayLocal = [Environment]::GetEnvironmentVariable('LOCALAPPDATA','Process')
                [Environment]::SetEnvironmentVariable('LOCALAPPDATA',$TestLocal,'Process')
                try {
                if (Test-Path -LiteralPath $GatewayPy -PathType Leaf) {
                    Push-Location $TestGptRoot
                    try {
                        & $GatewayPy -c "import sys,struct,jwt; assert sys.version_info[:2]==(3,12) and struct.calcsize('P')==8"
                        if ($LASTEXITCODE -eq 0) {
                            & $GatewayPy -c "import sys; sys.path.append(sys.argv.pop(1)); import pytest; raise SystemExit(pytest.main(sys.argv[1:]))" $StudioPackages -q test_gateway_hf10.py test_hf16_fix01_stream.py test_fix01d1_chat_policy.py test_hf16_research_gateway.py test_hf16_v84.py --basetemp (Join-Path $Run 'pytest-gateway') --junitxml $GatewayXml
                            $GatewayExit = $LASTEXITCODE
                        }
                    } finally { Pop-Location }
                }
                } finally { [Environment]::SetEnvironmentVariable('LOCALAPPDATA',$SavedGatewayLocal,'Process') }
                if (!(Publish-ReviewTest 'GATEWAY' $GatewayXml $GatewayExit)) { $Failures += 'REVIEW_GATEWAY' }
                if ($GatewayExit -ne 0) { $Failures += 'GATEWAY' }
                elseif (($VerifyOnly -or $SR01 -or $SR02 -or $SR03) -and !(Test-CompleteJUnit $GatewayXml 57)) { $Failures += 'GATEWAY_INCOMPLETE' }
            }
            if (@(Git-Run status --porcelain --untracked-files=no).Count) { $Failures += 'TRACKED_TEST_SOURCE_DIRTY' }
            if ($VerifyOnly -and $ReviewEnabled) {
                Write-Host '===== PINNED CANDIDATE REVIEW SNAPSHOT =====' -ForegroundColor Cyan
                & $Py (Join-Path $TestRoot 'AI_REVIEW_SYNC.py') --candidate-snapshot --workspace-source $Root --expected-commit $Commit
                if ($LASTEXITCODE -ne 0) { $Failures += 'REVIEW_CANDIDATE_SNAPSHOT' }
            }
            if ($Failures.Count) { throw ('OFFLINE REGRESSION FAILED OR INCOMPLETE: ' + ($Failures -join ', ')) }
        } finally {
            foreach ($k in $Old.Keys) { [Environment]::SetEnvironmentVariable($k,$Old[$k],'Process') }
        }
    } finally { Pop-Location }
}
if ($Commit -notmatch '^[0-9a-f]{40}$') { throw 'Pinned commit required.' }
$ReviewMarker = Join-Path $Parent '02. DATA\ai_review_enabled.json'
$ReviewEnabled = !$CenterCandidate -and ($EnableAIReview -or (Test-Path -LiteralPath $ReviewMarker -PathType Leaf))
$DPolicy = Join-Path $Parent '02. DATA\d_drive_policy.json'
if (Test-Path -LiteralPath $DPolicy -PathType Leaf) {
    $DStoragePolicy = Get-Content -LiteralPath $DPolicy -Raw | ConvertFrom-Json
    if ($DStoragePolicy.state -ne 'READY') { throw 'D STORAGE POLICY NOT READY' }
    $Heads = @((Join-Path $Parent '02. DATA\LIVE_FILM'))
    if ($DStoragePolicy.active_home -ne $Heads[0]) { throw 'D STORAGE HOME MISMATCH' }
} elseif ($ActivateDStorage) {
    # Old C project data is optional for this cutover. Back up the existing
    # active D database; the separate archive step may skip unavailable old data.
    $Heads = @((Join-Path $Parent '02. DATA\LIVE_FILM'))
} else {
    $Heads = @($MuseHome)
    if (Test-Path -LiteralPath (Join-Path $LiveHome 'studio.db') -PathType Leaf) { $Heads += $LiveHome }
}
$RequiredFiles = @($Py)
if (!$CenterCandidate) { $RequiredFiles += @((Join-Path $MuseHome 'gateway\muse2api\.env'),(Join-Path $MuseHome 'gateway\muse2api\app.py'),(Join-Path $GptRoot 'service.py')) }
foreach ($RequiredFile in $RequiredFiles) {
    if (!(Test-Path -LiteralPath $RequiredFile -PathType Leaf)) { throw "Existing required file not found: $RequiredFile" }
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
    if ($VerifyOnly) {
        if (!(Test-Path -LiteralPath $DPolicy -PathType Leaf)) { throw 'VerifyOnly requires active D storage.' }
        # PowerShell variable names are case-insensitive. Keep the D policy
        # separate from loop variables and validate the configured source before
        # creating the detached worktree. Never guess a receiver installation.
        if (!$CenterCandidate) {
        $ReceiverMuseHome = [string]$DStoragePolicy.muse_home
        if ([string]::IsNullOrWhiteSpace($ReceiverMuseHome) -or -not [System.IO.Path]::IsPathRooted($ReceiverMuseHome)) {
            throw 'MUSE RECEIVER HOME MISSING OR INVALID IN D STORAGE POLICY'
        }
        $ReceiverSource = Join-Path -Path $ReceiverMuseHome -ChildPath 'gateway\muse2api'
        if (!(Test-Path -LiteralPath $ReceiverSource -PathType Container)) { throw 'MUSE RECEIVER SOURCE DIRECTORY NOT FOUND' }
        foreach ($ReceiverModule in @('hf16_native_artifacts.py','hf16_text_jobs.py')) {
            if (!(Test-Path -LiteralPath (Join-Path $ReceiverSource $ReceiverModule) -PathType Leaf)) {
                throw "MUSE RECEIVER SOURCE FILE NOT FOUND: $ReceiverModule"
            }
        }
        Write-Host 'MUSE RECEIVER SOURCE PATH PREFLIGHT PASS (READ ONLY)'
        }
        & $Py -c "from pathlib import Path; import sys; root,work=map(Path,sys.argv[1:]); assert root.drive.upper()=='D:' and root.resolve()==root and work.resolve()==work and work==root.parent/'07. BACKUPS'/'MAIN_UPDATES'; print('ISOLATED D BACKUP PATH PASS')" $Root $Work
        if ($LASTEXITCODE -ne 0) { throw 'Verification backup path invalid.' }
    }
    New-Item -ItemType Directory -Path $Run -Force | Out-Null
    $GatewayDiff = @(Git-Run diff --name-only $Before $Commit -- gateway_gpt2api)
    if ($VerifyOnly) {
        $TestRoot = Join-Path $Run 'candidate'
        Write-Host '===== VERIFY ONLY / DETACHED WORKTREE =====' -ForegroundColor Cyan
        Git-Run -c core.autocrlf=false worktree add --detach $TestRoot $Commit
        Write-Host "CANDIDATE: $Commit"
        Write-Host "REPORTS: $Run"
        try {
            if ($CenterCandidate) {
                Write-Host 'LEGACY MUSE RECEIVER INSTALLED SOURCE TEST: NOT RUN (CENTER CANDIDATE ONLY)' -ForegroundColor Yellow
            } else {
            Write-Host '===== MUSE RECEIVER EXACT SOURCE / ISOLATED FIXTURE TEST =====' -ForegroundColor Cyan
            $ReceiverStage = Join-Path $Run 'muse-receiver-candidate'
            if ($SR04) {
                # SR02 is the deployed successor. Test the exact installed bytes,
                # never reapply the historic SR01 patch or restart the gateway.
                Push-Location $TestRoot
                try {
                    & $Py -B -c "import sys; from pathlib import Path; from STAGE_MUSE_RECEIVER_SR02 import CANDIDATE,sha; src,out=map(Path,sys.argv[1:]); assert src.resolve()==src and out.resolve()==out and not out.exists() and src not in out.parents and out not in src.parents; files={k:(src/k).read_bytes() for k in CANDIDATE if (src/k).resolve()==src/k and not (src/k).is_symlink()}; assert {k:sha(v) for k,v in files.items()}==CANDIDATE,'INSTALLED_SR02_RECEIVER_SHA_MISMATCH'; out.mkdir(); [(out/k).write_bytes(v) for k,v in files.items()]; assert {k:sha((out/k).read_bytes()) for k in CANDIDATE}==CANDIDATE; print('EXACT SR02 RECEIVER SOURCE PASS')" $ReceiverSource $ReceiverStage
                    if ($LASTEXITCODE -ne 0) { throw 'SR02 RECEIVER STAGING FAILED' }
                } finally { Pop-Location }
                & $Py -B (Join-Path $TestRoot 'TEST_SR02_RECEIVER.py') $ReceiverStage | Tee-Object -FilePath (Join-Path $Run 'muse-receiver-fixture.log') | Out-Host
                if ($LASTEXITCODE -ne 0 -or !(Select-String -LiteralPath (Join-Path $Run 'muse-receiver-fixture.log') -Pattern 'Ran 13 tests' -Quiet)) { throw 'SR02 RECEIVER FIXTURE FAILED' }
            } else {
                & $Py -B (Join-Path $TestRoot 'STAGE_MUSE_RECEIVER.py') $ReceiverSource $ReceiverStage
                if ($LASTEXITCODE -ne 0) { throw 'MUSE RECEIVER SOURCE STAGING FAILED' }
                & $Py -B (Join-Path $TestRoot 'TEST_STAGED_MUSE_RECEIVER.py') $ReceiverStage | Tee-Object -FilePath (Join-Path $Run 'muse-receiver-fixture.log') | Out-Host
                if ($LASTEXITCODE -ne 0) { throw 'MUSE RECEIVER FIXTURE FAILED' }
            }
            Write-Host 'MUSE RECEIVER FIXTURE PASS - STAGED ONLY, NOT INSTALLED' -ForegroundColor Green
            }
            Invoke-OfflineChecks -TestRoot $TestRoot
            if ($CenterCandidate) {
                Write-Host '===== CENTER CANDIDATE STUDIO OFFLINE PASS ONLY =====' -ForegroundColor Green
                $CenterStatus = 'NOT_CONFIGURED'
                if ($env:HUNGPV_CENTER_SDK_ROOT -and $env:HUNGPV_MOVIE_CENTER_CREDENTIAL) {
                    # Only scoped SDK observation. No enrollment, token output or provider action.
                    $CenterStatus = 'PREFLIGHT_BLOCKED'
                    $CenterJson = & $Py -E -s -B -X utf8 (Join-Path $TestRoot 'CHECK_GATEWAY_CENTER.py') --sdk-root $env:HUNGPV_CENTER_SDK_ROOT --credential $env:HUNGPV_MOVIE_CENTER_CREDENTIAL
                    if ($LASTEXITCODE -eq 0) {
                        try {
                            $CenterResult = ($CenterJson -join "`n") | ConvertFrom-Json
                            if ($CenterResult.connection -eq 'PREFLIGHT_VERIFIED' -and $CenterResult.tool_id -eq 'ai_movie_factory' -and $CenterResult.production_ready -is [bool] -and !$CenterResult.production_ready -and $CenterResult.dispatch_enabled -is [bool] -and !$CenterResult.dispatch_enabled) {
                                $CenterStatus = 'PREFLIGHT_VERIFIED'
                                $CenterResult | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath (Join-Path $Run 'center-observation.json') -Encoding UTF8
                            }
                        } catch { $CenterStatus = 'PREFLIGHT_BLOCKED' }
                    }
                }
                Write-Host "CENTER CONNECTION: $CenterStatus (no production dispatch)"
                [ordered]@{commit=$Commit;studio_offline='PASS';legacy_gateway_runtime='NOT_RUN';center_preflight=$CenterStatus;center_provider_live='NOT_RUN';production_dispatch=$false;main_updated=$false;release_count_increment=0} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $Run 'center-candidate-status.json') -Encoding UTF8
            } else { Write-Host '===== VERIFY ONLY OFFLINE PASS =====' -ForegroundColor Green }
            Write-Host 'Production database backup/rollback, real launcher and live production are separate acceptance gates.'
        } finally {
            if ((Git-Run rev-parse HEAD).Trim() -ne $Before) { throw 'MAIN HEAD CHANGED DURING VERIFICATION' }
            Assert-Clean
            Write-Host "MAIN UNCHANGED: $Before"
            Write-Host "CANDIDATE WORKTREE RETAINED: $TestRoot"
            Write-Host "REPORTS: $Run"
        }
        return
    }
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
    if ($GatewayDiff.Count) {
        Write-Host 'Gateway source changes (running service is NOT restarted):'
        $GatewayDiff | Write-Host
    }
    $Switched = $false
    try {
        Git-Run checkout --detach --no-overwrite-ignore --no-recurse-submodules $Commit
        $Switched = $true
        Invoke-OfflineChecks -TestRoot $Root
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
