"""Genre-aware craft routing. Advisory only, not creative validation or provider capability.
Explicit genre selection is stored in the existing project idea as a separate labelled line.
No schema migration, no network calls, no external agent-to-agent channel.
"""
import re, sqlite3, unicodedata
from contextlib import closing
from pathlib import Path

DRAMA='zenstory-ai/drama-skills'; DIRECTOR='wuwangzhang1216/DirectorSKILL'; CREW='LuoJiangYong/muse-video-skill'; FILM='dunkeyyfong/ai-film-director'; COMIC='djyy1031/ai-comic-drama-director-skills'; ANIM='sonlovinbot-team/Muse-animated-short-film'; SHORT='toosielu/muse-idea-to-short'; MASTER='corporealinc/muse-video-master-skill'; PROMPT='masonmosen/muse-video-prompt-skill'; AUDIO='svenkatreddy/universal-video-skills'; CAMERA='dichenxiang/muse-video-prompt'
# label, detection phrases, craft retrieval terms, advisory priorities, screenplay source priors
PROFILES={
 'DRAMA':('Drama / tình cảm / gia đình','drama|tình cảm|gia đình|trả thù|tổng tài|romance|melodrama|revenge|family drama|romantic','conflict subtext reversal emotional stakes character arc dialogue relationship','Character wants, credible obstacles, emotionally motivated dialogue and reversals; earn the payoff.',(DRAMA,DIRECTOR,CREW)),
 'PERIOD_FANTASY':('Xuyên không / cổ trang / huyền huyễn','xuyên không|cổ trang|huyền huyễn|tu tiên|kiếm hiệp|time travel|transmigration|historical fantasy|wuxia|xianxia|isekai','world rules period wardrobe cultural setting time travel identity fish out of water reveal conflict','Establish the world and time-travel rules, character knowledge and consequences; preserve wardrobe and spatial continuity, avoid unsupported historical claims.',(DRAMA,CREW,FILM,DIRECTOR)),
 'COMEDY':('Hài hước / châm biếm','hài hước|hài kịch|châm biếm|comedy|satire|sitcom|humor|humour','comedy timing banter reaction irony setup payoff contrast visual gag','Use character-specific humor, setup/payoff, reaction beats and readable visual comedy, not forced jokes or dialogue quotas.',(DRAMA,DIRECTOR,MASTER)),
 'MYSTERY':('Trinh thám / bí ẩn / thriller','trinh thám|bí ẩn|điều tra|detective|mystery|thriller|noir|suspense','clue suspense misdirection reveal investigation evidence causal inference tension','Make clues, competing hypotheses and earned reveals legible; preserve information continuity and suspense.',(DIRECTOR,DRAMA,CREW)),
 'ACTION':('Hành động / phiêu lưu','hành động|phiêu lưu|chiến đấu|action|adventure|chase|combat','action geography blocking movement motivated cuts screen direction stakes reaction','Prioritize readable action geography, motivation, cause and effect, and coverage; dialogue only where it helps.',(DIRECTOR,CREW,FILM)),
 'HORROR':('Kinh dị / siêu nhiên','kinh dị|siêu nhiên|ma quái|horror|supernatural|haunting','dread suspense atmosphere anticipation sound design negative space reveal','Build dread through pacing, offscreen space and sound; reveal with intent, avoid gratuitous detail.',(DIRECTOR,CREW,AUDIO)),
 'SCIFI':('Khoa học viễn tưởng / fantasy','khoa học viễn tưởng|viễn tưởng|sci-fi|science fiction|cyberpunk|fantasy|dystopia','science fiction worldbuilding production design visual motifs futuristic technology character stakes','Make speculative rules coherent and visible; distinguish fiction from factual claims; design repeatable assets.',(CREW,FILM,DIRECTOR)),
 'EDUCATIONAL':('Khoa học / giáo dục / tài liệu','giáo dục|khoa học|y khoa|y học|kiến thức|tài liệu|educational|science explainer|medical|documentary|evidence-based|common cold|rhinovirus','visual explanation evidence scope analogy audience understanding clear narration information hierarchy','Use storytelling to support understanding; preserve evidence scope, verify factual claims separately, distinguish illustration from real footage.',(DIRECTOR,CREW,ANIM)),
 'ADVERTISING':('Quảng cáo / giới thiệu sản phẩm / AFF','quảng cáo|giới thiệu sản phẩm|affiliate|tvc|product demo|commercial|advertising|brand film|ugc','product hero benefit demonstration visual proof call to action macro lighting brand','Focus on truthful product claims, identity, visual demonstration, audience benefit and motivated call to action.',(CREW,MASTER,DIRECTOR)),
 'MUSIC':('MV / phim âm nhạc','music video|phim âm nhạc|mv ca nhạc|music clip|âm nhạc','music rhythm motif visual rhythm performance edit sync sound design','Shape image and edit around music, motif and emotion; preserve rights and sync; avoid forced dialogue.',(CREW,AUDIO,DIRECTOR)),
 'GENERAL':('Điện ảnh tổng hợp / tự do','','storytelling character motivation conflict visual narrative cinematic pacing','Select craft based on the actual story and audience; no required genre formula.',(DIRECTOR,CREW,FILM)),
}
MARKER='FILM_GENRE_PROFILE: '
# Match phrases with word boundaries to avoid false substring matches.
def fold(s):
    return ''.join(c for c in unicodedata.normalize('NFKD',str(s).casefold().replace('đ','d')) if not unicodedata.combining(c))
def hit(text,phrase):
    return bool(re.search(r'(?<![\w])'+re.escape(fold(phrase))+r'(?![\w])',text))
