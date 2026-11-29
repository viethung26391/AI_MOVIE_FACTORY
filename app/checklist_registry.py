"""Stable human-readable 109-item control catalog. Unimplemented checks stay NOT_VERIFIED."""
GROUPS={
'A':['SHA-256','Manifest','Schema','Runtime workflow','Project ID','Request ID','Base revision','Duplicate import','Required documents','Executable/unsafe files','Muse-only media','Locked data'],
'B':['Theme','Genre','Visual style','Aspect','Target duration','Episodes/seasons','Dialogue language','Dialogue mode','Subtitle requirements','Audience','Special requirements','Overall direction'],
'C':['Hook','Character goal','Conflict','Development','Climax','Ending','Contradictions','Repetition','Unnecessary scenes','Pacing','Emotion','Retention','Series consistency','Story Bible','Muse feasibility'],
'D':['Language','Speaker','Mode','Speech ratio','Actual word estimate','Fit shot duration','Overlap','Dialogue ID','Missing dialogue','Verbatim prompt','Voice Bible','Intonation','Emotion','Natural dialogue','Story purpose','Character voice','Locked voice description','Subtitle meaning','No fake ASR','No fake timing'],
'E':['Character Master','Environment Master','Reuse','Existing ID','Existing SHA','Protect approved','References present','Character reference','Environment reference','Reference cap','First keyframe','Image prompt length','Dependencies','No cycles','No fake Master','No pro_* supplied','Outfits','Props','Product','State consistency'],
'F':['Episode/Scene order','Shot order','No missing Shot','Supported duration','Scene duration sum','Storyboard','Keyframe','Camera','Motion','Lighting','Audio','Continuity in','Continuity out','Continuity mismatch','Costume continuity','Prop location','Dialogue axis','Camera choices','Muse-compatible prompt','Editing plan'],
'G':['Skill names','Repository','Commit','Read files','Applied technique','Scene/Shot evidence','Muse fit','Unavailable sources','No fake read','Muse only']}
CATALOG={f'{prefix}{i:02d}':label for prefix,labels in GROUPS.items() for i,label in enumerate(labels,1)}

def summarize(rows,outcome):
    # PASS for grouped evidence only when every recorded instance passed. No evidence => NOT_VERIFIED.
    mapping={'F_camera':'F08','F_action':'F09','F_lighting':'F10','F_audio':'F11','F_continuity_in':'F12','F_continuity_out':'F13','D_POLICY':'D03'}
    result=[]
    for code,label in CATALOG.items():
        matches=[r for r in rows if mapping.get(r['code'],r['code'])==code]
        if any(r['status']=='FAIL' for r in matches):status='FAIL'
        elif matches and all(r['status']=='PASS' for r in matches):status='PASS'
        else:status='NOT_VERIFIED'
        result.append({'code':code,'label':label,'status':status,'evidence':matches})
    return result
