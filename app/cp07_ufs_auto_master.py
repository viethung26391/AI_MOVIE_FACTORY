"""Review the actual native Master candidate with existing Muse ANALYSIS.
No new renderer, no generated approval, and no retry for ambiguous media sends.
"""
from pathlib import Path
import json
from . import native, gpt_gateway_link as link
from .cp07_unified_router import RouteError,digest,require_id
from .media import file_sha256

VERSION='UFS_MASTER_REVIEW_V1'


def validate_report(value,sha):
    if (not isinstance(value,dict) or set(value)!={'candidate_sha256','decision','reason'}
        or value['candidate_sha256']!=sha or value['decision'] not in ('USE','REPAIR','UNCERTAIN')
        or not isinstance(value['reason'],str) or not 0<len(value['reason'].strip())<=2000):
        raise RouteError('UFS_MASTER_REVIEW_SCHEMA')
    return value


def attachment_digest(path,root,parents):
    """Hash the actual attachment; for converted WEBP verify identical RGB pixels.
    Never compare hashes of different file formats or trust a mutable receipt path.
    """
    path=Path(path);root=Path(root)
    if parents:attachment=root/'comparison.png'
    elif path.suffix.lower()=='.webp':attachment=root/'candidate.png'
    else:attachment=path
    if attachment.is_symlink() or not attachment.is_file():raise RouteError('UFS_MASTER_REVIEW_ATTACHMENT_MISSING')
    if not parents and attachment!=path:
        from PIL import Image,ImageChops
        with Image.open(path) as source,Image.open(attachment) as converted:
            a=source.convert('RGB');b=converted.convert('RGB')
            if converted.format!='PNG' or a.size!=b.size or ImageChops.difference(a,b).getbbox() is not None:
                raise RouteError('UFS_MASTER_REVIEW_CONVERSION_CHANGED')
    return file_sha256(attachment)


