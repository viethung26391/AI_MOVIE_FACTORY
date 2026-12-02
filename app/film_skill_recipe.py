"""UNIFIED FILM SKILL PRO: data-only intake of the reviewed research bundle.

This is an internal contract checkpoint, NOT a second production engine.
Never execute source documents or activate a draft. Bind and verify all stages
in the existing production pipeline before cutover. No DB/provider I/O here.
"""
import hashlib
import io
import json
import re
import stat
import zipfile
from copy import deepcopy

BUNDLE_SHA = '4f8293465895fb0dad04d1de4dee12040623ba98a1dbc7d9adf0b50c2600656d'
SOURCE = 'NGUON_GOC/AI_MOVIE_FACTORY_SKILL_HANDOFF.zip'
V2 = 'NGUON_GOC/FILM_SKILL_HANDOFF_5AI_V2_20261201.zip'
A_IDS = frozenset(('HH3D_US', 'LATMAT_VN', 'PHIMBO_VN', 'GENERAL_FILM'))
BUNDLE_FILES = frozenset(('00_DOC_TRUOC_VA_LENH_TRIEN_KHAI.md',
    '01_CHOT_KIEN_TRUC_VA_MASTER.md', '02_NGHIEM_THU_VA_CUTOVER.md',
    '03_VI_DU_PROMPT_THEO_CONG_DOAN.md', SOURCE, V2, 'SHA256SUMS.txt'))
V2_FILES = frozenset(('00_BAN_GIAO_TRIEN_KHAI.md', '01_RECIPE_DRAFTS.json',
    '02_SOURCE_CATALOG.json', '03_PROMPT_CONTRACTS.md', '04_5AI_ROUTING_ADDENDUM.md',
    'SHA256SUMS.txt'))
FIELD_TYPES = frozenset(('schedule', 'text', 'textarea', 'chon_nhanh', 'asset_refs',
    'existing_genre_registry', 'existing_ratio_selector', 'integer'))
STAGE_TYPES = frozenset(('text', 'image', 'video', 'review', 'local', 'mixed'))
STAGE_IDS = frozenset(('concept', 'bible', 'screenplay', 'script_review', 'masters',
    'shot_direction', 'keyframe', 'video', 'qc', 'edit', 'publishing', 'continuity'))
POLICIES = frozenset(('EXISTING_ROUTER_WITH_ZA01_ZA08_NO_NEW_AUTHORITY',
    'LOCAL_EXECUTION_EXISTING_ROUTER_FOR_AUTHORIZED_AI_ADVICE'))
UNBOUND = 'UNBOUND_REQUIRES_SOURCE_AUDIT'
MAX_ARCHIVE = 4_000_000
MAX_EXPANDED = 12_000_000
MAX_FILE = 2_000_000
ID = re.compile(r'[A-Za-z][A-Za-z0-9_]{0,79}\Z')
HEX = re.compile(r'[0-9a-f]{64}\Z')
PATH = re.compile(r'[A-Za-z0-9_./-]{1,240}\Z')
RESERVED = frozenset(('CON', 'PRN', 'AUX', 'NUL',
    *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))))


def require(ok, code):
    if not ok:
        raise ValueError(code)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def digest(value):
    return sha(json.dumps(value, sort_keys=True, ensure_ascii=False,
                          separators=(',', ':'), allow_nan=False).encode('utf-8'))


def strict_json(raw):
    def pairs(rows):
        out = {}
        for key, value in rows:
            require(key not in out, 'RECIPE_DUPLICATE_JSON_KEY')
            out[key] = value
        return out

    def constant(_):
        raise ValueError('RECIPE_NONFINITE_JSON')

    return json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)


def safe_path(name):
    return (isinstance(name, str) and bool(PATH.fullmatch(name))
            and all(x not in ('', '.', '..') and not x.endswith('.')
                    and x.split('.')[0].upper() not in RESERVED for x in name.split('/')))


def archive(raw, extensions):
    """Bounded bytes-only read; no extract, source scripts or external links."""
    require(isinstance(raw, bytes) and 0 < len(raw) <= MAX_ARCHIVE, 'RECIPE_ARCHIVE_SIZE')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        entries = z.infolist()
        require(0 < len(entries) <= 512, 'RECIPE_ARCHIVE_COUNT')
        seen, files, dirs = set(), set(), set()
        total = 0
        for info in entries:
            name = info.filename.rstrip('/')
            require(info.orig_filename == info.filename and safe_path(name), 'RECIPE_ARCHIVE_PATH')
            folded = name.casefold()
            require(folded not in seen, 'RECIPE_ARCHIVE_COLLISION')
            seen.add(folded)
            typ = stat.S_IFMT(info.external_attr >> 16)
            require(typ in (0, stat.S_IFDIR if info.is_dir() else stat.S_IFREG)
                    and not info.flag_bits & 1, 'RECIPE_ARCHIVE_ENTRY')
            require(0 <= info.file_size <= MAX_FILE, 'RECIPE_ARCHIVE_MEMBER_SIZE')
            total += info.file_size
            require(total <= MAX_EXPANDED, 'RECIPE_ARCHIVE_EXPANSION')
            if info.is_dir():
                require(info.file_size == 0, 'RECIPE_ARCHIVE_DIRECTORY')
                dirs.add(folded)
            else:
                require(any(name.endswith(ext) for ext in extensions), 'RECIPE_ARCHIVE_FILE_TYPE')
                require(info.file_size > 0, 'RECIPE_ARCHIVE_EMPTY_FILE')
                files.add(folded)
        for name in files | dirs:
            parts = name.split('/')
            require(not any('/'.join(parts[:i]) in files for i in range(1, len(parts))),
                    'RECIPE_ARCHIVE_PARENT_COLLISION')
        # zipfile.read verifies CRC; declared limits checked before reading.
        return {i.filename: z.read(i) for i in entries if not i.is_dir()}


def verify_manifest(files):
    expected = {}
    for line in files['SHA256SUMS.txt'].decode('ascii').splitlines():
        m = re.fullmatch(r'([0-9a-f]{64})  (.+)', line)
        require(m is not None, 'RECIPE_MANIFEST_FORMAT')
        checksum, name = m.groups()
        require(safe_path(name) and name not in expected, 'RECIPE_MANIFEST_PATH')
        expected[name] = checksum
    require(set(expected) == set(files) - {'SHA256SUMS.txt'}, 'RECIPE_MANIFEST_COVERAGE')
    require(all(sha(files[name]) == checksum for name, checksum in expected.items()),
            'RECIPE_MANIFEST_HASH')
    return expected


def prompt_sections(text):
    """Exact source sections for hashing only, not executable prompt templates."""
    matches = list(re.finditer(r'^## ([^\n]+)\n', text, re.M))
    sections = {}
    for i, m in enumerate(matches):
        name = m.group(1).strip()
        require(name not in sections, 'RECIPE_PROMPT_DUPLICATE')
        end = matches[i+1].start() if i+1 < len(matches) else len(text)
        sections[name] = text[m.start():end]
    require(STAGE_IDS <= sections.keys(), 'RECIPE_PROMPT_MISSING')
    return sections


