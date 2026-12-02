# Main workspace launcher. No provider requests or credential printing.
[CmdletBinding()]
param(
    [switch]$LiveFilm,
    [switch]$CheckOnly,
    [string]$DataHome,
    [string]$MuseHome,
    [string]$GptRoot
)
$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$Py = Join-Path $Root '.venv\Scripts\python.exe'
if (!$MuseHome) { $MuseHome = Join-Path $env:USERPROFILE 'Documents\HungPV_AI_Movie_Studio_R1' }
if (!$GptRoot) { $GptRoot = Join-Path $Root 'gateway_gpt2api' }
if ($LiveFilm -and $DataHome) { throw 'Choose LiveFilm or DataHome, not both.' }
$PolicyFile = Join-Path (Split-Path $Root -Parent) '02. DATA\d_drive_policy.json'
if (Test-Path -LiteralPath $PolicyFile -PathType Leaf) {
    $Policy = Get-Content -LiteralPath $PolicyFile -Raw | ConvertFrom-Json
    if ($Policy.state -ne 'READY') { throw 'D STORAGE POLICY NOT READY' }
    if (!$DataHome) { $DataHome = $Policy.active_home }
}
if (!$DataHome) {
    if ($LiveFilm) { $DataHome = Join-Path (Split-Path $Root -Parent) 'CP07_LIVE_FILM_01_DATA' }
    else { $DataHome = $MuseHome }
}
foreach ($p in @($DataHome,$MuseHome,$GptRoot)) {
    if (![IO.Path]::IsPathRooted($p)) { throw 'Absolute workspace paths required.' }
}
if (!(Test-Path -LiteralPath $Py -PathType Leaf)) { throw 'Existing Python venv not found.' }
if (!(Test-Path -LiteralPath (Join-Path $DataHome 'studio.db') -PathType Leaf)) { throw 'Existing project database not found; refusing to create an empty workspace.' }
if (!(Test-Path -LiteralPath (Join-Path $MuseHome 'gateway\muse2api\.env') -PathType Leaf)) { throw 'Existing Muse configuration not found.' }
if (!(Test-Path -LiteralPath (Join-Path $MuseHome 'gateway\muse2api\app.py') -PathType Leaf)) { throw 'Existing Muse installation not found.' }
if (!(Test-Path -LiteralPath (Join-Path $GptRoot 'service.py') -PathType Leaf)) { throw 'Existing GPT installation not found.' }
$vars = @{
    HUNGPV_MOVIE_HOME = $DataHome
    HUNGPV_MUSE_GATEWAY_HOME = $MuseHome
    HUNGPV_MUSE_KEY_SOURCE_HOME = $MuseHome
    HUNGPV_GPT_GATEWAY_ROOT = $GptRoot
    HUNGPV_DISABLE_AUTO_GATEWAYS = $(if ($CheckOnly) {'1'} else {$env:HUNGPV_DISABLE_AUTO_GATEWAYS})
    PYTHONDONTWRITEBYTECODE = '1'
    QT_QPA_PLATFORM = $null
}
$old = @{}
Push-Location $Root
try {
    foreach ($k in $vars.Keys) {
        $old[$k] = [Environment]::GetEnvironmentVariable($k,'Process')
        [Environment]::SetEnvironmentVariable($k,$vars[$k],'Process')
    }
    & $Py -c "import sys,struct,os; from pathlib import Path; from app.workspace_paths import configure_launch; configure_launch(Path.cwd()); from app.local_gateway import studio_muse_keys; assert sys.version_info[:2]==(3,12) and struct.calcsize('P')==8; keys=studio_muse_keys(Path(os.environ['HUNGPV_MUSE_GATEWAY_HOME'])/'gateway'/'muse2api'); assert keys.get('client') and keys.get('admin'); print('PYTHON / EXISTING MUSE KEY SOURCE PASS (no key printed)')"
    if ($LASTEXITCODE -ne 0) { throw 'Workspace preflight failed.' }
    Write-Host "SOURCE: $Root"
    Write-Host "PROJECT DATA: $DataHome"
    if (Test-Path -LiteralPath $PolicyFile -PathType Leaf) { Write-Host 'D STORAGE POLICY: ENABLED; legacy ORIGINAL archive only.' }
    Write-Host 'Existing gateways retained; normal Studio launch uses saved automatic gateway flags.'
    if (!$CheckOnly) {
        & $Py launch.py
        if ($LASTEXITCODE -ne 0) { throw 'Studio launch failed.' }
    }
} finally {
    foreach ($k in $old.Keys) { [Environment]::SetEnvironmentVariable($k,$old[$k],'Process') }
    Pop-Location
}