def review_candidate(store,pid,slot,asset,muse,stop):
    from .asset_reuse import owner
    from .canvas_actions import image_path
    from .hf15_auto import parse_json
    sid=require_id(slot['slot_id']);aid=require_id(asset['asset_id'])
    if slot['selected_asset_id'] or asset['owner_type']!=slot['owner_type'] or asset['owner_id']!=slot['owner_id']:
        raise RouteError('UFS_MASTER_REVIEW_SCOPE')
    path=Path(image_path(asset['local_path'],asset['sha256']))
    attempt=store.one('SELECT * FROM native_attempts WHERE project_id=? AND slot_id=? AND asset_id=?',(pid,sid,aid))
    if not attempt:raise RouteError('UFS_MASTER_REVIEW_ATTEMPT')
    parents=json.loads(attempt['inputs'])
    for parent,old in parents.items():
        if native.resolve(store,pid,parent)['asset_id']!=old:raise RouteError('UFS_MASTER_REVIEW_PARENT_CHANGED')
    spec=json.loads(slot['spec'])
    if slot['owner_type']=='prop':
        from .cp07_ufs_prop_master import context,read_slot
        from .cp07_studio_candidate import read_owner
        if parents or read_slot(store,pid,read_owner(store.path.parent,pid),spec['ufs_prop'])!=slot:
            raise RouteError('UFS_PROP_MASTER_REVIEW_SCOPE')
        ctx=context(slot,asset)
    elif slot['owner_type']=='keyframe':
        from .cp07_ufs_frame_review import frame_context
        ctx=frame_context(store,pid,slot,asset,parents)
        if ctx is None:raise RouteError('UFS_FRAME_REVIEW_NOT_REQUIRED')
    else:
        o=owner(store,pid,slot['owner_type'],slot['owner_id'])
        if not o:raise RouteError('UFS_MASTER_REVIEW_OWNER')
        ctx={'project_id':pid,'slot_id':sid,'candidate_sha256':asset['sha256'],
             'role':slot['role'],'name':o['name'],'description':o['description'],
             'prompt':spec.get('prompt',''),'negative_prompt':spec.get('negative_prompt',''),
             'parent_asset_ids':parents}
    identity=digest({'schema':VERSION,'context':ctx})
    root=store.path.parent/'hf16'/require_id(pid)/'ufs_master_review'/sid/aid
    p=root/'review.json'
    if root.resolve()!=root.absolute() or p.is_symlink():raise RouteError('UFS_MASTER_REVIEW_PATH')
    if p.exists():
        old=link.load(p)
        if (old.get('identity')!=identity or digest({k:v for k,v in old.items() if k!='sha256'})!=old.get('sha256')):
            raise RouteError('UFS_MASTER_REVIEW_CHANGED_NO_RESEND')
        if slot['owner_type'] in ('prop','keyframe') and old.get('attachment_sha256')!=attachment_digest(path,root,parents):
            raise RouteError('UFS_MASTER_REVIEW_ATTACHMENT_CHANGED_NO_RESEND')
        return validate_report(old['report'],asset['sha256'])
    if stop.is_set():raise RouteError('UFS_MASTER_REVIEW_STOP')
    # Inspect the actual candidate only. Parent hashes are technical bindings,
    # not visual evidence of consistency; supplemental sheets require side by
    # side evidence before they may receive USE.
    attachment=path
    if parents:
        from PIL import Image,ImageOps,ImageDraw
        import io
        imgs=[('CANDIDATE',path)]
        for key,old in sorted(parents.items()):
            a=native.resolve(store,pid,key)
            label='LOCKED REFERENCE'
            if slot['owner_type']=='keyframe':label='REF '+str(len(imgs))+' '+a['owner_type']+' '+a['owner_id'][:48]
            imgs.append((label,Path(image_path(a['local_path'],a['sha256']))))
        if len(imgs)>11:raise RouteError('UFS_MASTER_REVIEW_REFERENCE_LIMIT')
        panel=Image.new('RGB',(768*min(3,len(imgs)),800*((len(imgs)+2)//3)),(20,20,20))
        draw=ImageDraw.Draw(panel)
        for i,(label,src) in enumerate(imgs):
            x=(i%3)*768;y=(i//3)*800
            with Image.open(src) as im:panel.paste(ImageOps.pad(im.convert('RGB'),(768,768),color=(20,20,20)),(x,y+32))
            draw.text((x+12,y+8),label,fill='white')
        b=io.BytesIO();panel.save(b,format='PNG');raw=b.getvalue()
        attachment=root/'comparison.png'
        if attachment.is_symlink():raise RouteError('UFS_MASTER_REVIEW_PATH')
        if attachment.exists() and attachment.read_bytes()!=raw:raise RouteError('UFS_MASTER_REVIEW_COMPARISON_CHANGED')
        if not attachment.exists():link.atomic(attachment,raw)
    prompt=('Review actual attached image or labeled comparison. First panel is CANDIDATE; '
            'other panels are locked references, if present. Evaluate usefulness as the named Master or sheet, '
            'identity, wardrobe, landmarks, composition and required view variety. Do not invent unseen detail. '
            'Return JSON only: candidate_sha256 (echo supplied candidate ID), decision USE, REPAIR or UNCERTAIN, '
            'reason. USE only if suitable for its actual role; REPAIR for concrete significant defect; UNCERTAIN '
            'if evidence insufficient. Do not claim human approval.\n'+json.dumps(ctx,sort_keys=True,ensure_ascii=False,separators=(',',':')))
    if slot['owner_type']=='prop':prompt='For a physical prop, evaluate exact authored shape, materials, color, markings and clean reference composition, not a character sheet. '+prompt
    if slot['owner_type']=='keyframe':
        prompt=('Review the actual CANDIDATE keyframe against the numbered locked parent images. The reference_labels JSON is ordered by parent slot ID, matching numbered panels. Verify prop identity, visible state, placement, hand contact and continuity at the specified frame_endpoint. Offscreen or consumed props must not be forced into view; use the authored state and camera framing. Do not require a character sheet, neutral prop background or duplicated reference panels in the cinematic candidate. USE only if the visible scene is faithful; REPAIR for significant visible mismatch; UNCERTAIN when evidence is insufficient. '+prompt)
    if path.suffix.lower()=='.webp' and attachment==path:
        # HF15 gateway supports PNG, not WEBP. Deterministically convert.
        from PIL import Image
        import io
        with Image.open(path) as im:
            b=io.BytesIO();im.convert('RGB').save(b,format='PNG')
        attachment=root/'candidate.png';raw=b.getvalue()
        if attachment.is_symlink() or (attachment.exists() and attachment.read_bytes()!=raw):
            raise RouteError('UFS_MASTER_REVIEW_CONVERSION_CHANGED')
        if not attachment.exists():link.atomic(attachment,raw)
    attached_sha=attachment_digest(path,root,parents)
    if file_sha256(path)!=asset['sha256']:raise RouteError('UFS_MASTER_REVIEW_CHANGED')
    from .cp07_ufs_setup import cache_path
    from .cp07_studio_candidate import read_owner
    prompt_record=root/'prompt_binding.json'
    if prompt_record.exists():
        old=link.load(prompt_record)
        if (old.get('identity')!=identity or old.get('attachment_sha256')!=attached_sha or
            digest({k:v for k,v in old.items() if k!='sha256'})!=old.get('sha256')):
            raise RouteError('UFS_MASTER_REVIEW_PROMPT_CHANGED_NO_RESEND')
        prompt=old['prompt']
    elif cache_path(store.path.parent).is_file() and not any((root/'muse').glob('*.json')):
        from .cp07_ufs_prompt_engine import source_media_prompt
        prompt=source_media_prompt(store.path.parent,pid,read_owner(store.path.parent,pid),prompt,
                                    'MASTER_REVIEW',('masters','qc','continuity'),review=True)
        body={'identity':identity,'attachment_sha256':attached_sha,'prompt':prompt}
        link.save(prompt_record,dict(body,sha256=digest(body)))
    # Existing legacy job without a snapshot continues its exact original prompt.
    text,_=muse.run(str(attachment),prompt,'ANALYSIS',root/'muse')
    result=validate_report(parse_json(text),asset['sha256'])
    if file_sha256(path)!=asset['sha256'] or stop.is_set():raise RouteError('UFS_MASTER_REVIEW_CHANGED')
    if attachment_digest(path,root,parents)!=attached_sha:raise RouteError('UFS_MASTER_REVIEW_ATTACHMENT_CHANGED_NO_RESEND')
    for parent,old in parents.items():
        if native.resolve(store,pid,parent)['asset_id']!=old:raise RouteError('UFS_MASTER_REVIEW_PARENT_CHANGED')
    body={'schema':VERSION,'identity':identity,'report':result,'attachment_sha256':attached_sha,
          'human_approved':False}
    link.save(p,dict(body,sha256=digest(body)));return result