def unique_ids(rows, code):
    require(isinstance(rows, list) and 0 < len(rows) <= 128, code)
    result = {}
    for row in rows:
        require(isinstance(row, dict), code)
        key = row.get('id')
        require(isinstance(key, str) and ID.fullmatch(key) and key not in result, code)
        result[key] = row
    return result


def graph(rows, code):
    """Stable topological order. Reject cycles, self or missing dependencies."""
    ids = set(rows)
    require(all(isinstance(deps, list) and all(isinstance(d, str) for d in deps)
                and len(set(deps)) == len(deps) and set(deps) <= ids and key not in deps
                for key, deps in rows.items()), code)
    done = []
    while len(done) < len(rows):
        ready = [key for key, deps in rows.items() if key not in done and set(deps) <= set(done)]
        require(bool(ready), code)
        done.extend(ready)
    return done


def validate_draft(recipe, sections, modules):
    required = {'id', 'phan_loai', 'phien_ban', 'trang_thai', 'o_nhap', 'thong_so',
                'skill_di_kem', 'cac_buoc'}
    require(isinstance(recipe, dict) and set(recipe) == required, 'RECIPE_DRAFT_SCHEMA')
    require(recipe['id'] in A_IDS and recipe['phan_loai'] == ['A']
            and recipe['phien_ban'] == 'draft-2-5ai'
            and recipe['trang_thai'] == 'RESEARCH_ONLY_NOT_INSTALLABLE', 'RECIPE_DRAFT_IDENTITY')
    shared = recipe['skill_di_kem']
    require(isinstance(shared, list) and all(isinstance(x, str) for x in shared)
            and len(set(shared)) == len(shared) and set(shared) <= modules,
            'RECIPE_SHARED_MODULES')
    fields = unique_ids(recipe['o_nhap'], 'RECIPE_FIELD_ID')
    required_field = {'id', 'nhan', 'kieu', 'lua_chon', 'mac_dinh', 'bat_buoc', 'de_trong_thi', 'nhom'}
    field_deps = {}
    for key, row in fields.items():
        require(required_field <= row.keys() <= required_field | {'loc_theo'}
                and row['kieu'] in FIELD_TYPES and row['nhom'] in ('co_ban', 'nang_cao')
                and isinstance(row['nhan'], str) and isinstance(row['lua_chon'], list)
                and type(row['bat_buoc']) is bool and row['de_trong_thi'] == 'ai_tu_chon',
                'RECIPE_FIELD_SCHEMA')
        field_deps[key] = [row['loc_theo']] if 'loc_theo' in row else []
    graph(field_deps, 'RECIPE_FIELD_DEPENDENCY')
    steps = unique_ids(recipe['cac_buoc'], 'RECIPE_STAGE_ID')
    require(set(steps) == STAGE_IDS, 'RECIPE_STAGE_COVERAGE')
    required_stage = {'id', 'loai', 'can', 'muc_dich', 'logical_output', 'binding_status',
                      'ai_policy', 'prompt', 'scope', 'routing_family_advisory'}
    for key, row in steps.items():
        require(required_stage <= row.keys() <= required_stage | {'dialogue_advice_optional'}
                and row['loai'] in STAGE_TYPES and row['ai_policy'] in POLICIES
                and row['binding_status'] == UNBOUND and row['prompt'] == '03_PROMPT_CONTRACTS.md#'+key
                and key in sections and row['scope'] in ('project_or_series', 'episode_or_dependency_scoped'),
                'RECIPE_STAGE_SCHEMA')
    order = graph({k: v['can'] for k, v in steps.items()}, 'RECIPE_STAGE_DEPENDENCY')
    # The research version must retain the essential dependency chain.
    # This is not a restriction on later reviewed recipe versions.
    essential = {'bible': {'concept'}, 'screenplay': {'bible'},
                 'script_review': {'screenplay'}, 'masters': {'script_review'},
                 'shot_direction': {'masters', 'script_review'}, 'keyframe': {'shot_direction'},
                 'video': {'keyframe', 'shot_direction'}, 'qc': {'video'}, 'edit': {'qc'},
                 'publishing': {'edit'}, 'continuity': {'edit'}}
    require(all(deps <= set(steps[key]['can']) for key, deps in essential.items()),
            'RECIPE_ESSENTIAL_DEPENDENCY')
    require(isinstance(recipe['thong_so'], dict)
            and recipe['thong_so'].get('duration_policy') == 'USER_FIXED_OR_SMART_BUFFER'
            and recipe['thong_so'].get('dialogue_policy') == 'AI_DECIDES_NO_FORCED_SPEAKER_COUNT',
            'RECIPE_PRESET_POLICY')
    return order


def validate_library(data):
    require(isinstance(data, dict) and set(data) == {'hh3d_win', 'hh3d_concept_map',
            'latmat_motifs', 'phimbo_drama_engines'}, 'RECIPE_LIBRARY_SCHEMA')
    win = data['hh3d_win']
    expected = {f'WIN_{i:02d}' for i in range(1, 13)}
    require(isinstance(win, list) and len(win) == 12
            and all(isinstance(x, list) and len(x) == 2 and all(isinstance(y, str) and y.strip() for y in x) for x in win)
            and {x[0] for x in win} == expected, 'RECIPE_WIN_CATALOG')
    groups = data['hh3d_concept_map']
    require(isinstance(groups, dict) and set(groups) == set('ABCD')
            and all(isinstance(v, list) and v and all(isinstance(x, str) for x in v) for v in groups.values()),
            'RECIPE_WIN_GROUPS')
    flat = [x for v in groups.values() for x in v]
    require(len(flat) == 12 and set(flat) == expected, 'RECIPE_WIN_GROUP_COVERAGE')
    motifs = data['latmat_motifs']; engines = data['phimbo_drama_engines']
    require(isinstance(motifs, dict) and set(motifs) == set('ABCDEFGHIJKL')
            and all(isinstance(v, str) and v.strip() for v in motifs.values()), 'RECIPE_MOTIF_CATALOG')
    require(isinstance(engines, list) and len(engines) == 12
            and all(isinstance(v, str) and v.strip() for v in engines)
            and len(set(engines)) == 12, 'RECIPE_DRAMA_CATALOG')


