"""A2A opt-in native document collector. Uses the existing isolated CDP download
folder and HF15's bounded, same-origin fetch. No clipboard, no replay.
DOM selectors for document menus require real Muse acceptance.
"""
import base64
import hashlib
import json
import re
import time
from pathlib import Path
from hf15_response import fetch
import hf16_conversation as convo

VERSION = 'HF16_NATIVE_ARTIFACT_V1'
LIMIT = 1_500_000
MARKER = re.compile(r'HF16_NATIVE_[a-f0-9]{32}\Z')
NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}\.(?:json|md|txt)\Z')
FORMATS = {'JSON_OBJECT': '.json', 'JSON_ARRAY': '.json', 'MARKDOWN': '.md', 'TEXT': '.txt'}
REFUSALS = ("sorry, i can't help you with this request", "i can't help with this request",
            'i cannot assist with this request', 'xin lỗi, tôi không thể hỗ trợ yêu cầu này',
            'xin lỗi, tôi không thể giúp bạn xử lý yêu cầu này ngay được')


def validate_contract(c, prompt):
    if not isinstance(c, dict) or set(c) != {'protocol', 'format', 'filename', 'marker'}:
        raise ValueError('ARTIFACT_CONTRACT_FIELDS')
    fmt, name, marker = c['format'], c['filename'], c['marker']
    if (c['protocol'] != VERSION or not isinstance(fmt, str) or fmt not in FORMATS
            or not isinstance(name, str) or not NAME.fullmatch(name) or not name.endswith(FORMATS[fmt])
            or not isinstance(marker, str) or not MARKER.fullmatch(marker)
            or prompt.count(marker) != 1 or name not in prompt):
        raise ValueError('ARTIFACT_CONTRACT_INVALID')
    return c


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def refusal(text):
    return isinstance(text, str) and text.strip().casefold().replace('’', "'").startswith(REFUSALS)


def decode(raw, fmt):
    if not isinstance(raw, bytes) or not 0 < len(raw) <= LIMIT:
        raise ValueError('ARTIFACT_SIZE')
    t = raw.decode('utf-8-sig')
    if not t.strip() or any(ord(ch) < 32 and ch not in '\t\n\r' for ch in t):
        raise ValueError('ARTIFACT_TEXT_INVALID')
    if fmt in ('JSON_OBJECT', 'JSON_ARRAY'):
        def unique(pairs):
            d = {}
            for k, v in pairs:
                if k in d: raise ValueError('ARTIFACT_DUPLICATE_KEY')
                d[k] = v
            return d
        def invalid(_): raise ValueError('ARTIFACT_NONFINITE')
        obj = json.loads(t, object_pairs_hook=unique, parse_constant=invalid)
        if not isinstance(obj, dict if fmt == 'JSON_OBJECT' else list):
            raise ValueError('ARTIFACT_JSON_SHAPE')
        json.dumps(obj, allow_nan=False)
    elif fmt not in ('MARKDOWN', 'TEXT') or re.match(r'\s*<(?:!doctype\s+html|html\b)', t, re.I):
        raise ValueError('ARTIFACT_FORMAT')
    return t


def evidence(raw, contract, source):
    if source not in ('DIRECT_LINK', 'BROWSER_DOWNLOAD','CHAT_JSON'):
        raise ValueError('ARTIFACT_SOURCE')
    if source=='CHAT_JSON' and contract['format'] not in ('JSON_OBJECT','JSON_ARRAY'):raise ValueError('ARTIFACT_INLINE_FORMAT')
    text = decode(raw, contract['format'])
    if source=='CHAT_JSON' and not inline_candidate([text],contract):raise ValueError('ARTIFACT_INLINE_NOT_RESULT')
    if refusal(text): raise ValueError('ARTIFACT_REFUSAL')
    return text, {'response_source': source, 'native_artifact': {
        'protocol': VERSION, 'filename': contract['filename'], 'format': contract['format'],
        'bytes': len(raw), 'sha256': sha(raw), 'content_b64': base64.b64encode(raw).decode('ascii')}}


