"""OFFLINE ONLY: generate *synthetic test images* for a matching R5 REQUEST.ZIP.

Images are intentionally marked DEMO, not professional Character/Environment art.
This file is only a developer/Windows acceptance fixture, NOT the creative workflow.
Run: python examples/create_demo_production_zip.py REQUEST.zip OUTPUT.zip
"""
from __future__ import annotations
from pathlib import Path
import hashlib
import json
import sys
import tempfile
import zipfile
from PIL import Image, ImageDraw
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.production import package_zip,inspect_production_zip


def make(source,output):
    source=Path(source);output=Path(output)
    with zipfile.ZipFile(source) as z:
        task=json.loads(z.read('task.json'))
        proj=json.loads(z.read('context/project.json'))
    if task['task_type']!='PRODUCTION_PACKAGE':
        raise ValueError('Phải xuất REQUEST loại PRODUCTION_PACKAGE từ R5')
    with tempfile.TemporaryDirectory(prefix='hungpv_r5_demo_') as d:
        d=Path(d)
        def image(title,color,index):
            filename=d/f'image_{index}.png'
            img=Image.new('RGB',(720,480),color)
            draw=ImageDraw.Draw(img)
            draw.text((35,35),'HUNGPV — OFFLINE DEMO ONLY',fill='#ffffff')
            draw.text((35,100),title,fill='#ffffff')
            draw.text((35,170),'Not a Muse/ChatGPT image asset',fill='#ffffff')
            img.save(filename)
            return filename
        imgfiles={'assets/CHAR_DEMO/portrait.png':image('CHARACTER_PLACEHOLDER','#134055',1),
                  'assets/ENV_DEMO/wide.png':image('LOCATION_PLACEHOLDER','#405522',2),
                  'assets/SC_DEMO/storyboard.png':image('STORYBOARD_PLACEHOLDER','#553322',3)}
        def asset(k,typ,owner,role,name):
            return {'asset_key':k,'owner_type':typ,'owner_key':owner,'role':role,
                    'path':name,'sha256':hashlib.sha256(imgfiles[name].read_bytes()).hexdigest()}
        result={k:task[k] for k in ('project_id','request_id','base_revision','task_type')}
        result.update({
            'production_readiness':'READY_FOR_REVIEW','missing_assets':[],
            'characters':[{'key':'demo_char','name':'[DEMO] Nhân vật thử','description':'Hình placeholder không dùng để làm phim'}],
            'environments':[{'key':'demo_env','name':'[DEMO] Bối cảnh thử','description':'Hình placeholder không dùng để làm phim'}],
            'scenes':[{'key':'demo_scene','episode_id':'S01E01','title':'[DEMO] Scene thử dữ liệu',
                       'script':'Chỉ dùng kiểm tra import/gate, không phải biên kịch thực.',
                       'estimated_seconds':8,'character_keys':['demo_char'],'environment_key':'demo_env',
                       'dialogues':[{'speaker_key':'demo_char','text':'This is an offline test','language':proj.get('language','vi-VN')}]}],
            'shots':[{'key':'demo_shot','scene_key':'demo_scene','prompt':'OFFLINE DEMO ONLY. Do not send this shot to Muse.',
                      'estimated_seconds':8,'character_keys':['demo_char'],'environment_key':'demo_env',
                      'reference_asset_keys':['a_char','a_env','a_board'],
                      'camera':'Static','action':'Demonstration fixture','lighting':'Basic','audio':'No real sound'}],
            'assets':[asset('a_char','character','demo_char','portrait','assets/CHAR_DEMO/portrait.png'),
                      asset('a_env','environment','demo_env','wide','assets/ENV_DEMO/wide.png'),
                      asset('a_board','storyboard','demo_scene','storyboard','assets/SC_DEMO/storyboard.png')]
        })
        docs={
           'script/story_bible.md':'# DEMO ONLY\nNot a real story Bible. Only tests import and review.\n',
           'script/screenplay.md':'# DEMO ONLY\nNot a real screenplay. Do not send to Muse.\n',
           'script/continuity.md':'# DEMO ONLY\nNo legitimate continuity data. This is placeholder.\n',
           'script/audio_plan.md':'# DEMO ONLY\nNo legitimate audio production plan.\n',
           'qc/checklist.json':{'checks':[{'item':'offline demo placeholder','passed':None}]},
           'skills/skill_report.json':{'skills':[],'note':'OFFLINE DEMO ONLY; no skills were invoked'}
        }
        metadata={k:task[k] for k in ('project_id','request_id','base_revision','task_type')}
        metadata['package_type']='PRODUCTION_PACKAGE'
        package_zip(output,metadata,{'result.json':result,**docs,**imgfiles})
        inspect_production_zip(output)
        print('OFFLINE DEMO CREATED (not film assets):',output)

if __name__=='__main__':
    if len(sys.argv)!=3:raise SystemExit('python examples/create_demo_production_zip.py INPUT_REQUEST.zip OUTPUT.zip')
    make(sys.argv[1],sys.argv[2])