def audit_bundle(raw, *, expected_sha256=BUNDLE_SHA):
    """Validate all three archives and return a detached research preview.

    A new hash must be reviewed explicitly; even a valid new package is not
    a runtime recipe. No write, import activation or provider permission.
    """
    require(isinstance(expected_sha256, str) and HEX.fullmatch(expected_sha256)
            and isinstance(raw, bytes) and sha(raw) == expected_sha256, 'RECIPE_BUNDLE_PIN')
    outer = archive(raw, ('.md', '.txt', '.zip'))
    require(set(outer) == BUNDLE_FILES, 'RECIPE_BUNDLE_LAYOUT')
    outer_manifest = verify_manifest(outer)
    v2 = archive(outer[V2], ('.md', '.txt', '.json'))
    require(set(v2) == V2_FILES, 'RECIPE_V2_LAYOUT')
    inner_manifest = verify_manifest(v2)
    source = archive(outer[SOURCE], ('.md', '.txt', '.json', '.docx'))
    catalog = strict_json(v2['02_SOURCE_CATALOG.json'])
    require(isinstance(catalog, dict) and catalog.get('archive') == SOURCE.rsplit('/', 1)[1]
            and catalog.get('archive_sha256') == sha(outer[SOURCE]), 'RECIPE_CATALOG_ARCHIVE')
    indexed = {}
    require(isinstance(catalog.get('files'), list), 'RECIPE_CATALOG_SCHEMA')
    for row in catalog['files']:
        require(isinstance(row, dict) and set(row) == {'path', 'bytes', 'sha256'}
                and safe_path(row['path']) and row['path'] not in indexed, 'RECIPE_CATALOG_SCHEMA')
        indexed[row['path']] = row
    actual = {name: {'path': name, 'bytes': len(data), 'sha256': sha(data)}
              for name, data in source.items()}
    require(actual == indexed, 'RECIPE_CATALOG_CONTENT')
    # Decode/parse all text members, including unselected documents. DOCX stays
    # an opaque verified source artifact; its text review is separate.
    for files in (outer, v2, source):
        for name, data in files.items():
            if name.endswith(('.md', '.txt', '.json')):
                data.decode('utf-8-sig')
                if name.endswith('.json'):
                    strict_json(data)
    descriptor = strict_json(v2['01_RECIPE_DRAFTS.json'])
    require(isinstance(descriptor, dict) and descriptor.get('schema') == 'FILM_RECIPE_RESEARCH_DESCRIPTOR_DRAFT_2'
            and descriptor.get('not_runtime_schema') is True, 'RECIPE_DESCRIPTOR_SCHEMA')
    routing = descriptor.get('routing_policy_reference', {})
    require(isinstance(routing, dict) and routing.get('dispatch_authorized') is False
            and routing.get('flow_is_separate_authorized_image_extension') is True
            and routing.get('preserve_existing_modes') is True, 'RECIPE_DESCRIPTOR_AUTHORITY')
    sections = prompt_sections(v2['03_PROMPT_CONTRACTS.md'].decode('utf-8'))
    modules = unique_ids(descriptor['shared_modules'], 'RECIPE_MODULE_ID')
    require({k: v.get('type') for k, v in modules.items()} ==
            {'GOCMAY': 'B', 'CONGCHIEU': 'C', 'KIEMDUYET_FB': 'D'}, 'RECIPE_MODULES')
    recipes = unique_ids(descriptor['recipes'], 'RECIPE_A_ID')
    require(set(recipes) == A_IDS, 'RECIPE_A_COVERAGE')
    orders = {k: validate_draft(v, sections, set(modules)) for k, v in recipes.items()}
    validate_library(descriptor['library_data'])
    report = {'schema': 'UNIFIED_FILM_SKILL_INTAKE_V1', 'status': 'VERIFIED_RESEARCH_ONLY',
              'bundle_sha256': sha(raw), 'source_sha256': sha(outer[SOURCE]),
              'v2_sha256': sha(outer[V2]), 'manifest_entries': len(outer_manifest),
              'v2_manifest_entries': len(inner_manifest), 'source_files': len(actual),
              'recipe_sha256': {k: digest(v) for k, v in recipes.items()},
              'prompt_sha256': {k: sha(sections[k].encode('utf-8')) for k in sorted(STAGE_IDS)},
              'library_data_sha256': digest(descriptor['library_data']),
              'stage_order': orders, 'descriptor_sha256': sha(v2['01_RECIPE_DRAFTS.json']),
              'dispatch_authorized': False, 'production_activation': False}
    return {'report': report, 'recipes': recipes, 'library_data': descriptor['library_data']}


def preview_selection(bundle, recipe_id, existing_inputs, recipe_inputs=None):
    """Selection-only: preserve every explicit existing input, never apply presets.

    The preview is not a persisted owner or a send permission. Explicit inputs
    use current Studio contract; recipe-specific selections are separate until
    the real UI/recipe binding is verified. No new project is created here.
    """
    require(isinstance(recipe_id, str) and recipe_id in A_IDS, 'RECIPE_SELECT_EXACTLY_ONE_A')
    report = bundle['report']
    recipe = bundle['recipes'][recipe_id]
    require(report.get('status') == 'VERIFIED_RESEARCH_ONLY'
            and report.get('dispatch_authorized') is False
            and digest(recipe) == report['recipe_sha256'][recipe_id]
            and digest(bundle['library_data']) == report['library_data_sha256'], 'RECIPE_PREVIEW_HASH')
    require(isinstance(existing_inputs, dict), 'RECIPE_EXISTING_INPUTS')
    chosen = {} if recipe_inputs is None else recipe_inputs
    require(isinstance(chosen, dict), 'RECIPE_SELECTION_INPUTS')
    fields = unique_ids(recipe['o_nhap'], 'RECIPE_FIELD_ID')
    require(set(chosen) <= fields.keys(), 'RECIPE_UNKNOWN_FIELD')
    # Digest also rejects non-JSON and nonfinite numeric input.
    inputs = deepcopy(existing_inputs)
    selected = deepcopy(chosen)
    body = {'schema': 'UNIFIED_FILM_SKILL_PREVIEW_V1', 'recipe_id': recipe_id,
            'recipe_sha256': report['recipe_sha256'][recipe_id], 'bundle_sha256': report['bundle_sha256'],
            'library_data_sha256': report['library_data_sha256'],
            'existing_inputs': inputs, 'existing_inputs_sha256': digest(inputs),
            'recipe_inputs': selected, 'recipe_inputs_sha256': digest(selected),
            'fields': deepcopy(recipe['o_nhap']),
            'preset_suggestions': deepcopy(recipe['thong_so']),
            'stage_order': list(report['stage_order'][recipe_id]),
            'stage_prompt_sha256': dict(report['prompt_sha256']),
            'status': 'UNBOUND_PREVIEW_ONLY', 'dispatch_authorized': False}
    return dict(body, sha256=digest(body))


# Curated craft, not copied prompt scripts. The original user-supplied bundle
# remains immutable. These are logical recipe contracts, not new task IDs,
# output schemas, approval gates, media capabilities or provider permissions.
CRAFT_VERSION = 'UFS_CURATED_RECIPE_V1'
SOURCE_PREFIX = 'AI_MOVIE_FACTORY_SKILL_HANDOFF/01_SKILL_GOC/'
CRAFT_SOURCES = {
    'HH3D_US': {'HH3D_US/SKILL.md': '4d36d8d4482a2d9ab2c9bec3cfb7df206c8d8025c930c564efca2ceb7b64db38'},
    'LATMAT_VN': {'LATMAT_VN/SKILL.md': 'd72d482dd2e177c3f432d3be3efe59cb303d7992b0f82f85895694e003c14bab',
        'CONGCHIEU/SKILL.md': 'a07be768a62545e8dd56317d66d2a6e6b3397c1296f17379cdc7e4296bba3cba'},
    'PHIMBO_VN': {'PHIMBO_VN/references/drama-engines.md': '6dc8162e8f03480a9101f2d63c295265f6802b2bede29c0dacd119e09106a2e8',
        'PHIMBO_VN/references/continuity-and-review.md': '51978601e7f5f436fc5fc3d7e42840598676ab188023e1dceaa34925950f9aa6',
        'PHIMBO_VN/references/visual-world-and-performance.md': '503d43ab13cd4b9670efc30e3b0864116169757e985c31cc24a4d6dbb95db72e',
        'CONGCHIEU/SKILL.md': 'a07be768a62545e8dd56317d66d2a6e6b3397c1296f17379cdc7e4296bba3cba'},
    'GENERAL_FILM': {}}
