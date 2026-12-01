"""Bounded SR02 readiness recheck using the existing local account-test action.

No generation, session import, proxy editing, account rotation or retry in this
module. Existing account-test may update its normal session/quota diagnostics.
"""
AFFECTED=('851e0bba849c','9568f13bb854')
BLOCKED={'DISABLED','NO_SESSION','PROXY_COOLDOWN','BUSY','ACCOUNT_UNAVAILABLE',
         'QUOTA_EXHAUSTED'}

def classify_session(result):
    if not isinstance(result,dict) or type(result.get('ok')) is not bool:
        return 'UNVERIFIED_RESPONSE'
    if result['ok']:
        return 'PAGE_READY'
    msg=result.get('message')
    msg=msg if isinstance(msg,str) else ''
    # Never export arbitrary response text, account data or exceptions.
    if '页面加载超时' in msg:return 'COMPOSER_NOT_READY'
    if 'Connecting...' in msg or '页面网关连接超时' in msg:return 'CONNECTING_TIMEOUT'
    if '会话已被' in msg or '重新导入 cookie' in msg:return 'SESSION_REVIEW_REQUIRED'
    if '代理浏览器连接失败' in msg:return 'PROXY_CONNECTION_FAILED'
    if '额度' in msg or 'rate limit' in msg.lower():return 'LIMIT_REVIEW_REQUIRED'
    return 'PAGE_TEST_FAILED_UNCLASSIFIED'

def readiness(client,observe,*,authorized=False,save=lambda r:None):
    """At most one existing page/session test per affected account per run."""
    if not authorized:return {'state':'AUTHORIZATION_REQUIRED','accounts':[]}
    view=observe(client.accounts(),client.pool_health())
    if view is None or view.get('busy')!=0:
        return {'state':'POOL_UNVERIFIED_OR_BUSY','accounts':[]}
    rows={a['account_id']:a for a in view['accounts']}
    out=[]
    for aid in AFFECTED:
        row=rows.get(aid)
        if row is None or row['state'] in BLOCKED:
            state='NOT_ELIGIBLE_FOR_TEST'
        else:
            try:state=classify_session(client.account_test(aid))
            except Exception:state='TEST_TRANSPORT_UNCONFIRMED'
        out.append({'account_id':aid,'state':state})
        save({'state':'TESTING','accounts':list(out)})
        # A possible provider restriction or ambiguous request is not a
        # reason to continue probing other accounts in this run.
        if state in ('LIMIT_REVIEW_REQUIRED','TEST_TRANSPORT_UNCONFIRMED'):
            break
    ready=len(out)==len(AFFECTED) and all(r['state']=='PAGE_READY' for r in out)
    return {'state':'AFFECTED_PAGES_READY' if ready else 'PAGE_READINESS_NOT_VERIFIED',
            'accounts':out}
