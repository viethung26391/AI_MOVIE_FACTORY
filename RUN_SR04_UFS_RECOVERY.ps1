[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$SourceRoot,
    [Parameter(Mandatory=$true)][string]$Commit
)
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path -LiteralPath $SourceRoot).Path
$Parent = Split-Path $Root -Parent
$Backups = Join-Path $Parent '07. BACKUPS\MAIN_UPDATES'
$Py = Join-Path $Root '.venv\Scripts\python.exe'
$Main = 'f23ac8c0b1edef9db8dd7fa2a18c974001d1bfc0'
$Branch = 'gpt/mega08-fix01d1-unified-review-candidate'
$Film = 'MOV_932CE4F933'
$OldStage = Join-Path $Backups 'SR04_UFS_FIX_ALL_20261202_121546_465c289b'
$Live = Join-Path $OldStage 'live-data'
$BundleSha = '4f8293465895fb0dad04d1de4dee12040623ba98a1dbc7d9adf0b50c2600656d'
$Bundle = Join-Path $Live ('ufs_library\' + $BundleSha + '.zip')
function G {
    & git -C $Root @args
    if ($LASTEXITCODE -ne 0) { throw ('GIT FAILED: ' + ($args -join ' ')) }
}
if ($Commit -notmatch '^[0-9a-f]{40}$') { throw 'EXACT COMMIT REQUIRED' }
if ((G rev-parse HEAD).Trim() -ne $Main) { throw 'MAIN HEAD CHANGED' }
if (@(G status --porcelain --untracked-files=normal).Count) { throw 'DIRTY MAIN - NO OVERWRITE' }
if ((G remote get-url origin).Trim() -notmatch '(^|[:/])viethung26391/AI_MOVIE_FACTORY(\.git)?$') { throw 'WRONG REPOSITORY' }
G cat-file -e ($Commit+'^{commit}')
G merge-base --is-ancestor $Main $Commit
G merge-base --is-ancestor $Commit ('refs/remotes/origin/'+$Branch)
$old = Get-Content -LiteralPath (Join-Path $OldStage 'status.json') -Raw | ConvertFrom-Json
if ($old.offline -ne 'PASS' -or $old.live_home -ne $Live) { throw 'LIVE HOME IDENTITY MISMATCH' }
if (@(Get-CimInstance Win32_Process | Where-Object {
    $_.Name -match '^python.*\.exe$' -and $_.CommandLine -and
    $_.CommandLine -like '*MAIN_UPDATES*' -and $_.CommandLine -like '*launch.py*'
}).Count) { throw 'CLOSE OLD TEST STUDIO FIRST' }
if ((Get-FileHash -LiteralPath $Bundle -Algorithm SHA256).Hash -ne $BundleSha) { throw 'UFS ZIP HASH MISMATCH' }
$Stage = Join-Path $Backups ('SR04_UFS_RECOVERY_ALL_'+(Get-Date -Format 'yyyyMMdd_HHmmss')+'_'+[guid]::NewGuid().ToString('N').Substring(0,8))
New-Item -ItemType Directory -Path $Stage | Out-Null
$State = [ordered]@{commit=$Commit; offline='NOT_RUN'; live='NOT_RUN'; main_updated=$false; live_home=$Live; release_count_increment=0}
function Save-State { $State | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $Stage 'status.json') -Encoding UTF8 }
Save-State
$CheckFile = Join-Path $Stage 'check_receipts.py'
@'
import json,sys,hashlib
from pathlib import Path
home=Path(sys.argv[1]).resolve()
pid='MOV_932CE4F933'
def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def digest(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
cp=load(home/'gpt2api_link'/pid/'current.json')
assert cp['project_id']==pid and cp['request_id']=='REQ_E787A4AD10134A' and cp['state'] in ('CP07_PENDING','DRAFT_READY','IMPORT_PENDING','IMPORTED')
if cp['state']!='CP07_PENDING':
    result=Path(cp['result_path']).resolve()
    assert home in result.parents and result.is_file()
    assert hashlib.sha256(result.read_bytes()).hexdigest()==cp['result_sha256']
print('CURRENT CHECKPOINT:',cp['state'])
req=Path(cp['request_path']).resolve()
assert home in req.parents
assert hashlib.sha256(req.read_bytes()).hexdigest()==cp['request_sha256']=='5f917942eb83e23ac6bbbb1fe05874fc5b01177d8994bb76f42b6facdae7abf6'
root=home/'hf16'/pid/'unified_text_v1'
base='PKG_2eca1d502dfa7d10c91d9ce8b237956255880daa063fdd318a677d3ab86cafcf'
draft=load(root/(base+'_DRAFT.json'))
value=load(root/(base+'_DRAFT.result.json'))
assert draft['state']=='COMPLETED' and digest(value)==draft['result_sha256']=='b568466a1d1111f0abfd59c8c7df90a30659be18fff0ebb7439a042f2c7548e5'
assert len(value['scenes'])==4
done=0
for p in root.glob(base+'_SC_*.json'):
    if p.name.endswith('.result.json'):continue
    r=load(p)
    if r.get('state')=='COMPLETED':
        assert digest(load(root/(p.stem+'.result.json')))==r['result_sha256']
        done+=1
assert done>=3,done
failed=load(root/(base+'_SC_34e50cfcff06515672960cd7a91fd14e.json'))
assert failed['state'] in ('UNKNOWN','COMPLETED') and failed['provider']=='MUSE'
job=load(home/'hf16'/pid/'runtime_studio'/'muse'/'2322000d259cf8c4440251533938a8cb303104c096183928a9b6a3ce58864c37.json')
assert job['state'] in ('UNKNOWN','COMPLETED')
if job['state']=='UNKNOWN':assert job['stage']=='RESPONSE_RECEIVE' and job['safe_retry'] is False
assert hashlib.sha256(job['outbound_prompt'].encode()).hexdigest()==job['prompt_sha256']
print('ORIGINAL GPT DRAFT + MUSE RECEIPTS + CURRENT CHECKPOINT: PASS')
if cp['state']=='IMPORTED':
    import sqlite3
    db=home/'studio.db'
    expected={
      'J_6A189E2362AC':'task_3058fa7c6def4af1947f',
      'J_04F94484F46D':'task_101dd8f64a2b47c18afd',
      'J_9A1FB1A05748':'task_5617f92bab5e4c7e9223',
      'J_7243B9C0F9F8':'task_a1b02c859012424d984e',
      'J_E4A0FC4A3721':'task_fd2740af3e854d389d91',
      'J_9EB91F899C92':'task_61c02ff4923f4e7ca622',
      'J_01439596C406':'task_c7feb35fd3d14f1f92a5',
      'J_C74FED2F42D4':'task_3d49a2b35f5049abba83',
      'J_B121A7141DCE':'task_8b715d7728704a06ac72'}
    from contextlib import closing
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as conn:
        for jid,remote in expected.items():
            row=conn.execute('SELECT project_id,provider_jobid,status,media_path FROM muse_jobs WHERE id=?',(jid,)).fetchone()
            assert row and row[:2]==(pid,remote) and row[2].upper()=='DOWNLOADED' and Path(row[3]).is_file(),('EXISTING MEDIA IDENTITY',jid)
    print('NINE ORIGINAL MASTER MEDIA IDS / FILES: PASS (no submission)')

'@ | Set-Content -LiteralPath $CheckFile -Encoding UTF8
try {
    & $Py -B $CheckFile $Live
    if ($LASTEXITCODE -ne 0) { throw 'RECEIPT CHECK FAILED - NO WRITE' }
    & robocopy $Live (Join-Path $Stage 'live-backup') /E /XJ /R:1 /W:1 /NFL /NDL /NP
    if ($LASTEXITCODE -ge 8) { throw 'LIVE BACKUP FAILED' }
    $Archive=Join-Path $Stage 'updater.zip'
    G archive --format=zip ('--output='+$Archive) $Commit UPDATE_MAIN_WORKSPACE.ps1
    Expand-Archive -LiteralPath $Archive -DestinationPath $Stage
    $Prior=@(Get-ChildItem -LiteralPath $Backups -Directory -Filter 'transition_*' | ForEach-Object FullName)
    $State.offline='RUNNING'; Save-State
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Stage 'UPDATE_MAIN_WORKSPACE.ps1') -SourceRoot $Root -Commit $Commit -VerifyOnly -SR04 -UFSBundle $Bundle
    if ($LASTEXITCODE -ne 0) { throw 'WINDOWS REGRESSION FAILED' }
    $New=@(Get-ChildItem -LiteralPath $Backups -Directory -Filter 'transition_*' | Where-Object {$_.FullName -notin $Prior})
    if ($New.Count -ne 1) { throw 'CANDIDATE IDENTITY ERROR' }
    $Run=$New[0].FullName; $Candidate=Join-Path $Run 'candidate'
    $CandidateHead=(& git -C $Candidate rev-parse HEAD).Trim()
    if ($LASTEXITCODE -ne 0 -or $CandidateHead -ne $Commit) { throw 'CANDIDATE SHA MISMATCH' }
    foreach ($name in @('sr04-ufs-junit.xml','targeted-junit.xml','full-junit.xml','gateway-junit.xml')) {
        if (!(Test-Path -LiteralPath (Join-Path $Run $name) -PathType Leaf)) { throw ('MISSING TEST REPORT: '+$name) }
        [xml]$report=Get-Content -LiteralPath (Join-Path $Run $name) -Raw
        $suites=@($report.SelectNodes('/testsuite | /testsuites/testsuite'))
        if (!$suites.Count) { throw ('INVALID TEST REPORT: '+$name) }
        foreach ($s in $suites) {
            if ([int]$s.tests -le 0 -or [int]$s.failures -ne 0 -or [int]$s.errors -ne 0 -or [int]$s.skipped -ne 0) { throw ('TEST FAIL: '+$name) }
        }
    }
    if ((G rev-parse HEAD).Trim() -ne $Main) { throw 'MAIN CHANGED' }
    $State.offline='PASS'; $State['reports']=$Run; $State['candidate']=$Candidate; Save-State
    $Policy=Get-Content -LiteralPath (Join-Path $Parent '02. DATA\d_drive_policy.json') -Raw | ConvertFrom-Json
    $Layout=Get-Content -LiteralPath (Join-Path $Parent '02. DATA\workspace_layout.json') -Raw | ConvertFrom-Json
    if ($Policy.state -ne 'READY' -or $Layout.state -ne 'READY' -or $Policy.muse_home -ne $Layout.muse_home) { throw 'WORKSPACE NOT READY' }
    $Temp=Join-Path $Live 'temp'; New-Item -ItemType Directory -Path $Temp -Force | Out-Null
    $Vars=@{
        HUNGPV_MOVIE_HOME=$Live
        HUNGPV_EXPECTED_TEST_HOME=$Live
        HUNGPV_TEST_PROFILE_SOURCE_ROOT=$Root
        HUNGPV_MUSE_GATEWAY_HOME=[string]$Layout.muse_home
        HUNGPV_MUSE_KEY_SOURCE_HOME=[string]$Layout.muse_home
        HUNGPV_GPT_GATEWAY_ROOT=[string]$Layout.gpt_source
        HUNGPV_DISABLE_AUTO_GATEWAYS=$null
        HUNGPV_WORKSPACE_LAYOUT_ACTIVE=$null
        HUNGPV_D_STORAGE_ROOT=$null
        HUNGPV_GATEWAY_LOG_ROOT=$null
        QT_QPA_PLATFORM=$null
        PYTHONDONTWRITEBYTECODE='1'
        TEMP=$Temp;TMP=$Temp;TMPDIR=$Temp
        HF_HOME=(Join-Path $Live 'hf-cache')
        TORCH_HOME=(Join-Path $Live 'torch-cache')
        XDG_CACHE_HOME=(Join-Path $Live 'xdg-cache')
    }
    $OldEnv=@{}
    Push-Location -LiteralPath $Candidate
    try {
        foreach ($k in $Vars.Keys) {
            $OldEnv[$k]=[Environment]::GetEnvironmentVariable($k,'Process')
            [Environment]::SetEnvironmentVariable($k,$Vars[$k],'Process')
        }
        & $Py -B $CheckFile $Live
        if ($LASTEXITCODE -ne 0) { throw 'RECEIPT CHANGED BEFORE LAUNCH' }
        & $Py -B -c "import os; from pathlib import Path; from app.workspace_paths import configure_launch; configure_launch(Path.cwd()); from app.ui import APP_HOME; from app.cp07_live_profile_bridge import source; from app.cp07_studio_candidate import verified_checkpoint,verified_draft; from app.cp07_ufs_auto import enabled; from app.cp07_system_preflight import resolve_model,studio_model_source; assert APP_HOME.resolve()==Path(os.environ['HUNGPV_EXPECTED_TEST_HOME']).resolve(); assert source(APP_HOME) is not None; owner,rec=verified_checkpoint(APP_HOME,'MOV_932CE4F933'); assert enabled(owner); verified_draft(APP_HOME,'MOV_932CE4F933') if rec['state']!='CP07_PENDING' else None; print('ASR MODEL:',resolve_model(studio_model_source(Path.cwd(),APP_HOME),'')); print('EXACT LIVE DATA / EXISTING PROFILES / AUTO CONSENT PASS')"
        if ($LASTEXITCODE -ne 0) { throw 'LIVE PREFLIGHT FAILED' }
        Write-Host '===== MASTER QC RECEIVER / EXACT INSTALLED SOURCE / SAFE ACTIVATION =====' -ForegroundColor Cyan
        & $Py -B (Join-Path $Candidate 'APPLY_MASTER_QC_RECEIVER.py') ([string]$Layout.muse_home) $Stage
        if ($LASTEXITCODE -ne 0) { throw 'MASTER QC RECEIVER ACTIVATION FAILED - NO LIVE LAUNCH' }
        $State['master_qc_receiver']='MASTER_QC_RECEIVER_V2'
        $State.live='RESUME_PENDING';Save-State
        Write-Host 'ALL WINDOWS OFFLINE TESTS PASS - OPEN EXISTING FILM' -ForegroundColor Green
        Write-Host 'Saved automatic Gateway flags and original profile metadata are inherited. No main update.'
        Write-Host 'Nine existing Master media IDs verified. San xuat phim / Tiep tuc resumes exact Master checkpoint. No new film or screenplay.'
        & $Py -B (Join-Path $Candidate 'launch.py')
        if ($LASTEXITCODE -ne 0) { throw 'LIVE STUDIO FAILED' }
        $State.live='GUI_CLOSED_REVIEW_REQUIRED'
    } finally {
        foreach ($k in $OldEnv.Keys) { [Environment]::SetEnvironmentVariable($k,$OldEnv[$k],'Process') }
        Pop-Location
    }
} catch {
    if ($State.offline -eq 'RUNNING') { $State.offline='FAILED_OR_INCOMPLETE' }
    $State['error']=$_.Exception.Message
    throw
} finally {
    Save-State
    Write-Host ('STATUS: '+(Join-Path $Stage 'status.json'))
    Write-Host 'RELEASE COUNT INCREMENT: 0'
}