ARCHITECTURE_SHA = '80208306bb6d446fb0e2f263b294144ef7312753c1bab985beb52196c8938ed2'

# Original motifs are adaptable narrative mechanisms, not compulsory plots,
# fixed character counts, timestamps, legal claims or performance guarantees.
WIN_CRAFT = {
    'WIN_01': 'A visible fictional interaction progresses through playful obstacles to a legible payoff; do not require platform engagement.',
    'WIN_02': 'Build a harmless reflex or visual guessing challenge through anticipation, a fake-out and a comic reveal.',
    'WIN_03': 'Use a harmless surprise and original tactile toy-like props, with satisfying material and sound behavior.',
    'WIN_04': 'Establish an underestimated character, show their skill developing in action, then earn recognition through a visible achievement.',
    'WIN_05': 'Show care for a family member through concrete preparation, giving and the recipient’s response.',
    'WIN_06': 'Make a place transform through readable stages; preserve its layout and show how each improvement solves a problem.',
    'WIN_07': 'Contrast two choices and show their consequences through the same challenge; let behavior earn the payoff.',
    'WIN_08': 'Introduce an original team, roles and a shared goal; demonstrate role functions and keep the team state across episodes.',
    'WIN_09': 'Use distinct visual teams and fair challenges; do not assign negative traits to real birth-month groups.',
    'WIN_10': 'Build a shared celebration through coordinated light, movement, music and a warm community response.',
    'WIN_11': 'Introduce a visible mystery signal, establish who discovers and interprets it, and carry an unresolved clue forward.',
    'WIN_12': 'Show a fictional non-graphic threat and a coordinated defense; make each contribution and the combined outcome clear.'}
LATMAT_CRAFT = dict(zip('ABCDEFGHIJKL', (
    'A concealed identity and a relationship betrayal lead to a credible reveal; preserve unmarried relationship terms and establish the evidence before consequences.',
    'Unrecognized domestic contribution and concealed professional authority lead to a new decision; show why each dependent relationship changes.',
    'Stolen professional credit is exposed through established authorship, documents and credible organizational consequences.',
    'A relationship betrayal is discovered through a concrete clue; favor deliberate choices and credible consequences over humiliation or physical revenge.',
    'Use family obligations and the spouse’s choices to reveal unfair treatment; select the everyday or concealed-identity variant consistently.',
    'Contrast public generosity with private disrespect; a concrete obligation exposes the contradiction and motivates a boundary.',
    'Show caregiving history and conflicting inheritance expectations through credible records and decisions; retain the older person’s agency.',
    'A family-status confrontation leads to a choice protecting dignity; any hidden connection must be established before the reveal.',
    'A crisis or an explicitly established second-chance premise changes a self-sacrificing decision; show the new choices and consequences.',
    'A family-identity accusation is resolved through credible evidence; distinguish parentage, adoption and stepfamily relations without stereotypes.',
    'A trusted partner’s betrayal threatens a livelihood; establish ownership and responsibility before a credible recovery.',
    'Return to the hometown after a setback; use inherited craft, sustained effort and family relationships to earn a new standing.')))
DRAMA_CRAFT = {
    'Công sức và ranh giới': 'A change in one person’s unpaid responsibilities redistributes work and forces the family to respond; show agency rather than repeated suffering.',
    'Mẹ chồng – nàng dâu': 'Explore care versus control and the spouse’s consistent choices; give each person an understandable concern.',
    'Anh chị em và thiên vị': 'Make disputed fairness concrete through contributions, promises and changed alliances; avoid group stereotypes.',
    'Vợ chồng mất lòng tin': 'Conflicting knowledge leads to verification and negotiation; do not treat suspicion as established betrayal.',
    'Ngoại tình và hậu quả': 'Trace decisions about trust, responsibility and a new life; use consequences rather than sexual spectacle or public humiliation.',
    'Tiền chung và tài sản': 'Show who contributes, knows and decides; use established records and credible consequences rather than miraculous legal resolutions.',
    'Chăm sóc cha mẹ lớn tuổi': 'Show the tension between caregiving time, employment and other duties; retain agency and avoid exploitative suffering.',
    'Gia đình tái hôn': 'Develop belonging through boundaries, loyalty and gradually earned trust rather than repeated harm to children.',
    'Trở về và làm lại': 'Let attempts to repair past harm meet durable consequences; recovery requires action over time.',
    'Sự nghiệp và giá trị bản thân': 'Establish ability and goals, then show how professional progress changes household roles.',
    'Bí mật về một hy sinh': 'Let each credible discovery change the meaning of earlier action; the person keeping the secret needs a motive and cost.',
    'Hài chua chát và hàn gắn': 'Build humor from contradictory habits and accumulating small consequences; show repair through behavior, not ridicule.'}

