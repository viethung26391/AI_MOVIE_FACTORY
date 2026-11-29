"""Synthetic offline example metadata; NOT a runtime prompt generator or real GPT output."""
from copy import deepcopy

SHEET_POLICY = 'GPT_SHEETS_V2'
VOICE_POLICY = 'CHARACTER_DESIGN_PLAN_V1'
MAI_SHEETS = {
    'pro_character_turnaround': {
        'prompt': 'Reference sheet for Mai, the same Vietnamese watchmaker aged 28 in the supplied anchor: short black bob and brown work jacket. Exactly five full-body views: front, left, right, rear, three-quarter; identical proportions, clothing, hair and face. Plain neutral backdrop, soft even light, no labels.',
        'negative_prompt': 'changed costume, cropped feet, extra people, duplicate views, text', 'aspect_ratio': '16:9'},
    'pro_character_expression': {
        'prompt': 'Six distinct close-up portraits of the same Mai from the anchor, with identical short black bob, face and brown work jacket. Neutral, delighted, sad, angry, afraid and surprised, evenly spaced with consistent light and no labels.',
        'negative_prompt': 'identity drift, mixed hair, duplicated expressions, extra faces, text', 'aspect_ratio': '16:9'},
}
SHOP_SHEETS = {
    'pro_environment_views': {
        'prompt': 'Four separate reference views of the exact small watch repair shop in the anchor: establishing, reverse, left oblique and right oblique. Preserve the wooden bench, window, clock shelves and spatial relationships. Infer unseen surfaces conservatively, warm window light, no people or labels.',
        'negative_prompt': 'new doors, moving bench, mirrored layout, changed light, text', 'aspect_ratio': '16:9'},
    'pro_environment_layout': {
        'prompt': 'One overhead isometric reference of the same small watch repair shop, keeping the wooden bench, window and fixed clock shelves in the same relative positions, proportions and orientation. Clean readable geometry with no invented entrance, no characters or text.',
        'negative_prompt': 'changed architecture, floating props, additional rooms, text', 'aspect_ratio': '16:9'},
}

def add_demo_metadata(plan, task):
    """Only called by the offline Mai/shop demo; respect capabilities on original REQUEST."""
    if task.get('professional_master_policy') == SHEET_POLICY:
        for c in plan['characters']:
            if c['key'] != 'mai':
                raise ValueError('Unsupported offline character fixture')
            c['professional_master_prompts'] = deepcopy(MAI_SHEETS)
        for e in plan['environments']:
            if e['key'] != 'shop':
                raise ValueError('Unsupported offline environment fixture')
            e['professional_master_prompts'] = deepcopy(SHOP_SHEETS)
    if task.get('character_design_policy') == VOICE_POLICY:
        speakers = {d['speaker_key'] for s in plan['scenes'] for d in s.get('dialogues', [])}
        prefs = {r['name'].strip().casefold(): r for r in task.get('character_design_preferences', [])}
        for c in plan['characters']:
            if c['key'] not in speakers or c.get('existing_id'):
                continue
            pref = prefs.get(c['name'].strip().casefold(), {})
            hz = pref.get('f0_hz')
            if hz is None:
                hz = 200
            if type(hz) is not int or not 40 <= hz <= 600:
                raise ValueError('Invalid synthetic demo F0')
            c['voice_profile'].update(f0_target_hz=hz, f0_range_hz=[max(40, hz-25), min(1000, hz+35)])
    return plan
