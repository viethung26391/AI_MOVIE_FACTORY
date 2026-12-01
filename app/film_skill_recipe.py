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