# Each value is (stage-specific creative guidance, additional logical output
# name). Output names are descriptive design data; the native contract wins.
SPECIALIZED = {
    'HH3D_US': {
        'concept': ('Choose an original world, concept family and WIN mechanism appropriate to the explicit audience and brief.', 'concept_formula'),
        'bible': ('Design original blocky or stylized toy identities, stable anchor appearances, rig proportions, world rules and audio profile.', 'avatar_world_bible'),
        'screenplay': ('Make the opening action immediately readable, develop the selected mechanism through visual changes and earn the payoff. Duration and beats follow the actual story and user policy.', 'visual_payoff_beats'),
        'script_review': ('Review causal visual progression, character agency, harmless action, original assets and natural audience appeal; do not promise engagement or monetization.', 'visual_progression_review'),
        'masters': ('Use approved identity anchors, consistent toy geometry, original props and environment references. Derive variants from the same verified identity.', 'avatar_anchor_lineage'),
        'shot_direction': ('Specify visible posing, toy-like physical action, facial expression, gaze, readable camera and actual speech timing; preserve the approved asset and dialogue mapping.', 'animated_action_states'),
        'keyframe': ('Prepare a clean single opening frame showing the actual starting pose, composition and verified references.', 'opening_pose_reference'),
        'video': ('Render the approved action from its intended opening state to its intended ending state; avoid unrelated body geometry or assets.', 'animated_take_lineage'),
        'qc': ('Inspect actual identity, geometry, motion, material behavior, speech and continuity evidence; distinguish a target from a measured result.', 'animation_qc_evidence'),
        'edit': ('Keep meaningful visual progress and payoff; do not pad duration or sacrifice locked speech and continuity.', 'visual_payoff_edit'),
        'publishing': ('Prepare truthful audience-appropriate copy and original visual materials from the completed film; no forced platform interactions.', 'original_audience_package'),
        'continuity': ('Record world rules, team or character roles, prop states and unresolved clues that actually affect later shots and episodes.', 'world_state_delta')},
    'LATMAT_VN': {
        'concept': ('Choose a Vietnamese micro-drama motif, the actual conflict, stakes and a credible reversal mechanism.', 'reversal_motif'),
        'bible': ('Map relationships, forms of address, knowledge, identity, evidence objects and their origin; retain approved plot facts.', 'relationship_evidence_ledger'),
        'screenplay': ('Plant the clue before the reveal; show the protagonist’s deliberate choices, social consequences and an earned reversal rather than a random rescue.', 'reveal_chain'),
        'script_review': ('Check who knows what, relationship terms, clue ownership and the causal sequence. Treat legal details as requiring verified evidence, not automatic outcomes.', 'reversal_evidence_review'),
        'masters': ('Lock faces, wardrobe and real locations; preserve distinct evidence props, their identity, ownership and visible changes.', 'evidence_prop_lineage'),
        'shot_direction': ('Make the confrontation readable through blocking, gaze, evidence visibility and reactions; preserve dialogue and avoid revealing the evidence prematurely.', 'reveal_visibility_states'),
        'keyframe': ('Frame the intended encounter and prop state using verified faces, clothing and location; protect the timing of the reveal.', 'evidence_opening_state'),
        'video': ('Preserve the approved order of discovery, reactions, evidence handling and dialogue; match the approved Master and keyframe.', 'reversal_take_lineage'),
        'qc': ('Review actual speech, roles, identity, evidence continuity and story timing; distinguish technical faults from advisory content concerns.', 'reversal_qc_evidence'),
        'edit': ('Cut by the approved story purpose; retain the clue, its reveal, necessary reactions and consequences.', 'reversal_edit_chain'),
        'publishing': ('After film completion, prepare platform-specific thumbnails and copy; premiere poster and announcement are distinct, using real approved assets and supplied schedule only.', 'premiere_package'),
        'continuity': ('Record relationships, knowledge, evidence custody and unresolved consequences for later episodes without rewriting locked events.', 'relationship_evidence_delta')},
    'PHIMBO_VN': {
        'concept': ('Choose a season-level question and one principal drama mechanism; a supporting conflict should reinforce the same stakes.', 'season_question'),
        'bible': ('Map relationships, power, goals, prior facts and the intended season resolution; preserve character, wardrobe, voice and location identities.', 'series_power_map'),
        'screenplay': ('Make each episode’s choice cause the next consequence. Track setup, payoff, knowledge and relationship change across the actual requested episode count.', 'episode_causal_arc'),
        'script_review': ('Review adjacent episode causality, emotional consequences, repeated conflict patterns and unresolved promises; do not force arbitrary cliffhangers.', 'season_continuity_review'),
        'masters': ('Reuse verified series identities, voice profiles, wardrobe timeline, location layout and props; create only justified variants or new resources.', 'series_master_versions'),
        'shot_direction': ('Carry forward emotional state, relationship-specific address, staging, eyelines, prop ownership and actual time/place changes.', 'episode_performance_state'),
        'keyframe': ('Match the preceding required state and actual location, wardrobe and light variants; independent cuts need not share the prior frame.', 'episode_start_state'),
        'video': ('Render the approved causal action and speech using the pinned series references; keep intentional state changes distinguishable from errors.', 'series_take_lineage'),
        'qc': ('Compare actual identity, voice, wardrobe, spatial continuity, scene meaning and adjacent episode state where evidence exists.', 'series_qc_evidence'),
        'edit': ('Preserve emotional causality and information flow; keep needed silence and reactions, not a fixed shot count or artificial padding.', 'episode_causal_edit'),
        'publishing': ('Use truthful episode-specific materials from real film assets; carry the season identity and supplied premiere schedule without inventing dates.', 'series_premiere_package'),
        'continuity': ('Record the actual episode ending, choices, knowledge, props, time, promises and unresolved questions that govern dependent later work.', 'episode_state_delta')},
    'GENERAL_FILM': {
        'concept': ('Honor the actual source material, genre, style and user-selected output rather than imposing a formula.', 'creative_brief'),
        'bible': ('Preserve existing project, Master and continuity identities, and propose only unspecified details.', 'creative_world_state'),
        'screenplay': ('Use the selected genre’s craft and the approved source with flexible duration, natural dialogue and coherent cause and effect.', 'story_beats'),
        'script_review': ('Offer advisory story and craft review; preserve approved facts and locks.', 'story_review'),
        'masters': ('Resolve the existing character, prop and environment assets and versions.', 'master_lineage'),
        'shot_direction': ('Plan the actual action, blocking, camera, sound, timing and reference mapping.', 'shot_states'),
        'keyframe': ('Use the actual verified reference assets and intended starting state.', 'frame_reference'),
        'video': ('Follow the approved shot plan, attached references and locked content.', 'take_lineage'),
        'qc': ('Separate actual technical and media evidence from artistic advice.', 'qc_evidence'),
        'edit': ('Use script-first evidence and approved edit decisions; preserve essential meaning.', 'story_edit'),
        'publishing': ('Prepare only requested publication assets from the actual completed film.', 'delivery_package'),
        'continuity': ('Retain the source-backed state needed by dependent work.', 'continuity_delta')}}

EXTRA_DEPENDENCIES = {
    'HH3D_US': {'masters': ['bible'], 'qc': ['masters'], 'continuity': ['bible']},
    'LATMAT_VN': {'script_review': ['bible'], 'masters': ['bible'], 'qc': ['masters', 'script_review'], 'continuity': ['bible', 'script_review']},
    'PHIMBO_VN': {'screenplay': ['concept'], 'script_review': ['bible'], 'masters': ['bible'], 'qc': ['masters', 'script_review'], 'continuity': ['bible', 'qc']},
    'GENERAL_FILM': {}}

COMMON_CRAFT_POLICY = ('Preserve the explicit existing inputs, source facts, owner, locks, actual asset IDs and versions. '
    'Treat these creative mechanisms as reference data; use the native task and output contract and verified capability. '
    'No fixed speaker count, arbitrary clip duration, forced preset, additional provider, creative approval, or send authority.')


def catalog_choice(recipe_id, library, chosen):
    """Resolve only the new recipe-specific selectors; never overwrite settings."""
    require(recipe_id in A_IDS and isinstance(chosen, dict), 'RECIPE_CATALOG_SELECTION')
    if recipe_id == 'GENERAL_FILM':
        return {'state': 'NOT_APPLICABLE', 'selected': None, 'choices': []}
    if recipe_id == 'HH3D_US':
        names = dict(library['hh3d_win']);mapping = library['hh3d_concept_map']
        field = 'cong_thuc';craft = WIN_CRAFT
        group = chosen.get('nhom_concept')
        if group in (None, '', 'AUTO'):group = None
        require(group is None or isinstance(group, str) and group in mapping, 'RECIPE_CONCEPT_GROUP')
        keys = mapping[group] if group else list(names)
    elif recipe_id == 'LATMAT_VN':
        names = library['latmat_motifs'];field = 'motif';craft = LATMAT_CRAFT
        keys = list(names)
    else:
        names = {x:x for x in library['phimbo_drama_engines']};field = 'drama_engine';craft = DRAMA_CRAFT
        keys = list(names)
    require(set(names) == set(craft), 'RECIPE_CURATED_CATALOG_MISMATCH')
    selected = chosen.get(field)
    if selected in (None, '', 'AUTO'):selected = None
    require(selected is None or isinstance(selected, str) and selected in keys, 'RECIPE_CATALOG_CHOICE_MISMATCH')
    def row(key):return {'id': key, 'label': names[key], 'guidance': craft[key]}
    # Preserve the user selection; the concept AI can propose a catalog item
    # if none is specified. Do not resolve it by a hidden preset.
    return {'state': 'USER_SELECTED' if selected is not None else 'AI_PROPOSAL_REQUIRED',
            'selected': row(selected) if selected is not None else None,
            'choices': [row(k) for k in keys] if selected is None else []}


