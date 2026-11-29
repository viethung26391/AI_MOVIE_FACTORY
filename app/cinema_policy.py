"""HF05 optional production capability. Pure validation; no gateway calls."""
POLICY='GPT_SHEETS_V2'
ROLES={'character':('pro_character_turnaround','pro_character_expression'),'environment':('pro_environment_views','pro_environment_layout')}

def validate_sheets(plan,required=False):
    for typ,roles in ROLES.items():
        for owner in plan.get(typ+'s',[]):
            prompts=owner.get('professional_master_prompts')
            if prompts is None and not required:continue
            if not isinstance(prompts,dict) or set(prompts)!=set(roles):raise ValueError('Thiếu/sai GPT Master prompts: '+owner['key'])
            for role,spec in prompts.items():
                if not isinstance(spec,dict) or set(spec)-{'prompt','negative_prompt','aspect_ratio'}:raise ValueError('Sai cấu trúc GPT Master prompt: '+role)
                text=spec.get('prompt');neg=spec.get('negative_prompt','')
                if not isinstance(text,str) or not 1<=len(text.strip())<=5000 or not isinstance(neg,str) or len(neg)>1000:raise ValueError('Prompt Master thiếu/quá dài: '+role)
                if spec.get('aspect_ratio','16:9') not in ('16:9','9:16','1:1'):raise ValueError('Sai tỷ lệ Master: '+role)

def qc_decision(report,flags):
    """ASR uncertainty is not a demonstrated content failure."""
    if report.get('asr_uncertain') or 'LANGUAGE_UNCERTAIN_OR_WRONG' in flags:
        return 'REVIEW'
    if flags and set(flags)<= {'SHORT_SPEECH_ESTIMATE'}:
        # Ratio on source duration is not a creative acceptance gate.
        # Only an explicit reliable exact ASR match can clear this timing-only warning.
        if report.get('text_similarity')==1.0 and report.get('asr_uncertain') is False and report.get('expected') and report.get('observed'):
            return 'TECHNICAL_PASS'
        return 'REVIEW'
    if flags:return 'CONTENT_FAIL'
    return 'TECHNICAL_PASS'

def trim_window(duration, intervals, proposed_in, proposed_out, guard=.12):
    """Conservative protection for an explicitly proposed trim; not visual QC."""
    import math
    vals=[duration,proposed_in,proposed_out,guard]
    if not all(isinstance(v,(float,int)) and math.isfinite(v) for v in vals) or not 0<=proposed_in<proposed_out<=duration or guard<0:raise ValueError('Điểm cắt không hợp lệ')
    for a,b in intervals:
        if not 0<=a<b<=duration:raise ValueError('Timing thoại chưa hợp lệ')
        if proposed_in>max(0,a-guard) or proposed_out<min(duration,b+guard):raise ValueError('Điểm cắt chạm vùng thoại cần bảo vệ')
    return proposed_in,proposed_out