def inline_candidate(texts,contract):
    # Only an entire stable single JSON bubble, never a fragment, prose,
    # Markdown fence, question/options/approval, or inferred file contents.
    if contract['format'] not in ('JSON_OBJECT','JSON_ARRAY') or len(texts)!=1:return None
    try:
        raw=texts[0].encode('utf-8')
        obj=json.loads(decode(raw,contract['format']))
        if isinstance(obj,dict) and (obj.get('schema')=='CP07_CONVERSATION_QUESTION_V1'
                or obj.get('kind') in ('CLARIFICATION','OPTIONS','CONFIRMATION')):return None
        return raw
    except (ValueError,TypeError,AttributeError,UnicodeError):return None

def verify_receipt(r):
    c=r.get('output_contract')
    if c is None:return True  # legacy unchanged
    if r.get('state')!='COMPLETED':return False
    try:
        text=r['text']
        if not isinstance(text,str) or sha(text.encode())!=r['output_sha256']:return False
        if r.get('response_source')=='CHAT_REFUSAL':
            return refusal(text) and 'native_artifact' not in r
        if r.get('response_source')=='CHAT_REVIEW':
            return (r.get('review_reason') in ('CLARIFICATION_UNRESOLVED','EXPECTED_FILE_NOT_FOUND')
                    and 'native_artifact' not in r and not refusal(text)
                    and isinstance(r.get('conversation_policy_sha256'),str)
                    and bool(re.fullmatch(r'[a-f0-9]{64}',r['conversation_policy_sha256']))
                    and 0<len(text.encode())<=LIMIT)
        a=r['native_artifact']
        if (r['response_source'] not in ('DIRECT_LINK','BROWSER_DOWNLOAD','CHAT_JSON') or a['protocol']!=VERSION
            or a['filename']!=c['filename'] or a['format']!=c['format']
            or not isinstance(a['content_b64'],str) or len(a['content_b64'])>LIMIT*4//3+8):return False
        raw=base64.b64decode(a['content_b64'],validate=True)
        return (type(a['bytes']) is int and len(raw)==a['bytes'] and sha(raw)==a['sha256']
                and decode(raw,c['format'])==text and not refusal(text)
                and (r['response_source']!='CHAT_JSON' or inline_candidate([text],c)==raw))
    except (KeyError,ValueError,TypeError,UnicodeError,AttributeError):return False


def finish_artifact(engine,c,thread,raw,source):
    s=snapshot(engine,c,thread=thread);require_bound(s,thread,c)
    refused=[t for t in s.get('prior_texts',[])+s.get('texts',[]) if refusal(t)]
    if refused:return refused[-1],{'response_source':'CHAT_REFUSAL'}
    if s.get('cards',0)>1 or len(s.get('links',[]))>1:raise ValueError('ARTIFACT_MULTIPLE_CANDIDATES')
    text,meta=evidence(raw,c,source)
    # Compare only complete inline JSON of the required shape; do not parse
    # arbitrary fragments or silently pick conflicting complete answers.
    if c['format'] in ('JSON_OBJECT','JSON_ARRAY'):
        for t in s.get('texts',[]):
            try:other=json.loads(decode(t.encode(),c['format']))
            except (ValueError,TypeError):continue
            if json.dumps(other,sort_keys=True,ensure_ascii=False)!=json.dumps(json.loads(text),sort_keys=True,ensure_ascii=False):
                raise ValueError('ARTIFACT_INLINE_CONFLICT')
    return text,meta

# Existing HF15 bubble scope and known attachment presentation wrappers. Menu
# labels are based on the user's real screenshots; actual attributes must be
# confirmed in live acceptance. Never click arbitrary global download buttons.
DOM = r'''(function(c, action, thread){
 const visible=e=>!!e && e.getClientRects().length>0 && getComputedStyle(e).visibility!=='hidden';
 const sel='div[class*="hatch-chat-groupable-bubble"],[data-message-author-role="assistant"],[data-message-author-role="user"]';
 const role=e=>{const s=String(e.className||''),r=e.getAttribute('data-message-author-role');return r==='user'||s.includes('chat-user-bubble')?'user':r==='assistant'||s.includes('hatch-agent-bubble-bg')?'assistant':''};
 const all=[...document.querySelectorAll(sel)].filter(e=>role(e)).filter(e=>{for(let p=e.parentElement;p;p=p.parentElement)if(p.matches(sel)&&role(p))return false;return true});
 const users=all.filter(e=>role(e)==='user');const last=users.at(-1);
 const text=e=>(e.innerText||e.textContent||'').trim();
 const stop=[...document.querySelectorAll('[data-testid="hatch-composer-stop-button"],button[aria-label*="Stop" i],button[aria-label*="停止"]')].some(visible);
 const approval=[...document.querySelectorAll('[role="dialog"],button,[role="button"],span')].some(e=>visible(e)&&/^(Needs approval\s*[·•]|Allow Muse to access\s+)/i.test(text(e))&&text(e).length<180);
 const href=location.href;const markers=c._markers||[c.marker];const matched=users.length===markers.length&&users.every((u,i)=>text(u).includes(markers[i])&&text(u).split(markers[i]).length===2);const bound=!!last&&matched&&/^https:\/\/muse\.ai\/thread\/[A-Za-z0-9-]{10,100}$/.test(href)&&(!thread||href===thread);
 const after=last?all.slice(all.indexOf(last)+1).filter(e=>role(e)==='assistant'):[];
 const scope=last?.closest('[class*="chat-scroll"],[class*="hatch-chat-scroll"]');
 const belongs=e=>after.some(b=>b===e||b.contains(e)) || (!!last && !!scope && scope===e.closest('[class*="chat-scroll"],[class*="hatch-chat-scroll"]') && !!(last.compareDocumentPosition(e)&Node.DOCUMENT_POSITION_FOLLOWING)&&!last.contains(e)&&!e.closest('form,[class*="chat-user-bubble"],[data-message-author-role="user"]'));
 const wrappers=[...document.querySelectorAll('[data-testid^="hatch-chat-attachment-presentation-"],[class*="group/widget-presentation"]')].filter(e=>bound&&visible(e)&&belongs(e)&&text(e).split(/\r?\n/).some(s=>s.trim()===c.filename));
 const cards=wrappers.filter(e=>!wrappers.some(x=>x!==e&&e.contains(x)));
 const links=[];for(const b of [...after,...cards])for(const a of b.querySelectorAll('a[href]')){try{const u=new URL(a.href,href);const n=a.getAttribute('download')||text(a);if(u.origin===location.origin&&(n===c.filename||decodeURIComponent(u.pathname.split('/').pop())===c.filename))links.push(u.href)}catch(_){}}
 const prior=last?all.slice(0,all.indexOf(last)).filter(e=>role(e)==='assistant').map(text).filter(Boolean):[];
 const result={thread:href,users:users.length,bound,stop,approval,texts:after.map(text).filter(Boolean).map(t=>t.slice(0,1500001)),prior_texts:prior.map(t=>t.slice(0,1500001)),cards:cards.length,links:[...new Set(links)],action:'NONE'};
 const enabled=e=>visible(e)&&!e.disabled&&e.getAttribute('aria-disabled')!=='true'&&!e.hasAttribute('data-disabled');
 const menus=()=>[...document.querySelectorAll('[role="menu"],[data-slot="dropdown-menu-content"]')].filter(visible);
 const targets=()=>[...document.querySelectorAll('[role="menuitem"][data-slot="dropdown-menu-item"]')].filter(e=>enabled(e)&&text(e)===(c.format==='MARKDOWN'?'Download as Markdown':'Download')&&(c.format==='MARKDOWN'||e.getAttribute('data-pel-click')==='artifact_options_download_click')&&e.closest('[role="menu"],[data-slot="dropdown-menu-content"]'));
 const point=e=>{const r=e.getBoundingClientRect(),x=Math.round(r.left+r.width/2),y=Math.round(r.top+r.height/2),hit=document.elementFromPoint(x,y);return hit&&(e===hit||e.contains(hit))?{x,y}:null};
 result.menu_count=menus().length;result.target_count=targets().length;
 if(action==='inspect')return JSON.stringify(result);
 if(!bound||stop||approval||cards.length!==1)return JSON.stringify(result);
 const card=cards[0];const group=card.closest('[class*="group/widget-presentation"]')||card.closest('div[class*="hatch-chat-groupable-bubble"]')||card;
 if(!belongs(group)||!group.contains(card))return JSON.stringify(result);
 if(action==='hover'){const r=group.getBoundingClientRect();result.rect={x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2)};return JSON.stringify(result)}
 if(action==='open'){
  if(menus().length||targets().length)return JSON.stringify(result);
  const bs=[...group.querySelectorAll('button,[role="button"]')].filter(e=>visible(e)&&!e.disabled&&e.getAttribute('aria-disabled')!=='true'&&(/^(more actions|more options|more|message actions|ellipsis)$/i.test((e.getAttribute('aria-label')||e.getAttribute('title')||'').trim())||!!e.querySelector('svg.lucide-ellipsis,svg.lucide-more-horizontal')));
  if(bs.length===1){const p=point(bs[0]);if(p){result.rect=p;result.action='MENU_READY'}}
 }
 if(action==='download'){
  const ts=targets();if(menus().length===1&&ts.length===1){const p=point(ts[0]);if(p){result.rect=p;result.action='DOWNLOAD_READY'}}
 }
 return JSON.stringify(result);
})(%s,%s,%s)'''


def snapshot(engine, contract, action='inspect', thread=''):
    r = json.loads(engine.page.js(DOM % (json.dumps(contract), json.dumps(action), json.dumps(thread)), timeout=15) or '{}')
    if not isinstance(r, dict): raise ValueError('ARTIFACT_DOM_INVALID')
    return r


def require_bound(s, thread, c=None):
    if not (s.get('bound') is True and s.get('users') == len((c or {}).get('_markers',[None])) and s.get('thread') == thread
            and not s.get('stop') and not s.get('approval')):
        raise ValueError('ARTIFACT_TURN_CHANGED')


def wait_download(directory, before, filename, timeout=60, clock=time.monotonic, sleep=time.sleep):
    """One exact, newly downloaded file, stable bytes; never pick latest arbitrary file."""
    deadline = clock() + timeout; last = None; stable = 0
    while clock() < deadline:
        sleep(.5)
        new = [p for p in directory.iterdir() if p.name not in before]
        if any(p.is_symlink() for p in new): raise ValueError('ARTIFACT_DOWNLOAD_SYMLINK')
        if any(p.name.endswith(('.crdownload', '.tmp')) for p in new): continue
        if not new: continue
        if len(new) != 1 or new[0].name != filename or not new[0].is_file():
            raise ValueError('ARTIFACT_DOWNLOAD_AMBIGUOUS')
        p = new[0]; st = p.stat(); cur = (st.st_size, st.st_mtime_ns)
        if st.st_size > LIMIT: raise ValueError('ARTIFACT_SIZE')
        stable = stable + 1 if cur == last else 0; last = cur
        if st.st_size > 0 and stable >= 2:
            with p.open('rb') as f: raw = f.read(LIMIT + 1)
            if p.stat().st_mtime_ns == cur[1] and len(raw) == cur[0]: return raw
    raise ValueError('ARTIFACT_DOWNLOAD_TIMEOUT')


def mouse_click(engine, rect):
    if not isinstance(rect,dict) or set(rect)!={'x','y'} or not all(type(v) is int and 0<=v<=20000 for v in rect.values()):
        raise ValueError('ARTIFACT_CLICK_POINT_INVALID')
    engine.page.send('Input.dispatchMouseEvent',{'type':'mouseMoved',**rect})
    engine.page.send('Input.dispatchMouseEvent',{'type':'mousePressed','button':'left','buttons':1,'clickCount':1,**rect})
    engine.page.send('Input.dispatchMouseEvent',{'type':'mouseReleased','button':'left','buttons':0,'clickCount':1,**rect})


def wait_action(engine,c,thread,action,expected,timeout=10,clock=time.monotonic,sleep=time.sleep):
    deadline=clock()+timeout
    while clock()<deadline:
        s=snapshot(engine,c,action,thread);require_bound(s,thread,c)
        if any(refusal(t) for t in s.get('prior_texts',[])+s.get('texts',[])):raise ValueError('ARTIFACT_REFUSAL_BEFORE_CLICK')
        if s.get('cards')!=1 or len(s.get('links',[]))>1:raise ValueError('ARTIFACT_MULTIPLE_OR_MISSING_CANDIDATES')
        if s.get('menu_count',0)>1 or s.get('target_count',0)>1:raise ValueError('ARTIFACT_MENU_AMBIGUOUS')
        if action=='open' and (s.get('menu_count') or s.get('target_count')):raise ValueError('ARTIFACT_PREEXISTING_MENU')
        if s.get('action')==expected:return s.get('rect')
        sleep(.25)
    raise ValueError('ARTIFACT_MENU_NOT_FOUND' if action=='open' else 'ARTIFACT_DOWNLOAD_MENU_NOT_FOUND')


def download(engine, c, thread):
    # engine.download_dir falls back to a shared folder if no context is active.
    # Never use that fallback: require the existing context-local CDP directory.
    directory = Path(engine.download_dir)
    if (not engine.current_context_id or directory.resolve() != directory.absolute()
            or directory.name[:8] != 'context-' or not directory.is_dir()
            or directory.parent.resolve() != Path(engine.cfg.download_dir).resolve()):
        raise ValueError('ARTIFACT_DOWNLOAD_SCOPE')
    before = {p.name for p in directory.iterdir()}
    if c['filename'] in before: raise ValueError('ARTIFACT_DOWNLOAD_EXISTS')
    s = snapshot(engine, c, 'hover', thread); require_bound(s, thread, c)
    rect = s.get('rect')
    if not isinstance(rect, dict) or not all(type(rect.get(k)) is int for k in ('x','y')):
        raise ValueError('ARTIFACT_CARD_NOT_FOUND')
    engine.page.send('Input.dispatchMouseEvent', {'type':'mouseMoved', **rect})
    # Radix menus can listen to pointerdown rather than DOM click(). Resolve
    # coordinates from the bound card and dispatch one real CDP click each.
    mouse_click(engine,wait_action(engine,c,thread,'open','MENU_READY'))
    mouse_click(engine,wait_action(engine,c,thread,'download','DOWNLOAD_READY'))
    raw = wait_download(directory, before, c['filename'])
    require_bound(snapshot(engine, c, thread=thread), thread, c)
    return raw


def collect(engine, cookies, expires, aid, prompt, c, progress=lambda **kw:None,
            timeout=1200, clock=time.monotonic, sleep=time.sleep, conversation=None):
    validate_contract(c, prompt)
    if conversation is not None:convo.validate(conversation)
    original=dict(c);c=dict(c)
    turns=[];seen=set();pending=False
    engine.ensure_page(cookies, expires, account_id=aid)
    engine.reset_thread(for_chat=False)
    before = snapshot(engine, c)
    if before.get('thread') != 'https://muse.ai/thread/new' or before.get('users') != 0 or before.get('stop') or before.get('approval'):
        raise ValueError('ARTIFACT_FRESH_THREAD_REQUIRED')
    sent = engine._send(prompt, single_attempt=True)
    if sent == 'prompt-mismatch':
        raise ValueError('ARTIFACT_PROMPT_MISMATCH')
    if sent != 'clicked':
        raise ValueError('ARTIFACT_SEND_UNCERTAIN')
    deadline=clock()+timeout; thread=''; signature=None; stable=clock(); next_progress=0; saw_text=False
    review_reason=None; grace_used=False
    def review(s,reason):
        require_bound(s,thread,c)
        if any(refusal(t) for t in s.get('prior_texts',[])+s.get('texts',[])):
            raise ValueError('ARTIFACT_REFUSAL_BEFORE_REVIEW')
        if s.get('cards') or s.get('links'):raise ValueError('ARTIFACT_REVIEW_FILE_CONFLICT')
        text='\n'.join(s.get('texts',[]))
        if not 0<len(text.encode())<=LIMIT:raise ValueError('ARTIFACT_REVIEW_TEXT')
        return text,{'response_source':'CHAT_REVIEW','review_reason':reason}
    while clock()<deadline:
        sleep(.5)
        s=snapshot(engine,c,thread=thread)
        if not s.get('bound'):
            if thread and (not pending or s.get('thread')!=thread or s.get('users') not in (len(c.get('_markers',[c['marker']]))-1,len(c.get('_markers',[c['marker']])))):
                raise ValueError('ARTIFACT_TURN_CHANGED')
            continue
        if thread and s.get('thread')!=thread:raise ValueError('ARTIFACT_TURN_CHANGED')
        thread=s['thread'];pending=False
        require_bound(s,thread,c) if not s.get('stop') and not s.get('approval') else None
        if s.get('approval'):raise ValueError('ARTIFACT_APPROVAL_REQUIRED')
        texts=s.get('texts',[]); links=s.get('links',[]); cards=s.get('cards',0)
        saw_text = saw_text or bool(texts)
        sig=(tuple(texts),tuple(links),cards,s.get('stop'))
        if sig!=signature:signature=sig;stable=clock()
        if clock()>=next_progress:
            progress(stage='ARTIFACT_WAIT',artifact_cards=cards,artifact_links=len(links),assistant_bubbles=len(texts));next_progress=clock()+5
        if s.get('stop') or clock()-stable<4:continue
        refused=[t for t in s.get('prior_texts',[])+texts if refusal(t)]
        if refused:
            return refused[-1], {'response_source':'CHAT_REFUSAL'}
        if len(links)>1 or cards>1:raise ValueError('ARTIFACT_MULTIPLE_CANDIDATES')
        if len(links)==1:
            progress(stage='ARTIFACT_FETCH')
            result=fetch(engine,links[0],LIMIT)
            if result:
                return finish_artifact(engine,c,thread,result[0],'DIRECT_LINK')
            # A failed same-origin read is not an AI resend. Try the file menu once.
        if cards==1:
            progress(stage='ARTIFACT_DOWNLOAD')
            return finish_artifact(engine,c,thread,download(engine,c,thread),'BROWSER_DOWNLOAD')
        if not pending and not cards and not links and clock()-stable>=15:
            raw=inline_candidate(texts,c)
            if raw is not None:
                now=snapshot(engine,c,thread=thread);require_bound(now,thread,c)
                if now.get('texts')==texts and not now.get('cards') and not now.get('links'):
                    refused=[t for t in now.get('prior_texts',[])+texts if refusal(t)]
                    if refused:return refused[-1],{'response_source':'CHAT_REFUSAL'}
                    progress(stage='CHAT_JSON_CAPTURE')
                    return evidence(raw,c,'CHAT_JSON')
        if conversation is not None and not pending and not review_reason and clock()-stable>=15:
            q=convo.exact_question(texts,conversation)
            if q is not None:
                reply=convo.reply(conversation,q,original,turns,seen)
                if reply is None:
                    # A late document may still arrive in this same leased page.
                    # Do not send again; preserve the final response if none arrives.
                    review_reason='CLARIFICATION_UNRESOLVED'
                    progress(stage='CLARIFICATION_OBSERVE_ONLY')
                    continue
                # Recheck the exact active page immediately before durable progress/send.
                now=snapshot(engine,c,thread=thread);require_bound(now,thread,c)
                if now.get('texts')!=texts or now.get('cards') or now.get('links') or any(refusal(t) for t in now.get('prior_texts',[])+now.get('texts',[])):
                    raise ValueError('ARTIFACT_CLARIFICATION_CHANGED')
                prompt2,marker,entry=reply
                progress(stage='CLARIFICATION_SEND_BOUNDARY',conversation_turns=turns+[entry])
                if engine._send(prompt2,single_attempt=True)!='clicked':raise ValueError('ARTIFACT_CLARIFICATION_SEND_UNCERTAIN')
                seen.add(q['question_id']);turns.append(entry)
                c['_markers']=c.get('_markers',[original['marker']])+[marker]
                c['marker']=marker;pending=True;signature=None;stable=clock()
        # A non-refusal text bubble may precede a document by several minutes.
        # Observe only within the original bounded deadline; never resend.
        if conversation is not None and not grace_used and texts and clock()+1>=deadline:
            # One bounded extension, while the original account/page remains
            # leased. This is observation only, never a new send.
            grace_used=True;deadline+=120
            progress(stage='ARTIFACT_LATE_OBSERVATION')
            review_reason=review_reason or 'EXPECTED_FILE_NOT_FOUND'
    if conversation is not None and thread and not pending:
        s=snapshot(engine,c,thread=thread)
        require_bound(s,thread,c)
        refused=[t for t in s.get('prior_texts',[])+s.get('texts',[]) if refusal(t)]
        if refused:return refused[-1],{'response_source':'CHAT_REFUSAL'}
        if not s.get('cards') and not s.get('links') and s.get('texts') and clock()-stable>=4 and sig==(tuple(s['texts']),tuple(s.get('links',[])),s.get('cards',0),s.get('stop')):
            return review(s,review_reason or 'EXPECTED_FILE_NOT_FOUND')
    raise ValueError('ARTIFACT_EXPECTED_FILE_NOT_FOUND' if saw_text else 'ARTIFACT_RESPONSE_TIMEOUT')