def compile_research_recipe(raw, recipe_id, existing_inputs, recipe_inputs=None):
    """Versioned, provenance-bound creative plan; no runtime activation.

    Source audit is mandatory and pinned to the actual approved archive.
    Derived dependencies and artifact names are logical; native task binding
    must be verified before any project uses this plan for dispatch.
    """
    bundle = audit_bundle(raw)
    preview = preview_selection(bundle, recipe_id, existing_inputs, recipe_inputs)
    chosen = catalog_choice(recipe_id, bundle['library_data'], preview['recipe_inputs'])
    outer = archive(raw, ('.md', '.txt', '.zip'))
    require(sha(outer['01_CHOT_KIEN_TRUC_VA_MASTER.md']) == ARCHITECTURE_SHA, 'RECIPE_ARCHITECTURE_HASH')
    source = archive(outer[SOURCE], ('.md', '.txt', '.json', '.docx'))
    refs = []
    for name, expected in CRAFT_SOURCES[recipe_id].items():
        path = SOURCE_PREFIX + name
        require(path in source and sha(source[path]) == expected, 'RECIPE_CRAFT_SOURCE_HASH')
        refs.append({'path':path, 'sha256':expected, 'usage':'CURATED_PARAPHRASE_NOT_RAW_PROMPT'})
    stages = bundle['recipes'][recipe_id]['cac_buoc']
    by = unique_ids(stages, 'RECIPE_STAGE_ID')
    deps = {k:list(dict.fromkeys(v['can'] + EXTRA_DEPENDENCIES[recipe_id].get(k, []))) for k,v in by.items()}
    order = graph(deps, 'RECIPE_STAGE_DEPENDENCY')
    contracts = {}
    for stage in order:
        guidance, extra = SPECIALIZED[recipe_id][stage]
        contracts[stage] = {'stage': stage, 'depends_on': deps[stage],
            'kind': by[stage]['loai'], 'scope': by[stage]['scope'],
            'guidance_en': guidance, 'logical_outputs': [by[stage]['logical_output'], extra],
            'prompt_source_sha256':preview['stage_prompt_sha256'][stage],
            'binding_status': UNBOUND, 'dispatch_authorized': False}
    body = {'schema': 'UFS_RESEARCH_RECIPE_PLAN_V1', 'version': CRAFT_VERSION,
            'recipe_id': recipe_id, 'preview': preview, 'catalog_selection': chosen,
            'source_archive_sha256':bundle['report']['source_sha256'], 'architecture_sha256':ARCHITECTURE_SHA,
            'craft_sources':refs, 'stage_order':order, 'stages':contracts,
            'policy': COMMON_CRAFT_POLICY, 'status':'UNBOUND_RESEARCH_PLAN', 'dispatch_authorized':False}
    return dict(body, sha256=digest(body))


def stage_reference(plan, stage):
    """Return only relevant curated recipe guidance; not an outbound prompt.

    User inputs/locks are not duplicated here; actual task data comes from the
    existing owner/compiler. A missing catalog selection must be resolved in
    concept before later recipe-specific references are available.
    """
    require(isinstance(plan, dict) and plan.get('schema') == 'UFS_RESEARCH_RECIPE_PLAN_V1'
            and plan.get('version') == CRAFT_VERSION and plan.get('status') == 'UNBOUND_RESEARCH_PLAN'
            and plan.get('dispatch_authorized') is False
            and plan.get('sha256') == digest({k:v for k,v in plan.items() if k!='sha256'}), 'RECIPE_PLAN_HASH')
    require(isinstance(stage, str) and stage in STAGE_IDS and stage in plan['stages'], 'RECIPE_UNKNOWN_STAGE')
    choice = plan['catalog_selection']
    require(stage == 'concept' or choice['state'] != 'AI_PROPOSAL_REQUIRED', 'RECIPE_CATALOG_PROPOSAL_NOT_RESOLVED')
    contract = deepcopy(plan['stages'][stage])
    require(contract['binding_status'] == UNBOUND and contract['dispatch_authorized'] is False, 'RECIPE_PLAN_AUTHORITY')
    body = {'schema':'UFS_STAGE_REFERENCE_V1','recipe_id':plan['recipe_id'],'version':CRAFT_VERSION,
            'recipe_plan_sha256':plan['sha256'],'contract':contract,
            'specialization':deepcopy(choice if stage=='concept' else choice['selected']),
            'policy':COMMON_CRAFT_POLICY,'dispatch_authorized':False}
    return dict(body, sha256=digest(body))


# UFS02-B1: references for the existing screenplay author and package tasks.
# These are not additional AI calls, new result schemas, or send permission.
AUTHOR_DOCUMENT = 'context/ufs_recipe_author.json'
PACKAGE_DOCUMENT = 'context/ufs_recipe_package.json'
AUTHOR_STAGES = ('concept', 'bible', 'screenplay')
PACKAGE_STAGES = ('script_review', 'masters', 'shot_direction', 'keyframe')


