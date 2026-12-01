"""MEGA10 B1: fail-closed direct API dispatch policy.

No monetary reservation or verified subscription connector is implemented by
this module. Therefore no new paid direct API request is authorized, including
probes. Historic receipts and vault configuration remain readable. There is no
environment switch, key-presence override, or automatic spend authorization.
"""
DIALOGUE_TASKS=frozenset(('DIALOGUE_DRAFT','DIALOGUE_POLISH','DIALOGUE_REVIEW',
                          'DIALOGUE_CONTINUITY','DIALOGUE_TIMING'))
DIRECT=frozenset(('CLAUDE','GEMINI'))
VERSION='MEGA10_ZERO_EXTRA_CREDIT_B1'

class CreditPolicyBlocked(ValueError):
    pass

def direct_block_reason(provider,task=None):
    if provider=='GEMINI':return 'GEMINI_CHAT_ONLY_NO_DIRECT_API'
    if provider=='CLAUDE':
        if task is not None and task not in DIALOGUE_TASKS:return 'CLAUDE_DIALOGUE_ONLY'
        return 'CLAUDE_ZERO_BUDGET_BLOCKED'
    raise CreditPolicyBlocked('DIRECT_PROVIDER_UNKNOWN')

def require_direct_send(provider,task):
    reason=direct_block_reason(provider,task)
    if reason is not None:raise CreditPolicyBlocked(reason)

def blocked_identity(provider):
    if provider not in DIRECT:raise CreditPolicyBlocked('DIRECT_PROVIDER_UNKNOWN')
    return {'connection_id':'POLICY_BLOCKED_'+provider,'model_id':'NOT_CONFIGURED'}

def placeholder_reason(provider,task=None):
    return direct_block_reason(provider,task) or 'DIRECT_CONNECTION_NOT_CONFIGURED'

def status_text():
    return ('Claude: DIALOGUE ONLY · ngân sách được duyệt 0 · khóa gửi API. '
            'Gemini: CHAT/TEXT ONLY · khóa API trực tiếp. '
            'Flow: chưa có kết nối tự động được xác minh; không gửi ảnh/video. '
            'Quota/chi phí thực tế từ nhà cung cấp: chưa xác minh.')
