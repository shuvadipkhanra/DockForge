"""Job request validation. Closed allowlist; no CPU option exists by design (D4)."""
import base64
from dataclasses import dataclass
import hashlib
import math
import re
from uuid import UUID

from backend.engine.prep import PrepError, smiles_records_to_sdf

NAME_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$')
FLEXRES_RE = re.compile(r'^[A-Za-z0-9]:\d+(?:,[A-Za-z0-9]:\d+)*$')
MAX_INPUT_BYTES = 7 * 1024 * 1024
ROLE_EXTENSIONS = {
    'receptor': ('.pdb', '.pdb.gz', '.pdbqt', '.cif', '.mmcif'),
    'ligand': ('.sdf', '.sdf.gz', '.mol', '.mol2', '.pdbqt', '.pdb'),
    'autobox_ligand': ('.sdf', '.sdf.gz', '.mol', '.mol2', '.pdb', '.pdbqt'),
}
STORED_STEM = {'receptor': 'receptor', 'ligand': 'ligand', 'autobox_ligand': 'autobox'}
CNN_SCORING = ('none', 'rescore', 'refinement', 'all')
SCORING_FUNCTIONS = ('default', 'vinardo')
CNN_MODELS = (
    'default', 'default1.0', 'crossdock_default2018', 'dense',
    'fast', 'general_default2018', 'redock_default2018',
)
POSE_SORT_ORDERS = ('CNNscore', 'CNNaffinity', 'Energy')
DEVICE_MODES = ('gpu', 'cpu')
ENGINES = ('gnina', 'vina')
RUN_MODES = ('dock', 'minimize', 'score_only')
CPU_THREADS_RANGE = (1, 64)
EXHAUSTIVENESS_RANGE = (1, 64)
NUM_MODES_RANGE = (1, 100)
AUTOBOX_ADD_RANGE = (0, 20)
CENTER_RANGE = (-10000, 10000)
SIZE_RANGE = (0.1, 200)
SEED_RANGE = (0, 2147483647)
FLEXDIST_RANGE = (0.1, 15)
FLEX_MAX_RANGE = (1, 100)
REQUIRED = ('receptor',)
OPTIONAL = (
    'ligand', 'smiles_records', 'autobox_ligand', 'box',
    'autobox_add', 'exhaustiveness', 'num_modes', 'scoring',
    'cnn_scoring', 'cnn', 'pose_sort_order', 'seed',
    'flexres', 'flexdist', 'flex_max', 'project_id',
    'device', 'cpu_threads', 'engine', 'run_mode', 'prep_audit',
)
BOX_KEYS = ('center_x', 'center_y', 'center_z', 'size_x', 'size_y', 'size_z')
MAX_B64_CHARS = 4 * ((MAX_INPUT_BYTES + 2) // 3) + 4


class SpecError(ValueError):
    """Invalid job request; the message is safe to return to the client."""


@dataclass(frozen=True)
class InputFile:
    role: str
    original_name: str
    stored_name: str
    data: bytes
    sha256: str


@dataclass(frozen=True)
class JobSpec:
    files: dict
    autobox_add: object = None      # None, int or float
    exhaustiveness: object = None   # None or int
    cnn_scoring: object = None      # None or str
    box: object = None              # None or dict of 6 floats
    num_modes: object = None        # None or int
    scoring: object = None          # None or str
    cnn: object = None              # None or str
    pose_sort_order: object = None  # None or str
    seed: object = None             # None or int
    flexres: object = None          # None or str
    flexdist: object = None         # None or float
    flex_max: object = None         # None or int
    project_id: object = None       # None or canonical UUID str
    device: object = None           # None ('gpu' default), 'gpu', or 'cpu'
    cpu_threads: object = None      # None or int
    engine: object = None           # None ('gnina' default), 'gnina', or 'vina'
    run_mode: object = None         # None ('dock' default), 'dock', 'minimize', or 'score_only'
    prep_audit: object = None       # None or bounded Strucora preparation audit dict

    def public(self):
        out = {
            'autobox_add': self.autobox_add,
            'exhaustiveness': self.exhaustiveness,
            'cnn_scoring': self.cnn_scoring,
        }
        for key in ('box', 'num_modes', 'scoring', 'cnn', 'pose_sort_order', 'seed', 'flexres', 'flexdist', 'flex_max', 'project_id', 'device', 'cpu_threads', 'engine', 'run_mode', 'prep_audit'):
            val = getattr(self, key)
            if val is not None:
                out[key] = val
        return out


def format_number(value):
    if isinstance(value, int):
        return str(value)
    text = format(value, '.3f').rstrip('0').rstrip('.')
    if text in ('', '-0'):
        return '0'
    return text


def _number(value, label, bounds, integer):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SpecError(f'{label} must be a number')
    if integer and not isinstance(value, int):
        raise SpecError(f'{label} must be a whole number')
    if isinstance(value, float) and not math.isfinite(value):
        raise SpecError(f'{label} must be finite')
    if not bounds[0] <= value <= bounds[1]:
        raise SpecError(f'{label} must be between {bounds[0]} and {bounds[1]}')
    return value


def _file(role, value):
    if not isinstance(value, dict) or set(value) != {'name', 'data_base64'}:
        raise SpecError(f'{role} must be an object with name and data_base64')
    name, payload = value['name'], value['data_base64']
    if not isinstance(name, str) or not NAME_RE.match(name):
        raise SpecError(f'{role} name must be 1-64 characters: letters, digits, dot, dash, underscore')
    lowered = name.lower()
    extension = next((e for e in sorted(ROLE_EXTENSIONS[role], key=len, reverse=True) if lowered.endswith(e)), None)
    if extension is None:
        raise SpecError(f'{role} must end with one of: ' + ', '.join(ROLE_EXTENSIONS[role]))
    if not isinstance(payload, str) or len(payload) > MAX_B64_CHARS:
        raise SpecError(f'{role} data is missing or too large')
    try:
        data = base64.b64decode(payload, validate=True)
    except (ValueError, TypeError):
        raise SpecError(f'{role} data is not valid base64') from None
    if not data or len(data) > MAX_INPUT_BYTES:
        raise SpecError(f'{role} must be 1 byte to {MAX_INPUT_BYTES // (1024 * 1024)} MiB')
    if extension.endswith('.gz'):
        if data[:2] != b'\x1f\x8b':
            raise SpecError(f'{role} is not gzip data')
    elif b'\x00' in data:
        raise SpecError(f'{role} must be a text file')
    stored = STORED_STEM[role] + extension
    return InputFile(role, name, stored, data, hashlib.sha256(data).hexdigest())


def _box(value):
    if not isinstance(value, dict) or set(value) != set(BOX_KEYS):
        raise SpecError('box must be an object with center_x, center_y, center_z, size_x, size_y, size_z')
    parsed = {}
    for key in ('center_x', 'center_y', 'center_z'):
        parsed[key] = _number(value[key], key, CENTER_RANGE, False)
    for key in ('size_x', 'size_y', 'size_z'):
        parsed[key] = _number(value[key], key, SIZE_RANGE, False)
    return parsed


def parse_request(value):
    """Validate a decoded JSON object. Unknown keys are rejected."""
    if not isinstance(value, dict):
        raise SpecError('Request must be a JSON object')
    unknown = set(value) - set(REQUIRED) - set(OPTIONAL)
    if unknown:
        raise SpecError('Unsupported field in request')
    if 'receptor' not in value:
        raise SpecError('Missing required field: receptor')

    has_ligand = 'ligand' in value and value['ligand'] is not None
    has_smiles = 'smiles_records' in value and value['smiles_records'] is not None
    if not has_ligand and not has_smiles:
        raise SpecError('Missing required field: ligand (or smiles_records)')
    if has_ligand and has_smiles:
        raise SpecError('Provide either ligand or smiles_records, not both')

    has_autobox = 'autobox_ligand' in value and value['autobox_ligand'] is not None
    has_box = 'box' in value and value['box'] is not None
    if not has_autobox and not has_box:
        raise SpecError('Missing required field: autobox_ligand (or manual box)')

    files = {'receptor': _file('receptor', value['receptor'])}
    if has_ligand:
        files['ligand'] = _file('ligand', value['ligand'])
    else:
        try:
            sdf_data = smiles_records_to_sdf(value['smiles_records'])
        except PrepError as exc:
            raise SpecError(str(exc)) from None
        if len(sdf_data) > MAX_INPUT_BYTES:
            raise SpecError(f'Prepared SMILES SDF exceeds {MAX_INPUT_BYTES // (1024 * 1024)} MiB limit')
        files['ligand'] = InputFile(
            'ligand', 'prepared_smiles.sdf', 'ligand.sdf',
            sdf_data, hashlib.sha256(sdf_data).hexdigest(),
        )

    if has_autobox:
        files['autobox_ligand'] = _file('autobox_ligand', value['autobox_ligand'])

    box = _box(value['box']) if has_box else None
    add = value.get('autobox_add')
    exhaust = value.get('exhaustiveness')
    num_modes = value.get('num_modes')
    scoring = value.get('scoring')
    cnn = value.get('cnn_scoring')
    cnn_model = value.get('cnn')
    sort_order = value.get('pose_sort_order')
    seed = value.get('seed')
    flexres = value.get('flexres')
    flexdist = value.get('flexdist')
    flex_max = value.get('flex_max')
    project_id_val = value.get('project_id')
    device = value.get('device')
    cpu_threads = value.get('cpu_threads')
    engine = value.get('engine')
    run_mode = value.get('run_mode')

    if 'autobox_add' in value:
        add = _number(add, 'autobox_add', AUTOBOX_ADD_RANGE, False)
    if 'exhaustiveness' in value:
        exhaust = _number(exhaust, 'exhaustiveness', EXHAUSTIVENESS_RANGE, True)
    if 'num_modes' in value:
        num_modes = _number(num_modes, 'num_modes', NUM_MODES_RANGE, True)
    if 'scoring' in value:
        if not isinstance(scoring, str) or scoring not in SCORING_FUNCTIONS:
            raise SpecError('scoring must be one of: ' + ', '.join(SCORING_FUNCTIONS))
    if 'cnn_scoring' in value:
        if not isinstance(cnn, str) or cnn not in CNN_SCORING:
            raise SpecError('cnn_scoring must be one of: ' + ', '.join(CNN_SCORING))
    if 'cnn' in value:
        if not isinstance(cnn_model, str) or cnn_model not in CNN_MODELS:
            raise SpecError('cnn must be one of: ' + ', '.join(CNN_MODELS))
    if 'pose_sort_order' in value:
        if not isinstance(sort_order, str) or sort_order not in POSE_SORT_ORDERS:
            raise SpecError('pose_sort_order must be one of: ' + ', '.join(POSE_SORT_ORDERS))
    if 'seed' in value:
        seed = _number(seed, 'seed', SEED_RANGE, True)
    if 'flexres' in value:
        if not isinstance(flexres, str) or len(flexres) > 512 or not FLEXRES_RE.match(flexres):
            raise SpecError('flexres must be a comma-separated list of chain:residue entries (e.g. A:123,A:124)')
    if 'flexdist' in value:
        flexdist = _number(flexdist, 'flexdist', FLEXDIST_RANGE, False)
        if not has_autobox:
            raise SpecError('flexdist requires an autobox_ligand reference structure')
    if 'flex_max' in value:
        flex_max = _number(flex_max, 'flex_max', FLEX_MAX_RANGE, True)
    if 'project_id' in value and project_id_val is not None:
        try:
            if not isinstance(project_id_val, str) or str(UUID(project_id_val)) != project_id_val:
                raise ValueError()
        except (ValueError, TypeError):
            raise SpecError('project_id must be a canonical UUID') from None
    if 'device' in value and device is not None:
        if not isinstance(device, str) or device not in DEVICE_MODES:
            raise SpecError('device must be one of: ' + ', '.join(DEVICE_MODES))
    if 'cpu_threads' in value and cpu_threads is not None:
        cpu_threads = _number(cpu_threads, 'cpu_threads', CPU_THREADS_RANGE, True)
    if 'engine' in value and engine is not None:
        if not isinstance(engine, str) or engine not in ENGINES:
            raise SpecError('engine must be one of: ' + ', '.join(ENGINES))
    if 'run_mode' in value and run_mode is not None:
        if not isinstance(run_mode, str) or run_mode not in RUN_MODES:
            raise SpecError('run_mode must be one of: ' + ', '.join(RUN_MODES))
    prep_audit = value.get('prep_audit')
    if 'prep_audit' in value and prep_audit is not None:
        if not isinstance(prep_audit, dict):
            raise SpecError('prep_audit must be a JSON object')
        import json as _json
        try:
            _enc = _json.dumps(prep_audit, separators=(',', ':')).encode('utf-8')
        except (TypeError, ValueError):
            raise SpecError('prep_audit must be JSON-serializable') from None
        if len(_enc) > 65536:
            raise SpecError('prep_audit exceeds 64 KiB limit')

    return JobSpec(
        files=files,
        autobox_add=add,
        exhaustiveness=exhaust,
        cnn_scoring=cnn,
        box=box,
        num_modes=num_modes,
        scoring=scoring,
        cnn=cnn_model,
        pose_sort_order=sort_order,
        seed=seed,
        flexres=flexres,
        flexdist=flexdist,
        flex_max=flex_max,
        project_id=project_id_val,
        device=device,
        cpu_threads=cpu_threads,
        engine=engine,
        run_mode=run_mode,
        prep_audit=prep_audit,
    )