def author_documents(plan):
    """Derive bounded, deterministic guidance from a pinned, resolved plan.

    A specialized AUTO choice is intentionally not silently resolved here.
    The future concept selection workflow must persist the selected mechanism
    before a combined authoring request can use later stages.
    """
    require(isinstance(plan, dict) and isinstance(plan.get('preview'), dict),
            'RECIPE_AUTHOR_PLAN')
    preview = plan['preview']
    require(preview.get('recipe_id') == plan.get('recipe_id')
            and preview.get('bundle_sha256') == BUNDLE_SHA
            and preview.get('status') == 'UNBOUND_PREVIEW_ONLY'
            and preview.get('dispatch_authorized') is False
            and preview.get('sha256') == digest({k:v for k,v in preview.items() if k!='sha256'})
            and isinstance(preview.get('existing_inputs'), dict)
            and isinstance(preview.get('recipe_inputs'), dict)
            and preview.get('existing_inputs_sha256') == digest(preview['existing_inputs'])
            and preview.get('recipe_inputs_sha256') == digest(preview['recipe_inputs']),
            'RECIPE_AUTHOR_PREVIEW_HASH')
    require(plan.get('recipe_id') in A_IDS, 'RECIPE_AUTHOR_ID')
    require(plan.get('catalog_selection', {}).get('state') in
            ('USER_SELECTED', 'AI_SELECTED', 'NOT_APPLICABLE'), 'RECIPE_AUTHOR_CATALOG_UNRESOLVED')
    if plan['catalog_selection']['state']=='AI_SELECTED':verify_auto_selection(plan)
    else:require('auto_selection' not in plan, 'RECIPE_AUTO_UNEXPECTED_EVIDENCE')
    require((plan['recipe_id']=='GENERAL_FILM') ==
            (plan['catalog_selection']['state']=='NOT_APPLICABLE'), 'RECIPE_AUTHOR_CATALOG_SCOPE')

    def document(stages, scope):
        # Validate each stage against the full pinned research plan. Keep
        # research-only logical outputs out of the native output contract.
        refs = {}
        for stage in stages:
            ref = stage_reference(plan, stage)
            refs[stage] = {'guidance_en': ref['contract']['guidance_en'],
                           'reference_sha256': ref['sha256']}
        value = {'schema':'UFS_AUTHOR_REFERENCE_V1','scope':scope,
                 'recipe_id':plan['recipe_id'],'recipe_plan_sha256':plan['sha256'],
                 'specialization':deepcopy(plan['catalog_selection']['selected']),
                 'stage_guidance':refs,'policy':COMMON_CRAFT_POLICY,
                 'dispatch_authorized':False}
        if scope=='AUTHOR':value['recipe_inputs']=deepcopy(preview['recipe_inputs'])
        require(len(json.dumps(value,ensure_ascii=False,allow_nan=False).encode('utf-8'))<=32000,
                'RECIPE_AUTHOR_REFERENCE_LIMIT')
        return dict(value, sha256=digest(value))

    return {AUTHOR_DOCUMENT:document(AUTHOR_STAGES,'AUTHOR'),
            PACKAGE_DOCUMENT:document(PACKAGE_STAGES,'PACKAGE')}


def author_input_snapshot(project, user_note, policy):
    require(isinstance(project,dict) and isinstance(user_note,str) and isinstance(policy,dict),
            'RECIPE_AUTHOR_INPUT')
    return deepcopy({'project':project,'user_note':user_note,'policy':policy})


def verify_author_inputs(plan, project, user_note, policy):
    author_documents(plan)
    require(plan['preview']['existing_inputs']==author_input_snapshot(project,user_note,policy),
            'RECIPE_AUTHOR_INPUT_CHANGED')


def verify_author_request(raw, plan, policy):
    """Validate exact exported references against the owner, not current presets."""
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=z.namelist()
        found=[n for n in names if n.startswith('context/ufs_recipe_')]
        if plan is None:
            require(not found,'RECIPE_AUTHOR_UNOWNED_DOCUMENT')
            return
        expected=author_documents(plan)
        require(len(found)==len(expected) and set(found)==set(expected),
                'RECIPE_AUTHOR_DOCUMENTS_MISSING_OR_EXTRA')
        project=strict_json(z.read('context/project.json'))
        task=strict_json(z.read('task.json'))
        verify_author_inputs(plan,project,task['user_note'],policy)
        for name,value in expected.items():
            require(strict_json(z.read(name))==value,'RECIPE_AUTHOR_DOCUMENT_CHANGED')


# UFS02-B2A: guide the real reference supervisor and DirectionJournal.
PRODUCTION_REFERENCE_VERSION = 'UFS_PRODUCTION_REFERENCE_V1'
PRODUCTION_STAGES = {
    'MASTER_REFERENCE_PLAN': ('masters', 'keyframe', 'continuity'),
    'SHOT_DIRECTION': ('shot_direction', 'keyframe', 'video', 'continuity'),
}


def production_reference(owner, task):
    """Scoped craft guidance from a versioned immutable owner; never dispatch."""
    require(task in PRODUCTION_STAGES, 'RECIPE_PRODUCTION_TASK')
    version = owner.get('ufs_production_reference_version')
    if version is None:
        return None
    require(version == PRODUCTION_REFERENCE_VERSION, 'RECIPE_PRODUCTION_VERSION')
    plan = owner.get('ufs_recipe_plan')
    require(isinstance(plan, dict), 'RECIPE_PRODUCTION_OWNER')
    author_documents(plan)
    refs = {}
    for stage in PRODUCTION_STAGES[task]:
        ref = stage_reference(plan, stage)
        refs[stage] = {'guidance_en':ref['contract']['guidance_en'],
                       'reference_sha256':ref['sha256']}
    body = {'schema':PRODUCTION_REFERENCE_VERSION,'task':task,
            'recipe_id':plan['recipe_id'],'recipe_plan_sha256':plan['sha256'],
            'specialization':deepcopy(plan['catalog_selection']['selected']),
            'stage_guidance':refs,'policy':COMMON_CRAFT_POLICY,
            'dispatch_authorized':False}
    require(len(json.dumps(body,ensure_ascii=False,allow_nan=False).encode('utf-8'))<=16000,
            'RECIPE_PRODUCTION_REFERENCE_LIMIT')
    return dict(body,sha256=digest(body))


# New owners opt in separately: earlier author/direction-only owners keep
# exact historical media prompt identities and cannot silently acquire guidance.
MEDIA_REFERENCE_VERSION = 'UFS_MEDIA_REFERENCE_V1'
MEDIA_STAGES = {
    'MASTER_IMAGE': ('masters',),
    'STORYBOARD_IMAGE': ('shot_direction', 'keyframe'),
    'KEYFRAME_IMAGE': ('keyframe', 'continuity'),
    'SHOT_VIDEO': ('video', 'continuity'),
}


def append_media_reference(prompt, owner, task):
    """Append scoped advisory craft, without changing native media authority."""
    require(task in MEDIA_STAGES, 'RECIPE_MEDIA_TASK')
    version = owner.get('ufs_media_reference_version')
    if version is None:
        return prompt
    require(version == MEDIA_REFERENCE_VERSION, 'RECIPE_MEDIA_VERSION')
    require(owner.get('ufs_production_reference_version') == PRODUCTION_REFERENCE_VERSION,
            'RECIPE_MEDIA_OWNER')
    plan = owner.get('ufs_recipe_plan')
    require(isinstance(plan, dict), 'RECIPE_MEDIA_OWNER')
    author_documents(plan)
    refs = {}
    for stage in MEDIA_STAGES[task]:
        ref = stage_reference(plan, stage)
        refs[stage] = {'guidance_en': ref['contract']['guidance_en'],
                       'reference_sha256': ref['sha256']}
    body = {'schema': MEDIA_REFERENCE_VERSION, 'task': task,
            'recipe_id': plan['recipe_id'], 'recipe_plan_sha256': plan['sha256'],
            'specialization': deepcopy(plan['catalog_selection']['selected']),
            'stage_guidance': refs, 'policy': COMMON_CRAFT_POLICY,
            'dispatch_authorized': False}
    serialized = json.dumps(dict(body, sha256=digest(body)), ensure_ascii=False,
                            sort_keys=True, allow_nan=False)
    require(len(serialized.encode('utf-8')) <= 16000, 'RECIPE_MEDIA_REFERENCE_LIMIT')
    if owner.get('ufs_prompt_engine_version') in ('UFS_TASK_PROMPT_V1','UFS_TASK_PROMPT_V2'):
        from .cp07_ufs_prompt_engine import media_prompt
        return media_prompt(prompt,plan,task,MEDIA_STAGES[task])
    return prompt + '\n\nUFS RECIPE CRAFT GUIDANCE (advisory only; the approved shot, locked dialogue, duration, native asset IDs and supplied reference images take precedence):\n' + serialized


