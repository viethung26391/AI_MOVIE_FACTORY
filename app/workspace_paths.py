"""Official workspace paths. Explicit test/alternate homes remain isolated.
Legacy logical paths stay valid; no signed receipt or DB path is rewritten.
"""
import json, os
from pathlib import Path

SOURCE=Path(__file__).resolve().parents[1]

def same_existing_file(a,b):
    try:
        a,b=Path(a),Path(b)
        return a.is_absolute() and b.is_absolute() and a.is_file() and b.is_file() and a.samefile(b)
    except (TypeError,ValueError,OSError):
        return False

def load_layout(source=SOURCE):
    source=Path(source).resolve()
    path=source.parent/'02. DATA'/'workspace_paths.json'
    if not path.exists():return None
    data=json.loads(path.read_text(encoding='utf-8'))
    if data.get('schema')!=1 or data.get('state')!='VERIFIED' or Path(data['source']).resolve()!=source:
        raise ValueError('WORKSPACE_LAYOUT_INVALID')
    for key,entry in data['workspaces'].items():
        logical,physical,outputs=(Path(entry[k]) for k in ('logical','physical','outputs'))
        if not all(p.is_absolute() for p in (logical,physical,outputs)):
            raise ValueError('WORKSPACE_ABSOLUTE_PATH_REQUIRED')
        if not (logical/'studio.db').is_file() or not logical.samefile(physical):
            raise ValueError('WORKSPACE_ALIAS_INVALID')
        if outputs.resolve()!= (source.parent/'04. OUTPUTS'/key).resolve():
            raise ValueError('WORKSPACE_OUTPUT_ROOT_INVALID')
    return data

def configure_launch():
    # Tests and explicit alternate data roots must never silently use production.
    if os.name!='nt' or os.environ.get('QT_QPA_PLATFORM')=='offscreen' or os.environ.get('HUNGPV_MOVIE_HOME'):
        return
    layout=load_layout()
    if not layout:return
    entry=layout['workspaces']['ORIGINAL']
    original=Path(entry['logical'])
    os.environ.setdefault('HUNGPV_MOVIE_HOME',str(original))
    os.environ.setdefault('HUNGPV_MUSE_GATEWAY_HOME',str(original))
    os.environ.setdefault('HUNGPV_MUSE_KEY_SOURCE_HOME',str(original))
    os.environ.setdefault('HUNGPV_GPT_GATEWAY_ROOT',str(SOURCE/'gateway_gpt2api'))

def film_outputs(home,pid,source=SOURCE):
    legacy=Path(home)/'r8'/pid/'films'
    # Preserve original path and old exact receipt bindings when already linked.
    if legacy.exists():return legacy
    if not pid or Path(pid).name!=pid or pid in ('.','..'):
        raise ValueError('INVALID_PROJECT_ID')
    layout=load_layout(source)
    if not layout:return legacy
    for entry in layout['workspaces'].values():
        try:match=Path(home).samefile(entry['logical'])
        except OSError:match=False
        if match:return Path(entry['outputs'])/'films'/pid
    return legacy
