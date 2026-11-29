"""OFFLINE TEST ONLY: create a matching RESULT.ZIP for an exported REQUEST.ZIP.
Usage: python examples/make_demo_result.py REQUEST.zip OUTPUT_RESULT.zip
"""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.contracts import load_zip,get_json
from app.bridge import create_result_zip

def make(src,target):
    manifest,files=load_zip(Path(src),'REQUEST')
    task=get_json(files,'task.json')
    p=get_json(files,'context/project.json')
    # This mock is deliberately not a real AI: it tests ZIP, DB, gates.
    result={k:task[k] for k in ('project_id','request_id','base_revision','task_type')}
    result.update({
       'characters':[{'key':'child','name':'Nhân vật 5 tuổi','description':'Nhân vật minh họa, phải chọn Master thật.'},
                     {'key':'dog','name':'Chú chó thông minh','description':'Nhân vật minh họa, cần Master thật.'}],
       'environments':[{'key':'home','name':'Sân nhà','description':'Bối cảnh sáng, kiến trúc nhất quán.'}],
       'scenes':[{'key':'scene_one','episode_id':'S01E01','title':'Cuộc gặp gỡ','script':'Chú chó chạy đến bên cậu bé. Cậu bé hỏi chú chó về chiếc hộp bí mật.',
                 'estimated_seconds':20,'character_keys':['child','dog'],'environment_key':'home',
                 'dialogues':[{'speaker_key':'child','text':'Cậu tìm được gì vậy?','language':p['language'],
                               'subtitle_vi':'Cậu tìm được gì vậy?','subtitle_en':'What did you find?'}]}],
       'shots':[{'key':'shot_one','scene_key':'scene_one','prompt':'Vertical 9:16 cinema animation. Wide shot of boy and dog in front of the house. Slow dolly in, natural actions, smooth continuity. image_1 is the boy, image_2 is the dog, image_3 is the yard reference.',
                'estimated_seconds':10,'character_keys':['child','dog'],'environment_key':'home'},
                {'key':'shot_two','scene_key':'scene_one','prompt':'Vertical 9:16 cinematic close-up. Child looks toward the dog with curiosity. Use the approved character references image_1 and image_2. Slow camera, natural body movement.',
                'estimated_seconds':10,'character_keys':['child','dog'],'environment_key':'home'}]
    })
    create_result_zip(Path(target),result,preview='DEMO OFFLINE — không phải nội dung AI thật, không có video hoặc Master được duyệt.')
    print('Created:',target)

if __name__=='__main__':
    if len(sys.argv)!=3:raise SystemExit('Usage: python examples/make_demo_result.py REQUEST.zip RESULT.zip')
    make(sys.argv[1],sys.argv[2])
