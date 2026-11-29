"""Offline demo from a real V7 request, never generates media."""
from pathlib import Path
import sys,json,zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from examples.create_demo_native_package import demo_plan,write_package

def demo_r7(task):
    p,docs=demo_plan(task['project_id'],task['request_id'],task['base_revision']);pol=task['dialogue_policy'];lang=pol['language'];p['workflow_version']='7.0';p['dialogue_policy']=pol
    p['dialogue_review']={'story_function':'Reveal the impossible clock; create a decision for Mai.','character_voice':'Curious, hesitant watchmaker.','naturalness':'Short spoken thought, no exposition.','audience_hook':'A familiar object behaves impossibly.','revision_notes':'One speaker, simultaneous action and speech.','coverage_exception':'Offline single-shot contract illustration, not a full film.'}
    if lang!='none' and pol['mode']!='silent':
        text='Khoan đã. Mình vừa sửa nó xong mà. Sao kim đồng hồ lại chạy ngược thế này? Lạ thật đấy!' if lang=='vi-VN' else "Wait. I just fixed this thing. Why are the hands going backward? Something is wrong."
        p['characters'][0]['voice_profile']={'language':lang,'accent':'Miền Nam' if lang=='vi-VN' else 'General American','tone':'warm, surprised','pace':'natural','personality':'curious and practical'}
        p['scenes'][0]['dialogues']=[{'dialogue_id':'D001','speaker_key':'mai','text':text,'language':lang,'subtitle_vi':'Khoan đã. Sao kim đồng hồ lại chạy ngược?','subtitle_en':'Wait. Why are the hands going backward?','shot_start_ms':500,'shot_end_ms':7500,'units_per_second':3.5 if lang=='vi-VN' else 2.5,'pause_ms':250,'delivery':'Soft disbelief; speaks while looking at watch.'}]
        p['shots'][0]['audio']['dialogue_ids']=['D001'];p['shots'][0]['prompt']='8-second cinematic medium close-up. Mai holds the watch; her eyes widen while speaking. Start speech at 0.5s, finish at 7.5s. Exact '+lang+' spoken line: '+json.dumps(text,ensure_ascii=False)+'. Clear speech; no extra dialogue.'
    from examples.hf09_demo_metadata import add_demo_metadata
    add_demo_metadata(p,task)
    return p,docs
if __name__=='__main__':
    if len(sys.argv)!=3:raise SystemExit('python examples/create_demo_r7_package.py REQUEST.zip RESULT.zip')
    with zipfile.ZipFile(sys.argv[1]) as z:t=json.loads(z.read('task.json'))
    if t.get('workflow_version')!='7.0':raise SystemExit('Cần REQUEST V7')
    p,d=demo_r7(t);write_package(sys.argv[2],p,d)
