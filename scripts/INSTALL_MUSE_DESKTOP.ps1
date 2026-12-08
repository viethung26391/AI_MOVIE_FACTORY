param(
    [string]$InstallRoot = 'D:\HUNGPV_MUSE_MOVIE_FACTORY_PRO',
    [string]$Data = 'D:\HUNGPV_MUSE_MOVIE_FACTORY_PRO_TEST\PROJECTS',
    [string]$Python = 'D:\10. AI_Film_Studio\01. Muse Video\.venv\Scripts\python.exe'
)
$ErrorActionPreference = 'Stop'
$Release = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$PythonW = Join-Path (Split-Path $Python) 'pythonw.exe'
if (!(Test-Path -LiteralPath $Python) -or !(Test-Path -LiteralPath $PythonW)) {
    throw 'EXISTING PYTHON/PYTHONW NOT FOUND'
}
New-Item -ItemType Directory -Path $InstallRoot,$Data -Force | Out-Null

Write-Host '=== DESKTOP SOURCE + TEST ===' -ForegroundColor Cyan
Push-Location $Release
try {
    $Head = (& git rev-parse HEAD).Trim()
    if ($LASTEXITCODE -ne 0) { throw 'GIT HEAD FAILED' }
    $Status = & git status --porcelain
    if ($LASTEXITCODE -ne 0 -or $Status) { throw 'RELEASE WORKTREE NOT CLEAN' }
    $Files = @(
        'app/providers.py',
        'app/muse_direct_connection.py',
        'app/muse_multi_video.py',
        'app/muse_post_import.py',
        'app/muse_post_progress.py',
        'app/muse_responsiveness.py',
        'tests/test_muse_responsiveness.py',
        'tests/test_muse_post_progress.py',
        'tests/test_muse_post_import.py',
        'tests/test_muse_multi_video.py',
        'app/muse_movie_pilot.py',
        'app/muse_desktop_window.py',
        'app/muse_desktop_upgrade.py',
        'app/muse_desktop_credentials.py',
        'web/muse_movie_factory.html',
        'tests/test_muse_desktop.py',
        'tests/test_muse_desktop_upgrade.py',
        'app/muse_master_live.py',
        'app/muse_master_queue.py',
        'app/muse_pool_diagnostics.py',
        'app/muse_parallel_submit.py',
        'app/muse_episode_planner.py',
        'tests/test_muse_episode_planner.py',
        'tests/test_muse_parallel_submit.py',
        'tests/test_muse_pool_diagnostics.py',
        'app/muse_project_lifecycle.py',
        'tests/test_muse_project_lifecycle.py',
        'tests/test_muse_master_queue.py',
        'tests/test_muse_master_live.py',
        'app/muse_studio_post.py',
        'app/muse_smart_cut.py',
        'app/muse_frame_editor.py',
        'app/muse_global_editor.py',
        'tests/test_muse_global_editor.py',
        'tests/test_muse_frame_editor.py',
        'tests/test_muse_smart_cut.py',
        'app/muse_shot_cards.py',
        'app/muse_auto_production.py',
        'tests/test_muse_auto_production.py',
        'tests/test_muse_shot_cards.py',
        'app/media.py',
        'app/postproduction.py',
        'app/dialogue_r7.py',
        'tests/test_muse_quiet_media.py',
        'tests/test_muse_master_automatic.py',
        'tests/test_muse_inline_post.py',
        'scripts/INSTALL_MUSE_DESKTOP.ps1'
    )
    foreach ($File in $Files) {
        $Expected = (& git rev-parse ("{0}:{1}" -f $Head,$File)).Trim()
        if ($LASTEXITCODE -ne 0) { throw 'BLOB LOOKUP FAILED' }
        $Actual = (& git hash-object "--path=$File" -- $File).Trim()
        if ($LASTEXITCODE -ne 0 -or $Expected -ne $Actual) { throw "SOURCE MISMATCH $File" }
        Get-FileHash -LiteralPath $File -Algorithm SHA256 | Format-List
    }
    & $Python -B -m unittest discover -s tests -p 'test_muse_desktop.py' -v
    if ($LASTEXITCODE -ne 0) { throw 'DESKTOP TEST FAILED' }
    & $Python -B -m unittest discover -s tests -p 'test_muse_multi_video.py' -v
    if ($LASTEXITCODE -ne 0) { throw 'MULTI VIDEO RECOVERY TEST FAILED' }
    & $Python -B -m unittest discover -s tests -p 'test_muse_post_import.py' -v
    if ($LASTEXITCODE -ne 0) { throw 'LOCAL POST IMPORT TEST FAILED' }
    & $Python -B -m unittest discover -s tests -p 'test_muse_post_progress.py' -v
    if ($LASTEXITCODE -ne 0) { throw 'POST PROGRESS TEST FAILED' }
    & $Python -B -m unittest discover -s tests -p 'test_muse_responsiveness.py' -v
    if ($LASTEXITCODE -ne 0) { throw 'RESPONSIVENESS TEST FAILED' }
    & $Python -B -m unittest discover -s tests -p 'test_muse_desktop_upgrade.py' -v
    if ($LASTEXITCODE -ne 0) { throw 'DESKTOP UPGRADE TEST FAILED' }
    & $Python -B -m unittest discover -s tests -p 'test_muse_quiet_media.py' -v
    if ($LASTEXITCODE -ne 0) { throw 'QUIET MEDIA TEST FAILED' }
    & $Python -B -m unittest discover -s tests -p 'test_muse_auto_production.py' -v
    if ($LASTEXITCODE -ne 0) { throw 'AUTO PRODUCTION TEST FAILED' }
    & $Python -B -m unittest discover -s tests -p 'test_muse_shot_cards.py' -v
    if ($LASTEXITCODE -ne 0) { throw 'SCENE CARD TEST FAILED' }
    & $Python -B -m unittest discover -s tests -p 'test_muse_master_automatic.py' -v
    if ($LASTEXITCODE -ne 0) { throw 'MASTER AUTOMATION TEST FAILED' }
    & $Python -B -m unittest discover -s tests -p 'test_muse_smart_cut.py' -v
    if ($LASTEXITCODE -ne 0) { throw 'SMART CUT PROXY TEST FAILED' }
    & $Python -B -m unittest discover -s tests -p 'test_muse_frame_editor.py' -v
    if ($LASTEXITCODE -ne 0) { throw 'FRAME EDITOR V2.7 REGRESSION FAILED' }
    & $Python -B -m unittest discover -s tests -p 'test_muse_global_editor.py' -v
    if ($LASTEXITCODE -ne 0) { throw 'GLOBAL FRAME EDITOR V2.8 REGRESSION FAILED' }
    & $Python -B -m unittest discover -s tests -p 'test_muse_inline_post.py' -v
    if ($LASTEXITCODE -ne 0) { throw 'INLINE POST TEST FAILED' }
    & $Python -B -m unittest discover -s tests -p 'test_muse_master_live.py' -v
    if ($LASTEXITCODE -ne 0) { throw 'MASTER LIFECYCLE TEST FAILED' }
    & $Python -B -m unittest discover -s tests -p 'test_muse_master_queue.py' -v
    if ($LASTEXITCODE -ne 0) { throw 'MASTER DIAGNOSTICS AND QUEUE TEST FAILED' }
    & $Python -B -m unittest discover -s tests -p 'test_muse_pool_diagnostics.py' -v
    if ($LASTEXITCODE -ne 0) { throw 'MUSE POOL DIAGNOSTICS TEST FAILED' }
    & $Python -B -m unittest discover -s tests -p 'test_muse_parallel_submit.py' -v
    if ($LASTEXITCODE -ne 0) { throw 'PARALLEL MUSE AND AUTO RETRY TEST FAILED' }
    & $Python -B -m unittest discover -s tests -p 'test_muse_episode_planner.py' -v
    if ($LASTEXITCODE -ne 0) { throw 'FULL EPISODE PLANNER TEST FAILED' }
    & $Python -B -m unittest discover -s tests -p 'test_muse_project_lifecycle.py' -v
    if ($LASTEXITCODE -ne 0) { throw 'PROJECT LIFECYCLE REGRESSION FAILED' }
    & $Python -B -m unittest discover -s tests -p 'test_muse_only_workflow.py' -v
    if ($LASTEXITCODE -ne 0) { throw 'MUSE WORKFLOW TEST FAILED' }
}
finally { Pop-Location }

