"""Bounded reconnect of an already-authorized UFS authoring checkpoint.
No new request, no owner mutation, no provider substitution, no restart of
listening gateways. Explicit user hold and non-network failures stop recovery.
"""
import os

MAX_ATTEMPTS=3
def allowed_environment():
    return os.name=='nt' and not os.environ.get('HUNGPV_DISABLE_AUTO_GATEWAYS') and os.environ.get('QT_QPA_PLATFORM')!='offscreen'

def transient(detail):
    # Worker emits a string. Only exact local connectivity/pre-send signals.
    value=str(detail)
    if value in ('NO_READY_PROVIDER_PRE_SEND','MUSE_RECOVERY_PENDING_OR_UNVERIFIED_NO_RESEND'):
        return True
    return ('Không kết nối được Muse2API cục bộ' in value and
            ('127.0.0.1' in value or 'localhost' in value) and
            ('10061' in value or 'Connection refused' in value or 'Read timed out' in value))

def pending_auto(home,pid):
    from .cp07_studio_candidate import verified_checkpoint
    from .cp07_ufs_auto import enabled
    owner,rec=verified_checkpoint(home,pid)
    return enabled(owner) and rec.get('state')=='CP07_PENDING' and not rec.get('terminal_refusal') and not rec.get('result_path')
