"""Gateway-free R8 render/recovery. Explicitly separates raw assembly from picture lock."""
from pathlib import Path
from . import r8_engine as eng, native, dialogue_r7
from .media import file_sha256


def ready(store,pid,ep=''):
    scenes=[s for s in store.scenes(pid) if not ep or s['episode_id']==ep]
    if not scenes:return False
    for sc in scenes:
        shots=store.shots(pid,sc['id'])
        if not store.gates(sc)['B'] or not shots:return False
        for sh in shots:
            if sh['status']!='QC_PASS' or not sh['media_path'] or not Path(sh['media_path']).is_file():return False
    return True


def assemble(store,home,pid,ep,model='',notify=None,stop=None):
    if not ready(store,pid,ep):raise ValueError('Cần đủ Shot QC và Gate B trước khi dựng cục bộ')
    e=eng.Engine(store,home,pid,ep,'export',None,model=model,notify=notify,stop=stop)
    from .asr_worker import ASRWorker
    e.asr_worker=ASRWorker()
    try:
        scenes=[s for s in store.scenes(pid) if not ep or s['episode_id']==ep]
        # Verify all sources before making any derivatives or modifying scene records.
        for sc in scenes:
            for sh in store.shots(pid,sc['id']):
                if dialogue_r7.unresolved(store,pid,sh['id']):raise ValueError('Shot còn job chưa rõ kết quả: '+sh['id'])
                if file_sha256(sh['media_path'])!=sh['media_hash']:raise ValueError('Nguồn đổi hash: '+sh['id'])
                native.shot_assets(store,pid,sh)
                from .hf16_shot_scope import verify_video_evidence
                verify_video_evidence(store,pid,sh)
        for sc in scenes:
            if e.check_stop():return {'status':'PAUSED','message':'Đã dừng an toàn'}
            shots=store.shots(pid,sc['id'])
            if not e.valid_scene(sc,shots):e.render_scene(sc,shots)
        warnings=[]
        for episode in dict.fromkeys(sc['episode_id'] for sc in scenes):
            if e.check_stop():return {'status':'PAUSED','message':'Đã dừng an toàn'}
            es=[s for s in store.scenes(pid) if s['episode_id']==episode]
            rec=eng.verify_film(store,home,pid,episode,allow_settings_change=True)
            if rec is None:e.render_episode(episode,es)
            else:
                setting=store.project(pid)['subtitles']
                if setting!=rec['subtitles_setting']:rec.update(subtitles_setting=setting,subtitles={},approved=False,burned_subtitles={})
                if rec.get('warnings') or setting!=eng.film_record(home,pid,episode).get('subtitles_setting'):e.repair_exports(episode,es,rec)
            rec=eng.film_record(home,pid,episode);warnings.extend(rec.get('warnings',[]))
        message='Đã dựng bản ghép nguồn cục bộ. Dùng Cinema Editor để cắt theo mục tiêu; chưa duyệt nghệ thuật.'
        result={'status':'BLOCKED' if warnings else 'COMPLETE','message':message,'warnings':warnings,'project_id':pid,'episode':ep,'mode':'film','errors':warnings}
        eng.atomic_json(eng.checkpoint(home,pid),result);return result
    finally:e.asr_worker.close()
