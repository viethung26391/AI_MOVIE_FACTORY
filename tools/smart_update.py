"""SMART AUTO UPDATE: isolated release staging; no writes to running source/data."""
from __future__ import annotations
import hashlib, json, os, re, shutil, stat, subprocess, sys, tempfile, zipfile
from pathlib import Path, PurePosixPath

REMOTE = 'https://github.com/viethung26391/AI_MOVIE_FACTORY.git'
REF = 'refs/heads/release/windows-stable'
MANIFEST = 'SMART_RELEASE.json'
MAX_BYTES = 1024 ** 3
MAX_FILES = 12000
HEX = re.compile(r'[0-9a-f]{64}')
COMMIT = re.compile(r'[0-9a-f]{40}')

class UpdateError(Exception):
    pass

def require(ok, code):
    if not ok:
        raise UpdateError(code)

def safe_name(name):
    p = PurePosixPath(name)
    require(bool(name) and not p.is_absolute() and p.as_posix() == name, 'BAD_PATH')
    for part in p.parts:
        require(part not in ('.', '..') and not part.endswith(('.', ' '))
                and not re.search(r'[\\:<>"|?*\x00-\x1f]', part), 'BAD_PATH')
        require(part.split('.')[0].upper() not in {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}, 'BAD_PATH')
        require(part.lower() not in {'.git','.venv','.env','__pycache__','local_backups'}, 'PRIVATE_PATH')
    require(p.suffix.lower() not in {'.db','.sqlite','.sqlite3','.log'}, 'PRIVATE_PATH')
    return p

def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def unpack_verified(archive, destination):
    """Fresh directory only; failure leaves no partially verified release."""
    destination = Path(destination)
    destination.mkdir(parents=False, exist_ok=False)
    try:
        with zipfile.ZipFile(archive) as z:
            members = {}; names = set(); total = 0
            for info in z.infolist():
                name = info.filename.rstrip('/') if info.is_dir() else info.filename
                safe_name(name)
                folded = name.casefold()
                require(folded not in names, 'DUPLICATE_PATH'); names.add(folded)
                mode = stat.S_IFMT(info.external_attr >> 16)
                require(mode in (0, stat.S_IFDIR if info.is_dir() else stat.S_IFREG), 'SPECIAL_FILE')
                if not info.is_dir():
                    members[name] = info; total += info.file_size
                require(len(names) <= MAX_FILES and total <= MAX_BYTES, 'ARCHIVE_LIMIT')
            require(MANIFEST in members and members[MANIFEST].file_size <= 4*1024**2, 'MANIFEST_MISSING')
            manifest = json.loads(z.read(MANIFEST))
            require(isinstance(manifest, dict) and manifest.get('schema') == 1, 'MANIFEST_SCHEMA')
            files = manifest.get('files')
            require(isinstance(files, dict) and set(files) == set(members) - {MANIFEST}, 'MANIFEST_COVERAGE')
            require({'app/main.py','requirements.txt','tests/test_smart_update.py'} <= set(files), 'RELEASE_INCOMPLETE')
            for name, sha in files.items():
                require(isinstance(sha, str) and HEX.fullmatch(sha), 'BAD_HASH')
                target = destination.joinpath(*safe_name(name).parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                with z.open(members[name]) as src, target.open('xb') as dst:
                    shutil.copyfileobj(src, dst)
                require(digest(target) == sha, 'HASH_MISMATCH')
            (destination / MANIFEST).write_bytes(z.read(MANIFEST))
    except BaseException:
        shutil.rmtree(destination)
        raise

def git(args, cwd):
    env = dict(os.environ, GIT_TERMINAL_PROMPT='0', GCM_INTERACTIVE='Never')
    result = subprocess.run(['git', *args], cwd=cwd, env=env, capture_output=True, timeout=180, shell=False)
    require(result.returncode == 0, 'GIT_FAILED')
    return result.stdout.decode('ascii', errors='replace').strip()

def state_dir(root):
    base = Path(os.environ.get('LOCALAPPDATA') or Path.home() / '.local' / 'share')
    key = hashlib.sha256(str(Path(root).resolve()).casefold().encode()).hexdigest()[:16]
    return base / 'HungPV' / 'AI_MOVIE_FACTORY_UPDATER' / key

def stage(root, state):
    """Fetch only the approved ref, verify SHA-256, test in an isolated home."""
    root, state = Path(root).resolve(), Path(state).resolve()
    state.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='stage-', dir=state) as tmp:
        tmp = Path(tmp); cache = tmp / 'repo'; cache.mkdir()
        git(['init','--bare'], cache)
        git(['fetch','--no-tags','--no-recurse-submodules',REMOTE,REF+':refs/heads/candidate'], cache)
        commit = git(['rev-parse','refs/heads/candidate^{commit}'], cache)
        require(COMMIT.fullmatch(commit), 'BAD_COMMIT')
        archive = tmp / 'release.zip'
        git(['archive','--format=zip','--output='+str(archive),commit], cache)
        candidate = tmp / 'candidate'
        unpack_verified(archive, candidate)
        require(digest(root/'requirements.txt') == digest(candidate/'requirements.txt'), 'DEPENDENCY_CHANGE_REQUIRES_REVIEW')
        home = tmp / 'test-home'; home.mkdir()
        env = {k:v for k,v in os.environ.items() if k.upper() in {'PATH','SYSTEMROOT','WINDIR','TEMP','TMP','USERPROFILE','HOME','LOCALAPPDATA','APPDATA','SYSTEMDRIVE','COMSPEC','PATHEXT'}}
        env.update(HUNGPV_MOVIE_HOME=str(home), HUNGPV_DISABLE_AUTO_GATEWAYS='1', QT_QPA_PLATFORM='offscreen', PYTHONNOUSERSITE='1')
        for args in (['-m','compileall','-q','app'], ['-m','unittest','discover','-s','tests','-p','test_smart_update.py']):
            result = subprocess.run([sys.executable,*args], cwd=candidate, env=env, capture_output=True, timeout=180, shell=False)
            require(result.returncode == 0, 'STAGED_TEST_FAILED')
        releases = state / 'staged'; releases.mkdir(exist_ok=True)
        target = releases / (commit+'-'+tmp.name)
        os.replace(candidate, target)
        return commit, target

def main():
    if os.name == 'nt':
        import struct
        require(sys.version_info[:2] == (3,12) and struct.calcsize('P') == 8, 'PYTHON_312_X64_REQUIRED')
    root = Path(__file__).resolve().parents[1]
    try:
        commit, target = stage(root, state_dir(root))
        print('STAGED_NOT_ACTIVATED', commit, target)
        return 0
    except (UpdateError, OSError, ValueError, subprocess.SubprocessError, zipfile.BadZipFile) as exc:
        print('UPDATE_BLOCKED', str(exc) if isinstance(exc, UpdateError) else type(exc).__name__)
        return 1

if __name__ == '__main__':
    raise SystemExit(main())
