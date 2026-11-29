"""Conservative classification of structured official API rejection responses.

No raw response body, header, key or URL is retained. A proxy/gateway response
does not establish upstream non-execution. Unknown/5xx/redirect/refusal and
malformed responses never authorize another attempt. This is a local policy,
not a proof of provider billing. Only the HTTP transport may supply evidence.
"""
from dataclasses import dataclass

@dataclass(frozen=True)
class ApiRejection:
    provider: str
    status: int
    code: str
    retry_after_sec: int = 0

def valid(e):
    if not isinstance(e,ApiRejection) or type(e.status) is not int or type(e.retry_after_sec) is not int:
        return False
    if e.provider=='CLAUDE':
        allowed={('AUTH_REJECTED',401),('GROUP_QUOTA_REJECTED',429)}
    elif e.provider=='GEMINI':
        allowed={('AUTH_REJECTED',400),('AUTH_REJECTED',401),('GROUP_QUOTA_REJECTED',429)}
    else:return False
    return ((e.code,e.status) in allowed and 0<=e.retry_after_sec<=86400 and
            (e.code=='GROUP_QUOTA_REJECTED' or e.retry_after_sec==0))

def classify(provider,base,response):
    # Explicit exact service origins; third-party compatible endpoints need
    # separately verified error contracts before any automatic resend.
    if (provider,base) not in (('CLAUDE','https://api.anthropic.com'),
                                ('GEMINI','https://generativelanguage.googleapis.com/v1beta')):
        return None
    status=getattr(response,'status_code',None)
    if type(status) is not int or status not in (400,401,429):return None
    try:
        body=response.json()
        if not isinstance(body,dict):return None
        err=body.get('error')
        if not isinstance(err,dict) or any(k in body for k in ('content','candidates','output','usage','usageMetadata')):return None
        code=None
        if provider=='CLAUDE' and body.get('type')=='error':
            if status==401 and err.get('type')=='authentication_error':code='AUTH_REJECTED'
            elif status==429 and err.get('type')=='rate_limit_error':code='GROUP_QUOTA_REJECTED'
        elif provider=='GEMINI' and type(err.get('code')) is int and err['code']==status:
            if status==401 and err.get('status')=='UNAUTHENTICATED':code='AUTH_REJECTED'
            elif status==429 and err.get('status')=='RESOURCE_EXHAUSTED':code='GROUP_QUOTA_REJECTED'
            elif status==400 and err.get('status')=='INVALID_ARGUMENT':
                details=err.get('details',[])
                if isinstance(details,list) and any(isinstance(d,dict) and
                    d.get('@type')=='type.googleapis.com/google.rpc.ErrorInfo' and
                    d.get('domain')=='googleapis.com' and d.get('reason') in ('API_KEY_INVALID','API_KEY_EXPIRED') for d in details):
                    code='AUTH_REJECTED'
        if code is None:return None
        retry=0
        if code=='GROUP_QUOTA_REJECTED':
            raw=getattr(response,'headers',{}).get('Retry-After','')
            if isinstance(raw,str) and 1<=len(raw)<=5 and raw.isascii() and raw.isdigit() and 1<=int(raw)<=86400:
                retry=int(raw)
        return ApiRejection(provider,status,code,retry)
    except (ValueError,TypeError,KeyError,AttributeError):
        return None
