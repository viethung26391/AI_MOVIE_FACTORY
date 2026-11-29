"""Offline contract example: creates a DRAFT plan, never calls Muse."""
from pathlib import Path
import sys, json, zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.production import package_zip, REQUIRED_DOCS

def demo_plan(pid,rid,rev=0):
    character={'key':'mai','name':'Mai','description':'Nữ thợ sửa đồng hồ, 28 tuổi, tóc đen ngang cằm, áo khoác nâu','master_asset_key':'mai_master','voice_profile':{'language':'vi-VN','tone':'calm'}}
    environment={'key':'shop','name':'Tiệm đồng hồ','description':'Tiệm nhỏ, bàn gỗ, ánh sáng cửa sổ','master_asset_key':'shop_master'}
    scene={'key':'scene_one','episode_id':'S01E01','title':'Đồng hồ ngược','script':'Mai mở đồng hồ, kim chạy ngược, Mai ngạc nhiên.','estimated_seconds':8,'character_keys':['mai'],'environment_key':'shop','dialogues':[],'storyboard_asset_key':'board_one'}
    shot={'key':'shot_one','scene_key':'scene_one','prompt':'Realistic Vietnamese watchmaker Mai at wooden bench. Use first reference as opening composition, following images as identity and shop reference. Slow push-in, 0–3s opens watch, 3–6s hands turn backward, 6–8s her eyes widen. Soft window light, ticking then silence, no extra fingers or changing watch.','estimated_seconds':8,'character_keys':['mai'],'environment_key':'shop','reference_asset_keys':['frame_one','mai_master','shop_master'],'camera':{'shot_size':'medium close-up','movement':'slow push-in','lens_intent':'natural','focus':'watch and face'},'action':[{'start':0,'end':3,'description':'Open watch'},{'start':3,'end':6,'description':'Hands turn backward'},{'start':6,'end':8,'description':'Eyes widen'}],'lighting':'warm window light','audio':{'dialogue_ids':[],'ambience':'quiet shop','sfx':'ticking','music':'none','postproduction':'check timing'},'negative_prompt':'no distorted fingers','first_keyframe_asset_key':'frame_one','last_keyframe_asset_key':None,'continuity_in':'Mai holds closed watch','continuity_out':'Mai holds opened watch'}
    specs=[('mai_master','character','mai','master','Portrait of a Vietnamese watchmaker with short black bob, brown work jacket, realistic.',[]),('shop_master','environment','shop','master','Small old watch repair shop, wood bench, window light, consistent spatial layout.',[]),('board_one','storyboard','scene_one','storyboard','Single storyboard panel of Mai seated at watch repair bench, medium close-up, closed watch.', ['mai_master','shop_master']),('frame_one','keyframe','shot_one','first_keyframe','Photorealistic vertical frame of Mai at the same workbench holding a closed pocket watch in her right hand, soft warm window light. No grid or text.', ['mai_master','shop_master'])]
    slots=[]; jobs=[]
    for k,t,o,r,p,refs in specs:
        slots.append(dict(asset_key=k,owner_type=t,owner_key=o,role=r,source='MUSE_JOB'))
        jobs.append(dict(job_key='job_'+k,output_asset_key=k,owner_type=t,owner_key=o,role=r,prompt=p,negative_prompt='no text artifacts',aspect_ratio='9:16',candidate_count=1,reference_asset_keys=refs,depends_on_asset_keys=refs,required_locked_asset_keys=refs,review_required=True,generation_engine='MUSE',initial_state='WAITING_IMAGE'))
    plan=dict(schema_version='3.0',project_id=pid,request_id=rid,base_revision=rev,task_type='PRODUCTION_PACKAGE',production_readiness='READY_FOR_IMPORT',missing_requirements=[],characters=[character],environments=[environment],scenes=[scene],shots=[shot],assets=[],asset_slots=slots,subtitle_mode='NONE',assumptions=['Offline contract example, no Muse execution'])
    board={'scenes':[{'scene_key':'scene_one','storyboard_asset_key':'board_one','panels':[{'shot_key':'shot_one','composition':'medium close-up','blocking':'seated','screen_direction':'right hand foreground','action':'opens watch','entry_state':'closed watch','exit_state':'open watch','first_keyframe_asset_key':'frame_one','last_keyframe_asset_key':None}]}]}
    docs={f:'Offline example planning document, no media generated. '+f for f in REQUIRED_DOCS}
    docs.update({'result.json':plan,'production/image_jobs.json':{'jobs':jobs},'production/storyboard_plan.json':board,'qc/checklist.json':{'runtime':'NOT_RUN','shots':[{'shot_key':'shot_one','criteria':['identity','watch','motion','audio']}]},'skills/skill_report.json':{'skills':[],'limits':['Offline sample only'],'conflicts_resolved':[]}})
    return plan,docs

def write_package(path,plan,docs):
    meta={k:plan[k] for k in ('project_id','request_id','base_revision','task_type')};meta.update(package_type='PRODUCTION_PACKAGE',schema_version='3.0')
    return package_zip(path,meta,docs)

if __name__=='__main__':
    if len(sys.argv)!=3:raise SystemExit('Usage: python examples/create_demo_native_package.py REQUEST.zip OUTPUT.zip (test project only)')
    with zipfile.ZipFile(sys.argv[1]) as z:m=json.loads(z.read('manifest.json'))
    if m.get('schema_version')!='3.0':raise SystemExit('Need V6 request')
    plan,docs=demo_plan(m['project_id'],m['request_id'],m['base_revision']);write_package(sys.argv[2],plan,docs)
