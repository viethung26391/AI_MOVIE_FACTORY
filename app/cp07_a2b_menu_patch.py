"""A2B HF02: exact source transform, no changed AI request or retry."""
import hashlib
OLD='ad2f3ffa2d7b5753c747aedef9640233b66199719938545ebe4f943df345b05d'
NEW='11230113d9e066ef0368a1d4a5dd3550c07b0c13f177753c9b3afc3423f26674'
def transform(raw):
    if hashlib.sha256(raw).hexdigest()!=OLD:raise ValueError('NATIVE_BASELINE_HASH_MISMATCH')
    s=raw.decode('utf-8')
    def replace(old,new):
        nonlocal s
        if s.count(old)!=1:raise ValueError('NATIVE_PATCH_ANCHOR_MISMATCH')
        s=s.replace(old,new)
    replace(''' const targets=()=>[...document.querySelectorAll('button,[role="button"],[role="menuitem"],[role="option"]')].filter(e=>visible(e)&&text(e)===(c.format==='MARKDOWN'?'Download as Markdown':'Download')).filter(e=>!e.disabled&&e.getAttribute('aria-disabled')!=='true');''',''' const enabled=e=>visible(e)&&!e.disabled&&e.getAttribute('aria-disabled')!=='true'&&!e.hasAttribute('data-disabled');
 const menus=()=>[...document.querySelectorAll('[role="menu"],[data-slot="dropdown-menu-content"]')].filter(visible);
 const targets=()=>[...document.querySelectorAll('[role="menuitem"][data-slot="dropdown-menu-item"]')].filter(e=>enabled(e)&&text(e)===(c.format==='MARKDOWN'?'Download as Markdown':'Download')&&(c.format==='MARKDOWN'||e.getAttribute('data-pel-click')==='artifact_options_download_click')&&e.closest('[role="menu"],[data-slot="dropdown-menu-content"]'));
 const point=e=>{const r=e.getBoundingClientRect(),x=Math.round(r.left+r.width/2),y=Math.round(r.top+r.height/2),hit=document.elementFromPoint(x,y);return hit&&(e===hit||e.contains(hit))?{x,y}:null};
 result.menu_count=menus().length;result.target_count=targets().length;''')
    replace('''  if(targets().length)return JSON.stringify(result);''','''  if(menus().length||targets().length)return JSON.stringify(result);''')
    replace('''  if(bs.length===1){bs[0].click();result.action='MENU_OPENED'}''','''  if(bs.length===1){const p=point(bs[0]);if(p){result.rect=p;result.action='MENU_READY'}}''')
    replace('''  const ts=targets();if(ts.length===1){ts[0].click();result.action='DOWNLOAD_CLICKED'}''','''  const ts=targets();if(menus().length===1&&ts.length===1){const p=point(ts[0]);if(p){result.rect=p;result.action='DOWNLOAD_READY'}}''')
    replace('''def download(engine, c, thread):''','''def mouse_click(engine, rect):
    if not isinstance(rect,dict) or set(rect)!={'x','y'} or not all(type(v) is int and 0<=v<=20000 for v in rect.values()):
        raise ValueError('ARTIFACT_CLICK_POINT_INVALID')
    engine.page.send('Input.dispatchMouseEvent',{'type':'mouseMoved',**rect})
    engine.page.send('Input.dispatchMouseEvent',{'type':'mousePressed','button':'left','buttons':1,'clickCount':1,**rect})
    engine.page.send('Input.dispatchMouseEvent',{'type':'mouseReleased','button':'left','buttons':0,'clickCount':1,**rect})


def wait_action(engine,c,thread,action,expected,timeout=10,clock=time.monotonic,sleep=time.sleep):
    deadline=clock()+timeout
    while clock()<deadline:
        s=snapshot(engine,c,action,thread);require_bound(s,thread)
        if any(refusal(t) for t in s.get('texts',[])):raise ValueError('ARTIFACT_REFUSAL_BEFORE_CLICK')
        if s.get('cards')!=1 or len(s.get('links',[]))>1:raise ValueError('ARTIFACT_MULTIPLE_OR_MISSING_CANDIDATES')
        if s.get('menu_count',0)>1 or s.get('target_count',0)>1:raise ValueError('ARTIFACT_MENU_AMBIGUOUS')
        if action=='open' and (s.get('menu_count') or s.get('target_count')):raise ValueError('ARTIFACT_PREEXISTING_MENU')
        if s.get('action')==expected:return s.get('rect')
        sleep(.25)
    raise ValueError('ARTIFACT_MENU_NOT_FOUND' if action=='open' else 'ARTIFACT_DOWNLOAD_MENU_NOT_FOUND')


def download(engine, c, thread):''')
    replace('''    time.sleep(.5)
    s = snapshot(engine, c, 'open', thread); require_bound(s, thread)
    if s.get('action') != 'MENU_OPENED': raise ValueError('ARTIFACT_MENU_NOT_FOUND')
    # Read-only observation until the uniquely labelled menu item appears;
    # only one click is issued, and no retries after an uncertain click.
    time.sleep(.5)
    s = snapshot(engine, c, 'download', thread); require_bound(s, thread)
    if s.get('action') != 'DOWNLOAD_CLICKED': raise ValueError('ARTIFACT_DOWNLOAD_MENU_NOT_FOUND')''','''    # Radix menus can listen to pointerdown rather than DOM click(). Resolve
    # coordinates from the bound card and dispatch one real CDP click each.
    mouse_click(engine,wait_action(engine,c,thread,'open','MENU_READY'))
    mouse_click(engine,wait_action(engine,c,thread,'download','DOWNLOAD_READY'))''')
    result=s.encode('utf-8')
    if hashlib.sha256(result).hexdigest()!=NEW:raise ValueError('NATIVE_PATCH_OUTPUT_HASH_MISMATCH')
    return result