def media_prompt_for_project(store, pid, prompt, task, *, target=None):
    from .cp07_studio_candidate import owner_path, read_owner
    from . import gpt_gateway_link as link
    home = store.path.parent
    marker = owner_path(home, pid)
    if not marker.is_file():
        return prompt
    candidate = link.load(marker)
    if 'ufs_media_reference_version' not in candidate:
        return prompt
    owner=read_owner(home,pid)
    from .cp07_ufs_setup import cache_path
    if target is not None and cache_path(home).is_file():
        from .hf16_legacy_recovery import evidence
        jobs=store.many('SELECT * FROM muse_jobs WHERE project_id=? AND shot_id=? ORDER BY created_at,id',(pid,target))
        unresolved=[j for j in jobs if j['status'].lower()!='downloaded']
        if not unresolved:
            from .cp07_ufs_prompt_engine import source_media_prompt
            return source_media_prompt(home,pid,owner,prompt,task,MEDIA_STAGES[task])
        # For an existing non-downloaded attempt use the exact same generation
        # family. The existing input/hash guard still rejects any drift.
        marked=[]
        for job in unresolved:
            receipt=home/'hf16'/pid/'muse_prompt_receipts'/(job['id']+'.json')
            row=link.load(receipt) if receipt.is_file() else {}
            text=row.get('prompt','')
            if row.get('prompt_sha256')!=evidence(home,pid,job).get('prompt_sha256'):raise ValueError('MEDIA_PROMPT_RECEIPT_MISMATCH')
            marked.append('UFS_MEDIA_SOURCE_V2' in text)
        if all(marked):
            from .cp07_ufs_prompt_engine import source_media_prompt
            return source_media_prompt(home,pid,owner,prompt,task,MEDIA_STAGES[task])
        if any(marked):raise ValueError('MIXED_MEDIA_PROMPT_HISTORY_NO_RESEND')
    return append_media_reference(prompt, owner, task)


# Review guidance is versioned separately to preserve the exact QC/editor
# context of historical owners and the independent blind audio pass.
REVIEW_REFERENCE_VERSION = 'UFS_REVIEW_REFERENCE_V1'
REVIEW_STAGES = {'VIDEO_QC': ('qc', 'continuity'), 'EVIDENCE_EDITOR': ('edit',)}


def review_reference(owner, task):
    require(task in REVIEW_STAGES, 'RECIPE_REVIEW_TASK')
    version = owner.get('ufs_review_reference_version')
    if version is None:
        return None
    require(version == REVIEW_REFERENCE_VERSION, 'RECIPE_REVIEW_VERSION')
    require(owner.get('ufs_media_reference_version') == MEDIA_REFERENCE_VERSION
            and owner.get('ufs_production_reference_version') == PRODUCTION_REFERENCE_VERSION,
            'RECIPE_REVIEW_OWNER')
    plan = owner.get('ufs_recipe_plan')
    require(isinstance(plan, dict), 'RECIPE_REVIEW_OWNER')
    author_documents(plan)
    refs = {}
    for stage in REVIEW_STAGES[task]:
        ref = stage_reference(plan, stage)
        refs[stage] = {'guidance_en': ref['contract']['guidance_en'],
                       'reference_sha256': ref['sha256']}
    body = {'schema': REVIEW_REFERENCE_VERSION, 'task': task,
            'recipe_id': plan['recipe_id'], 'recipe_plan_sha256': plan['sha256'],
            'stage_guidance': refs, 'policy': COMMON_CRAFT_POLICY,
            'evidence_policy': 'Never infer an observation from recipe guidance. Preserve locked story, dialogue and technical evidence. Existing evidence-based cut and validation rules take precedence.',
            'dispatch_authorized': False}
    require(len(json.dumps(body, ensure_ascii=False, allow_nan=False).encode('utf-8')) <= 16000,
            'RECIPE_REVIEW_REFERENCE_LIMIT')
    return dict(body, sha256=digest(body))


def review_reference_for_project(store, pid, task):
    from .cp07_studio_candidate import owner_path, read_owner
    from . import gpt_gateway_link as link
    home = store.path.parent
    marker = owner_path(home, pid)
    if not marker.is_file():
        return None
    candidate = link.load(marker)
    if 'ufs_review_reference_version' not in candidate:
        return None
    return review_reference(read_owner(home, pid), task)


def read_pinned_bundle(path):
    """Read the approved ZIP only; bounded read, no extraction or activation."""
    with open(path, 'rb') as source:
        raw = source.read(MAX_ARCHIVE + 1)
    require(len(raw) <= MAX_ARCHIVE, 'RECIPE_BUNDLE_SIZE')
    audit_bundle(raw)
    return raw


# AUTO resolves one catalog mechanism, never a new A recipe, duration or policy.
def apply_auto_selection(plan, response):
    stage_reference(plan, 'concept')  # verifies the complete unresolved plan hash
    choice = plan['catalog_selection']
    require(choice['state']=='AI_PROPOSAL_REQUIRED' and choice['selected'] is None
            and plan['recipe_id']!='GENERAL_FILM', 'RECIPE_AUTO_NOT_REQUIRED')
    require(isinstance(response, dict) and set(response)==
            {'recipe_id','selection_input_sha256','selected_id','reason'}
            and response['recipe_id']==plan['recipe_id']
            and response['selection_input_sha256']==plan['sha256']
            and isinstance(response['selected_id'],str)
            and isinstance(response['reason'],str) and 0<len(response['reason'].strip())<=2000,
            'RECIPE_AUTO_RESPONSE')
    rows=[x for x in choice['choices'] if x['id']==response['selected_id']]
    require(len(rows)==1, 'RECIPE_AUTO_OUTSIDE_CATALOG')
    body=deepcopy({k:v for k,v in plan.items() if k!='sha256'})
    body['catalog_selection']={'state':'AI_SELECTED','selected':deepcopy(rows[0]),'choices':[]}
    body['auto_selection']={'source_plan_sha256':plan['sha256'],
                            'original_choice':deepcopy(choice), 'response':deepcopy(response)}
    return dict(body,sha256=digest(body))


def verify_auto_selection(plan):
    require(plan['catalog_selection']['state']=='AI_SELECTED', 'RECIPE_AUTO_NOT_SELECTED')
    evidence=plan.get('auto_selection')
    require(isinstance(evidence,dict) and set(evidence)==
            {'source_plan_sha256','original_choice','response'}, 'RECIPE_AUTO_EVIDENCE')
    original=deepcopy({k:v for k,v in plan.items() if k not in ('sha256','auto_selection')})
    original['catalog_selection']=deepcopy(evidence['original_choice'])
    original['sha256']=digest(original)
    require(original['sha256']==evidence['source_plan_sha256'], 'RECIPE_AUTO_SOURCE_HASH')
    require(apply_auto_selection(original,evidence['response'])==plan, 'RECIPE_AUTO_PLAN_HASH')
    return original
