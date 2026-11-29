"""FIX02 P3: project-scoped staged policy, not runtime activation.

The legacy ai_policy.json is read-only here. Staging is deliberately separate
from activation: no caller may infer production readiness from a saved draft.
"""
from pathlib import Path
from filelock import FileLock
from . import gpt_gateway_link as link
from .cp07_unified_router import RouteError, digest, require_id, plan_route

SCHEMA = 'CP07_STAGED_POLICY_V1'
STRATEGIES = ('FAST', 'PRO', 'CINEMA MAX')
PROVIDERS = ('GPT', 'CLAUDE', 'GEMINI', 'MUSE')


def normalize(mode, *, enabled_providers=None, priority=None, creativity='PRO'):
    if creativity not in STRATEGIES:
        raise RouteError('INVALID_CREATIVE_LEVEL')
    plan = plan_route(mode, 'SCREENPLAY', enabled_providers=enabled_providers, priority=priority)
    if enabled_providers is not None and (isinstance(enabled_providers,(str,bytes)) or set(enabled_providers) != set(plan['selected'])):
        raise RouteError('PROVIDER_SELECTION_MISMATCH')
    return {'mode': mode, 'enabled_providers': plan['selected'],
            'priority': plan['order'], 'creativity': creativity}


def legacy_snapshot(home, project_id):
    p = Path(home) / 'hf16' / require_id(project_id) / 'ai_policy.json'
    if not p.exists():
        return {'engine': 'GPT + MUSE', 'sha256': None}
    raw = p.read_bytes()
    import json
    data = json.loads(raw.decode('utf-8'))
    if not isinstance(data, dict) or data.get('engine') not in ('GPT + MUSE', 'MUSE ONLY'):
        raise RouteError('INVALID_LEGACY_POLICY')
    return {'engine': data['engine'], 'sha256': link.sha(raw)}


class StagedPolicyStore:
    def __init__(self, home, project_id):
        self.home = Path(home)
        self.pid = require_id(project_id)
        self.root = self.home / 'hf16' / self.pid
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / 'cp07_staged_policy.json'

    def _load(self):
        if not self.path.exists():
            return None
        record = link.load(self.path)
        if not isinstance(record, dict) or set(record) != {
            'schema','project_id','revision','status','legacy','policy','sha256'
        }:
            raise RouteError('STAGED_POLICY_SCHEMA')
        body = {k:v for k,v in record.items() if k != 'sha256'}
        if record['schema'] != SCHEMA or record['project_id'] != self.pid or record['status'] != 'STAGED_NOT_ACTIVE':
            raise RouteError('STAGED_POLICY_IDENTITY')
        if type(record['revision']) is not int or record['revision'] < 1 or digest(body) != record['sha256']:
            raise RouteError('STAGED_POLICY_INTEGRITY')
        if normalize(**record['policy']) != record['policy']:
            raise RouteError('STAGED_POLICY_INVALID')
        return record

    def load(self):
        with FileLock(str(self.path)+'.lock', timeout=3):
            return self._load()

    def stage(self, mode, *, expected_revision, enabled_providers=None, priority=None, creativity='PRO'):
        """Optimistic revision check; never modifies legacy policy or starts AI."""
        policy = normalize(mode, enabled_providers=enabled_providers, priority=priority, creativity=creativity)
        if type(expected_revision) is not int or expected_revision < 0:
            raise RouteError('INVALID_EXPECTED_REVISION')
        with FileLock(str(self.path)+'.lock', timeout=3):
            old = self._load()
            current = old['revision'] if old else 0
            if current != expected_revision:
                raise RouteError('STAGED_POLICY_REVISION_CONFLICT')
            legacy = legacy_snapshot(self.home, self.pid)
            if old and old['legacy'] != legacy:
                raise RouteError('LEGACY_POLICY_CHANGED_REVIEW_REQUIRED')
            body = {'schema': SCHEMA, 'project_id': self.pid, 'revision': current+1,
                    'status': 'STAGED_NOT_ACTIVE', 'legacy': legacy, 'policy': policy}
            record = dict(body, sha256=digest(body))
            link.save(self.path, record)
            return record

    def route_preview(self, task):
        """Read-only preview; explicitly not authority for a paid request."""
        record = self.load()
        if record is None:
            raise RouteError('NO_STAGED_POLICY')
        if record['legacy'] != legacy_snapshot(self.home, self.pid):
            raise RouteError('LEGACY_POLICY_CHANGED_REVIEW_REQUIRED')
        policy = record['policy']
        plan = plan_route(policy['mode'], task, enabled_providers=policy['enabled_providers'],
                          priority=policy['priority'])
        return {'status': 'PREVIEW_ONLY', 'revision': record['revision'], 'plan': plan,
                'creativity': policy['creativity']}

    def activation_status(self):
        """Report known blockers. Never activates a policy in this checkpoint.

        These are only known unified-router receipts. Legacy jobs, gateway
        receipts, media queues and cross-process cutover need later integration.
        """
        record = self.load()
        if record is None:
            return {'status': 'BLOCKED', 'blockers': ['NO_STAGED_POLICY'], 'unresolved_count': 0}
        blockers = ['RUNTIME_CUTOVER_NOT_IMPLEMENTED', 'LEGACY_RECONCILIATION_NOT_IMPLEMENTED']
        if record['legacy'] != legacy_snapshot(self.home, self.pid):
            blockers.append('LEGACY_POLICY_CHANGED')
        unresolved = 0
        root = self.root / 'unified_text_v1'
        for p in root.glob('*.json'):
            if p.name.endswith('.result.json'):
                if not p.with_name(p.name[:-12]+'.json').is_file():
                    unresolved += 1
                continue
            try:
                rec = link.load(p)
                if not isinstance(rec, dict) or rec.get('schema') != 'CP07_UNIFIED_TEXT_V1' or rec.get('task_id') != p.stem:
                    unresolved += 1
                elif rec.get('state') == 'COMPLETED':
                    value = link.load(p.with_name(p.stem+'.result.json'))
                    if not isinstance(value, dict) or digest(value) != rec.get('result_sha256'):
                        unresolved += 1
                elif rec.get('state') not in ('WAITING_PROVIDER','REFUSED'):
                    unresolved += 1
            except (OSError, ValueError, TypeError):
                unresolved += 1
        if unresolved:
            blockers.append('UNRESOLVED_UNIFIED_TASKS')
        return {'status': 'BLOCKED', 'blockers': blockers, 'unresolved_count': unresolved}