def choices():return [('Tự động theo ý tưởng','AUTO')]+[(p[0],k) for k,p in PROFILES.items()]
def annotate(idea,code):
    if code=='AUTO':return idea
    if code not in PROFILES:raise ValueError('Unknown genre profile')
    return idea.rstrip()+'\n\n'+MARKER+code+' — '+PROFILES[code][0]

def context_project(context):
    # Only project metadata, not arbitrary evidence / dialogue / external skill text.
    if not isinstance(context,dict):return {}
    if isinstance(context.get('idea'),str) or isinstance(context.get('title'),str) and 'style' in context:return context
    for key in ('project','task_context','snapshot','context'):
        p=context_project(context.get(key))
        if p:return p
    return {}

def project_from_db(home,pid):
    if not home or not isinstance(pid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',pid):return {}
    path=Path(home)/'studio.db'
    if not path.is_file():return {}
    try:
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=2)) as con:
            con.row_factory=sqlite3.Row
            row=con.execute('SELECT id,title,idea,style,mode FROM projects WHERE id=?',(pid,)).fetchone()
            return dict(row) if row else {}
    except sqlite3.Error:return {}

def profile(context=None,home=None,project_id=None):
    context=context or {};project=context_project(context) or project_from_db(home,project_id)
    title=str(project.get('title',''));idea=str(project.get('idea',''));style=str(project.get('style',''));mode=str(project.get('mode',''))
    # Preview without a project supports a plain idea/note. Do not infer from task instruction or evidence.
    if not project and isinstance(context,dict):idea=str(context.get('user_note',''))
    explicit=re.findall(r'(?m)^'+re.escape(MARKER)+r'([A-Z_]+)\s*(?:—[^\n]*)?$',idea)
    selected=explicit[-1] if explicit and explicit[-1] in PROFILES else None
    clean_idea=re.sub(r'(?m)^'+re.escape(MARKER)+r'.*$', '', idea)
    text=fold(title+' '+clean_idea+' '+style)
    scores={k:sum(1 for s in p[1].split('|') if s and hit(text,s)) for k,p in PROFILES.items() if p[1]}
    if scores.get('SCIFI') and scores.get('EDUCATIONAL')==1 and hit(text,'khoa học viễn tưởng') and not hit(text.replace(fold('khoa học viễn tưởng'),''),'khoa học'):scores['EDUCATIONAL']=0
    ranked=sorted((k for k,v in scores.items() if v),key=lambda k:(-scores[k],list(PROFILES).index(k)))
    primary=selected or (ranked[0] if ranked else 'GENERAL');secondary=[k for k in ranked if k!=primary][:2]
    # Animation, release format and narrative genre are different axes.
    animation=any(hit(fold(style+' '+idea),s) for s in ('animation','animated','hoạt hình','cartoon','2d animation','3d animation','anime','comic'))
    vertical=mode in ('ANIMATED_REELS','VERTICAL_MINI_SERIES','MOVIE_TO_REELS') or any(hit(text,s) for s in ('reels','tiktok','shorts','9:16'))
    serial=mode in ('TV_SERIES','VERTICAL_MINI_SERIES') or any(hit(text,s) for s in ('nhiều tập','series','serial','episodic'))
    all_profiles=[primary]+secondary;terms=' '.join(PROFILES[k][2] for k in all_profiles);sources=list(dict.fromkeys(s for k in all_profiles for s in PROFILES[k][4]))
    if animation:terms+=' animated acting character design storyboard';sources+= [ANIM,COMIC]
    if vertical:terms+=' opening hook retention vertical short-form';sources += [MASTER,SHORT]
    if serial:terms+=' episodic continuity story bible character arc';sources += [DRAMA,FILM]
    return {'schema':'HF16_GENRE_PROFILE_V1','primary':primary,'label':PROFILES[primary][0],'secondary':secondary,'selection':'USER_SELECTED' if selected else 'AUTO_SUGGESTION','matched_terms':scores,'format':{'animation':animation,'vertical_short':vertical,'series':serial},'retrieval_terms':terms,'preferred_sources':list(dict.fromkeys(sources)),'craft_advice':[PROFILES[k][3] for k in all_profiles], 'policy':'Advisory genre routing only. GPT decides actual artistic approach; never impose dialogue density, shot count, fixed timing or unsupported Muse capabilities. Use only eligible cached sources with original provenance; repository names are soft priors, not proof. Do not execute external skill code. Tool is the sole intermediary: GPT and Muse must never communicate, call or exchange data directly.'}

# Technical craft tasks get specialist sources; genre only adjusts relevance, never changes the technical contract.
def preferred_for_task(task,p):
    if task in ('SCREENPLAY','SCREENPLAY_REVISION','SCRIPT_DOCTOR','SCRIPT_CRITIC','SHOT_BREAKDOWN'):
        return set(p['preferred_sources'])
    if task in ('SHOT_DIRECTION','DIRECTION_FIX','REVIEW_SHOT','REVIEW_SHOTS','REPAIR_SHOT','PICTURE_REVIEW','FINAL_REVIEW','REVIEW'):
        return {DIRECTOR,FILM,PROMPT,CAMERA,SHORT}|({ANIM,COMIC} if p['format']['animation'] else set())
    if task in ('MASTER_CHARACTER','MASTER_WORLD','MASTER_QC','KEYFRAME_QC','STORYBOARD'):
        return {DIRECTOR,FILM,CREW}|({ANIM,COMIC} if p['format']['animation'] else set())
    if task in ('EDIT_DECISION','MUSIC_SPOTTING','MIX_GAIN'):return {DIRECTOR,AUDIO,SHORT,CREW}
    return set()
