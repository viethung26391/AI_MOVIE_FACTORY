"""MEGA09: local film admission; no provider send, download or artistic QC.
Only an explicitly authorized CP07 film run may enable its required QC policy.
Preserve all unrelated settings and the lower engine's strict admission gate.
"""
from pathlib import Path
import shutil
import subprocess

REQUIRED_QC=('enabled','auto_muse_qc','unattended')
from .workspace_paths import DEFAULT_ASR_MODEL as DEFAULT_MODEL, MODEL_FILES, asr_model_candidates

def studio_model_source(source_root,home):
    """Reuse only the validated official source for an explicitly scoped LIVE candidate."""
    from .cp07_live_profile_bridge import source
    original=source(home)
    return Path(source_root).resolve() if original is None else original[0]


def default_model(source_root):
    candidates=asr_model_candidates(source_root)
    # A completed managed install must not be hidden by a partial old model.
    for p in candidates:
        if all((p/f).is_file() for f in MODEL_FILES):return str(p.resolve())
    # Preserve legacy path-only preflight semantics; actual decode is separate.
    for p in candidates:
        if (p/'model.bin').is_file():return str(p.resolve())
    return str(candidates[0])

def resolve_model(source_root,selected):
    source=Path(source_root).resolve()
    selected=str(selected or '').strip()
    if selected:
        p=Path(selected)
        if p.is_absolute() and (p/'model.bin').is_file():
            known=asr_model_candidates(source)
            if p.resolve() in {x.resolve() for x in known} and not all((p/f).is_file() for f in MODEL_FILES):
                for candidate in known:
                    if all((candidate/f).is_file() for f in MODEL_FILES):return str(candidate.resolve())
            return str(p.resolve())
        # Only recover the same known default name. A custom missing
        # model must not silently switch to another model.
        if p.name!=DEFAULT_MODEL or not p.is_absolute():raise ValueError('ASR_CONFIGURED_MODEL_MISSING')
    p=Path(default_model(source))
    if not (p/'model.bin').is_file():raise ValueError('ASR_LOCAL_MODEL_MISSING · Cần model faster-whisper-small đã cài')
    return str(p.resolve())

def inspect_local(source_root,selected,config,*,which=shutil.which):
    model=resolve_model(source_root,selected)
    for k in ('vi_model','en_model','cross_model'):
        p=config.get(k)
        if p and (not Path(p).is_absolute() or not (Path(p)/'model.bin').is_file()):
            raise ValueError('ASR_CONFIGURED_MODEL_MISSING · '+k)
    tools={}
    for name in ('ffmpeg','ffprobe'):
        path=which(name)
        if not path:raise ValueError('LOCAL_TOOL_MISSING · '+name)
        tools[name]=str(Path(path).resolve())
    return {'model':model,'tools':tools,'state':'PATHS_PRESENT_NOT_QC'}

def verify_local(report,*,run=subprocess.run):
    if not (Path(report['model'])/'model.bin').is_file():raise ValueError('ASR_LOCAL_MODEL_MISSING')
    versions={}
    for name,path in report['tools'].items():
        p=run([path,'-version'],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=15,check=False)
        lines=p.stdout.splitlines()
        if p.returncode or not lines or not lines[0].casefold().startswith(name+' version '):
            raise ValueError('LOCAL_TOOL_VERSION_FAILED · '+name)
        versions[name]=lines[0][:160]
    return {'state':'LOCAL_PREFLIGHT_PASS','model_name':Path(report['model']).name,
            'versions':versions,'asr_model_inference_verified':False}

def qc_patch(config):
    if any(type(config.get(k)) is not bool for k in REQUIRED_QC):raise ValueError('QC_SETTINGS_INVALID')
    return {k:True for k in REQUIRED_QC if not config[k]}

def enable_authorized_qc(home,pid,expected):
    """Call only inside the existing production lock after authorization.
    Check no concurrent setting change. Never modify unrelated options.
    """
    from .hf16_fix01j import settings,configure
    current=settings(home,pid)
    if current!=expected:raise ValueError('QC_SETTINGS_CHANGED · kiểm tra lại trước khi sản xuất')
    patch=qc_patch(current)
    if patch:configure(home,pid,patch)
    return sorted(patch)
