"""Bounded diagnostic export. No prompt, answer, account, media, database or credentials."""
import json,re,zipfile,io
from .progress import clean_progress_detail

def filtered_detail(value):
    s=clean_progress_detail(value)
    s=re.sub(r'(?i)(?:[A-Z]:[\\/]|/home/|/Users/)[^\r\n]*','[LOCAL_PATH]',s)
    s=re.sub(r'https?://\S+','[URL]',s)
    s=re.sub(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}','[EMAIL]',s)
    s=re.sub(r'[A-Za-z0-9_+/=-]{28,}','[LONG_VALUE]',s)
    return s

def build(gateway,rows):
    # Gateway already filters by an allowlist. Never include raw DB rows.
    data={'version':'HF11','gateway':gateway,'studio_progress':[{'category':r['category'],'state':r['state'],'updated_at':r['updated_at'],'detail':filtered_detail(r['detail'])} for r in rows]}
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('DIAGNOSTIC.json',json.dumps(data,ensure_ascii=False,indent=2));z.writestr('README.txt','Filtered diagnostic only. No prompt/output, account names, credentials, source ZIP or database included. Review before sharing.\n')
    return out.getvalue()
