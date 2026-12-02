"""Lossless CP07 draft shape adaptation after verified receipt retrieval.
Never change raw router evidence, scene IDs, priorities or creative content.
Only structured JSON values in fields whose native contract requires text
are eligible. Missing fields, primitive values, empty structures and invalid
identities remain errors.
"""
import json
from copy import deepcopy
from pathlib import Path

def normalize(value):
    if not isinstance(value,dict):return value,[]
    result=deepcopy(value)
    changes=[]
    def convert(obj,key,path):
        v=obj.get(key)
        if isinstance(v,(dict,list)) and v:
            # Preserve every key, list item, Unicode character and number.
            obj[key]=json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
            changes.append(path)
    overview=result.get('overview')
    if isinstance(overview,dict):
        for key in ('story','world','characters','environments','props','voices','sound'):
            convert(overview,key,'overview.'+key)
    scenes=result.get('scenes')
    if isinstance(scenes,list):
        for i,scene in enumerate(scenes):
            if isinstance(scene,dict):
                for key in ('script','continuity'):
                    convert(scene,key,'scenes.'+str(i)+'.'+key)
    return result,changes

def prepare(folder,value):
    from . import hf16_collaboration as legacy, gpt_gateway_link as link
    from .cp07_unified_router import digest,RouteError
    normalized,changes=normalize(value)
    normalized=legacy.validate_draft(normalized)
    marker=Path(folder)/'ufs_draft_normalization.json'
    if marker.is_symlink():raise RouteError('UFS_DRAFT_NORMALIZATION_LINK')
    if changes:
        body={'schema':'UFS_DRAFT_NORMALIZATION_V1','raw_sha256':digest(value),
              'normalized_sha256':digest(normalized),'converted_fields':changes,
              'normalized_draft':normalized}
        evidence=dict(body,sha256=digest(body))
        if marker.exists():
            if link.load(marker)!=evidence:raise RouteError('UFS_DRAFT_NORMALIZATION_CHANGED_NO_RESEND')
        else:link.save(marker,evidence)
    elif marker.exists():raise RouteError('UFS_DRAFT_NORMALIZATION_UNEXPECTED')
    return normalized
