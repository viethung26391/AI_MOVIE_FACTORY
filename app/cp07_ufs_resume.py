"""Recover a pre-owner UFS selection without changing its original request."""
from pathlib import Path
from .cp07_unified_router import RouteError


def recovery_options(store,pid):
    from .cp07_studio_candidate import owner_path
    from .cp07_ufs_choice import read_intent,request_context,verify_pending_history
    from .cp07_ufs_setup import load_selection
    from .cp07_production_policy import normalize,legacy_snapshot
    from .film_skill_recipe import compile_research_recipe,author_input_snapshot
    from .cp07_ufs_auto import VERSION as AUTO_VERSION,requested
    home=Path(store.path.parent).resolve()
    if owner_path(home,pid).exists():raise RouteError('UFS_RECOVERY_OWNER_ALREADY_EXISTS')
    intent=read_intent(home,pid);config=intent['config'];context=intent['context']
    setup=load_selection(home,pid)
    if setup is None:raise RouteError('UFS_RECOVERY_ORIGINAL_SETUP_REQUIRED_NO_RESEND')
    policy=config['policy'];flags=config['runtime_flags']
    if (normalize(**policy)!=policy or config['legacy']!=legacy_snapshot(home,pid)
        or set(flags)!={'studio_intelligence','native_screenplay','creative_markdown'}
        or any(type(v) is not bool for v in flags.values()) or not flags['studio_intelligence']
        or type(config['auto_fact_repair']) is not bool
        or set(config['connections'])!=set(policy['enabled_providers'])):
        raise RouteError('UFS_RECOVERY_CONFIG_CHANGED_NO_RESEND')
    auto=config.get('ufs_auto_version')
    if auto not in (None,AUTO_VERSION) or (auto==AUTO_VERSION and not requested(setup['recipe_inputs'])):
        raise RouteError('UFS_RECOVERY_AUTO_CONSENT_CHANGED')
    note=context['user_note']
    plan=compile_research_recipe(setup['recipe_bundle'],setup['recipe_id'],
        author_input_snapshot(store.project(pid),note,policy),setup['recipe_inputs'])
    if request_context(plan)!=context:raise RouteError('UFS_RECOVERY_INPUT_CHANGED_NO_RESEND')
    verify_pending_history(home,pid,intent)
    return dict(setup,note=note,auto_fact_repair=config['auto_fact_repair'],auto_az=auto==AUTO_VERSION),config


def runtime_binding(config):
    from .cp07_native_output import VERSION as NATIVE_VERSION
    from .cp07_creative_workflow import VERSION as CREATIVE_VERSION
    flags=config['runtime_flags']
    return {'policy':config['policy'],'connections':config['connections'],
            'studio_intelligence':flags['studio_intelligence'],
            'native_output_version':NATIVE_VERSION if flags['native_screenplay'] else None,
            'creative_output_version':CREATIVE_VERSION if flags['creative_markdown'] else None}


def verify_runtime(config,runtime):
    from .cp07_studio_candidate import connection_snapshot
    flags=config['runtime_flags']
    if (runtime.policy!=config['policy'] or connection_snapshot(runtime)!=config['connections']
        or any(getattr(runtime,k,None)!=v for k,v in flags.items())):
        raise RouteError('UFS_RECOVERY_CONNECTION_CHANGED_NO_RESEND')