Write-Host '=== CLOSE PREVIOUS STUDIO SAFELY ===' -ForegroundColor Cyan
$Listener = Get-NetTCPConnection -LocalPort 19731 -State Listen -ErrorAction SilentlyContinue
if ($Listener) {
    $Listener | Select-Object LocalAddress,LocalPort,OwningProcess | Format-Table
    Push-Location $Release
    try {
        & $Python -B -m app.muse_desktop_upgrade $Data
        if ($LASTEXITCODE -ne 0) { throw 'STUDIO BUSY OR WRONG WORKSPACE - NO PROCESS STOPPED' }
    } finally { Pop-Location }
    for ($i = 0; $i -lt 40; $i++) {
        if (!(Get-NetTCPConnection -LocalPort 19731 -State Listen -ErrorAction SilentlyContinue)) { break }
        Start-Sleep -Milliseconds 250
    }
    if (Get-NetTCPConnection -LocalPort 19731 -State Listen -ErrorAction SilentlyContinue) {
        throw 'STUDIO PORT STILL IN USE - NO PROCESS KILLED'
    }
    Write-Host 'OLD STUDIO CLOSED - UPDATE CONTINUES' -ForegroundColor Green
}

Write-Host '=== VM DIRECT LAN / READ ONLY ===' -ForegroundColor Cyan
try {
    Get-VM -Name 'HUNGPV-MUSE2API-LINUX' | Select-Object Name,State | Format-Table
    $Key = 'D:\HUNGPV_VM\MUSE2API\SSH\muse2api_ed25519'
    if ((Test-Path -LiteralPath $Key) -and (Get-Command ssh.exe -ErrorAction SilentlyContinue)) {
        & ssh.exe -i $Key -o BatchMode=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o HostKeyAlias=172.20.88.5 -o ConnectTimeout=6 hungpv@192.168.231.2 'test "$(hostname)" = hungpv-muse2api || exit 9; echo MUSE_SERVICE_ACTIVE; systemctl --user is-active muse2api-pro.service; echo MUSE_SERVICE_ENABLED; systemctl --user is-enabled muse2api-pro.service; echo LAN_SOCKET; systemctl is-active hungpv-muse-lan.socket'
        if ($LASTEXITCODE -ne 0) { Write-Warning 'VM SERVICE CHECK INCOMPLETE - NO VM CHANGE' }
    }
} catch { Write-Warning 'VM CHECK UNAVAILABLE - NO VM CHANGE' }
try {
    $Health = Invoke-WebRequest -UseBasicParsing -Uri 'http://192.168.231.2:19610/healthz' -TimeoutSec 8
    Write-Host "VM HEALTH HTTP $($Health.StatusCode) - AUTH NOT TESTED"
} catch {
    if ($_.Exception.Response) {
        Write-Host "VM HTTP $([int]$_.Exception.Response.StatusCode) - AUTH NOT TESTED"
    } else { Write-Warning 'MUSE VM LAN NOT REACHABLE - CHECK SERVICE IN VM' }
}

