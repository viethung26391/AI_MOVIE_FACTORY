"""Real local FFmpeg music mix with fake text and Muse media endpoints."""
import json,shutil,subprocess
from pathlib import Path
import pytest
from app import hf15_auto as post
from app.media import file_sha256
from app.cp07_postproduction_bridge import PostEndpoint
from app.cp07_unified_router import TextEndpoint,RouteError

@pytest.fixture
def picture(tmp_path):
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        pytest.skip('FFmpeg required')
    video=tmp_path/'picture.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','color=c=blue:s=96x160:r=25',
                    '-f','lavfi','-i','sine=frequency=155:sample_rate=48000','-t','2',
                    '-c:v','libx264','-threads','1','-c:a','aac',str(video)],check=True,timeout=30)
    rec={'picture':str(video),'sha256':file_sha256(video),'duration_ms':2000,'plan':{'clips':[]}}
    root=tmp_path/'hf16'/'P'/'post_pilot'/rec['sha256']
    return rec,root

class Media:
    def __init__(self,fail=False):self.calls=[];self.fail=fail
    def check(self):pass
    def run(self,path,prompt,mode,folder):
        self.calls.append((path,prompt,mode))
        if self.fail:raise TimeoutError()
        wav=Path(folder)/'fixture.wav'
        subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','sine=frequency=440:sample_rate=48000',
                        '-t','2',str(wav)],check=True,timeout=30)
        cue={'duration_ms':2000,'cues':[{'start_ms':0,'end_ms':2000}]}
        return json.dumps(cue),[{'path':str(wav),'name':wav.name,'mime':'audio/wav','sha256':file_sha256(wav)}]

def endpoint(home,calls,provider='MUSE',permission=True,fail=False):
    def invoke(task,ctx,instruction):
        calls.append((task,ctx,instruction))
        if fail:raise TimeoutError()
        return {'gain':.15} if task=='MIX_GAIN' else {'mood':'quiet instrumental'}
    return PostEndpoint(home,'P',{provider:TextEndpoint(provider,'T1','fake',lambda:True,invoke)},
                        mode='MUSE ONLY' if provider=='MUSE' else provider+' + MUSE',internal_preview=permission)

@pytest.mark.parametrize('provider',['GPT','CLAUDE','GEMINI','MUSE'])
def test_real_mix_and_cache(tmp_path,picture,provider):
    rec,root=picture;calls=[];media=Media()
    client=endpoint(tmp_path,calls,provider)
    result,entry=post.mix_auto(rec,media,client,root)
    assert result['status']=='DRAFT_AUDIO_REVIEW_REQUIRED' and entry['rights_scope']=='INTERNAL_PREVIEW_ONLY'
    assert result['picture_sha256']==rec['sha256']==file_sha256(rec['picture'])
    assert Path(result['path']).is_file() and post.frame_count(result['path'])==post.frame_count(rec['picture'])
    assert [t for t,_,_ in calls]==['MUSIC_SPOTTING','MIX_GAIN']
    assert len(media.calls)==1 and media.calls[0][0]==rec['picture'] and media.calls[0][2]=='MUSIC'
    assert post.mix_auto(rec,media,client,root)==(result,entry)
    assert len(calls)==2 and len(media.calls)==1

def test_missing_permission_no_send(tmp_path,picture):
    rec,root=picture;calls=[];media=Media()
    with pytest.raises(ValueError,match='INTERNAL_PREVIEW_PERMISSION'):
        post.mix_auto(rec,media,endpoint(tmp_path,calls,permission=False),root)
    assert not calls and not media.calls

def test_unknown_media_no_resend_or_legacy(tmp_path,picture):
    rec,root=picture;calls=[];media=Media(True);client=endpoint(tmp_path,calls)
    with pytest.raises(TimeoutError):post.music_auto(rec,media,client,root)
    with pytest.raises(RouteError,match='NO_RESEND'):post.music_auto(rec,media,client,root)
    with pytest.raises(RouteError,match='NO_LEGACY_SEND'):post.music_auto(rec,media,object(),root)
    assert len(calls)==len(media.calls)==1

def test_changed_audio_no_resend(tmp_path,picture):
    rec,root=picture;calls=[];media=Media();client=endpoint(tmp_path,calls)
    chosen,cue=post.music_auto(rec,media,client,root)
    Path(chosen['path']).write_bytes(b'tampered')
    with pytest.raises(RouteError,match='ARTIFACT_HASH_NO_RESEND'):post.music_auto(rec,media,client,root)
    assert len(calls)==len(media.calls)==1

def test_unknown_text_never_sends_media(tmp_path,picture):
    rec,root=picture;calls=[];media=Media()
    with pytest.raises(TimeoutError):post.music_auto(rec,media,endpoint(tmp_path,calls,fail=True),root)
    with pytest.raises(RouteError,match='NO_RESEND'):post.music_auto(rec,media,endpoint(tmp_path,calls),root)
    assert len(calls)==1 and not media.calls