Write-Host '=== BUILD WINDOWS LAUNCHER ===' -ForegroundColor Cyan
$Csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (!(Test-Path -LiteralPath $Csc)) {
    $Csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework\v4.0.30319\csc.exe'
}
if (!(Test-Path -LiteralPath $Csc)) { throw 'WINDOWS .NET COMPILER NOT FOUND' }

$Exe = Join-Path $InstallRoot 'HUNGPV_MUSE_MOVIE_FACTORY_PRO.exe'
$Id = [Guid]::NewGuid().ToString('N')
$Cs = Join-Path $InstallRoot ("launcher-" + $Id + ".cs")
$Stage = Join-Path $InstallRoot ("launcher-" + $Id + ".exe")
$Launch = Join-Path $InstallRoot 'launch.txt'
$LaunchStage = Join-Path $InstallRoot ("launch-" + $Id + ".tmp")
$Utf8 = New-Object System.Text.UTF8Encoding($false)
$Source = @'
using System;
using System.IO;
using System.Diagnostics;
using System.Windows.Forms;

internal static class Launch {
    [STAThread]
    private static void Main() {
        try {
            string home = AppDomain.CurrentDomain.BaseDirectory;
            string[] v = File.ReadAllLines(Path.Combine(home,"launch.txt"));
            if(v.Length != 3 || !File.Exists(v[0]) || !Directory.Exists(v[1]) || !Directory.Exists(v[2]))
                throw new InvalidOperationException("Installation configuration is incomplete.");
            if(v[2].Contains("\"")) throw new InvalidOperationException("Invalid project path.");
            var p = new ProcessStartInfo();
            p.FileName = v[0];
            p.Arguments = "-B -m app.muse_movie_pilot --desktop --root \"" + v[2] + "\"";
            p.WorkingDirectory = v[1];
            p.UseShellExecute = false;
            p.CreateNoWindow = true;
            Process.Start(p);
        } catch(Exception ex) {
            MessageBox.Show(ex.Message, "HUNGPV MUSE MOVIE FACTORY PRO", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}
'@
try {
    [IO.File]::WriteAllText($Cs,$Source,$Utf8)
    & $Csc /nologo /target:winexe /reference:System.Windows.Forms.dll "/out:$Stage" $Cs
    if ($LASTEXITCODE -ne 0 -or !(Test-Path -LiteralPath $Stage)) { throw 'LAUNCHER BUILD FAILED' }
    [IO.File]::WriteAllLines($LaunchStage,[string[]]@($PythonW,$Release,$Data),$Utf8)
    if (Test-Path -LiteralPath $Exe) {
        [IO.File]::Replace($Stage,$Exe,(Join-Path $InstallRoot ("launcher-backup-"+$Id+".exe")))
    } else { [IO.File]::Move($Stage,$Exe) }
    if (Test-Path -LiteralPath $Launch) {
        [IO.File]::Replace($LaunchStage,$Launch,(Join-Path $InstallRoot ("launch-backup-"+$Id+".txt")))
    } else { [IO.File]::Move($LaunchStage,$Launch) }
} finally {
    Remove-Item -LiteralPath $Cs,$Stage,$LaunchStage -Force -ErrorAction SilentlyContinue
}
$Desktop = [Environment]::GetFolderPath('DesktopDirectory')
$Shell = New-Object -ComObject WScript.Shell
$Link = $Shell.CreateShortcut((Join-Path $Desktop 'HUNGPV MUSE MOVIE FACTORY PRO.lnk'))
$Link.TargetPath = $Exe
$Link.WorkingDirectory = $InstallRoot
$Link.IconLocation = "$Exe,0"
$Link.Description = 'Muse Movie Factory - Desktop Studio'
$Link.Save()
Get-FileHash -LiteralPath $Exe -Algorithm SHA256 | Format-List
Write-Host 'DESKTOP INSTALL COMPLETE - NO GENERATION' -ForegroundColor Green
Write-Host "EXE: $Exe"
Write-Host "PROJECTS: $Data"
Start-Process -FilePath $Exe

$Live = $false
for ($i = 0; $i -lt 35; $i++) {
    try {
        $Page = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:19731/' -TimeoutSec 2
        if ($Page.Content.Contains('DESKTOP V2.9.9') -and $Page.Content.Contains('data-scene-recover') -and $Page.Content.Contains('postReadyRender') -and $Page.Content.Contains('postBuildOriginal') -and $Page.Content.Contains('renderLocalPost') -and $Page.Content.Contains('postReadWithRetry') -and $Page.Content.Contains('post-progress/') -and $Page.Content.Contains('importLocalVideo') -and $Page.Content.Contains('MULTI_VIDEO_ORDER_UNVERIFIED') -and $Page.Content.Contains('data-scene-retry') -and $Page.Content.Contains('episodeAdopt') -and $Page.Content.Contains('master-card-grid') -and $Page.Content.Contains('musePoolStrip') -and $Page.Content.Contains('shot-card-grid') -and $Page.Content.Contains('masterBatchBar') -and $Page.Content.Contains('qc-layout') -and $Page.Content.Contains('sceneCreateAll') -and $Page.Content.Contains('sceneRetryFailed') -and $Page.Content.Contains('episodePromptPanel') -and $Page.Content.Contains('fullEpisodePromptPanel') -and $Page.Content.Contains('episodeQueueAll') -and $Page.Content.Contains('LONG VIDEO PRO') -and $Page.Content.Contains('episode_prompt_plan') -and $Page.Content.Contains('shot_prompt') -and $Page.Content.Contains('retry_count') -and $Page.Content.Contains('NO_ELIGIBLE_IDLE_ACCOUNT') -and $Page.Content.Contains('post_smart_proxy') -and $Page.Content.Contains('gemValidate') -and $Page.Content.Contains('global_v3') -and $Page.Content.Contains('post_frame_preview') -and $Page.Content.Contains('frameWorkspace') -and $Page.Content.Contains('GLOBAL FRAME EDITOR') -and $Page.Content.Contains('masterDiagnostic') -and $Page.Content.Contains('master_queue_pause') -and $Page.Content.Contains('masterQueueStatus') -and $Page.Content.Contains('projectAdminBody') -and $Page.Content.Contains('project_reset') -and $Page.Content.Contains('poolDiagnosticReason') -and $Page.Content.Contains('master_queue_cancel_waiting') -and $Page.Content.Contains('project_restore')) {
            $Live = $true
            break
        }
    } catch {}
    Start-Sleep -Milliseconds 800
}
if (!$Live) { throw 'NEW STUDIO UI NOT VERIFIED - RELEASE INSTALLED BUT STARTUP CHECK FAILED' }
Write-Host 'DESKTOP V2.9.9 LONG VIDEO PRO UI LIVE PASS (LOCAL PAGE ONLY)' -ForegroundColor Green
Write-Host "ACTIVE RELEASE: $Release"
