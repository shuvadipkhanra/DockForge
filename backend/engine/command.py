"""Command construction: argument lists only, from a closed allowlist."""
import hashlib
import json
from pathlib import Path
import re

from backend.engine.spec import format_number

OUTPUT_NAME = 'docked.sdf.gz'
PATH_FLAGS = frozenset({'-r', '-l', '-o', '--autobox_ligand', '--flexdist_ligand'})
SIGNED_NUMBER_FLAGS = frozenset({'--center_x', '--center_y', '--center_z'})
ALLOWED_FLAGS = frozenset({
    '-r', '-l', '-o',
    '--autobox_ligand', '--autobox_add',
    '--center_x', '--center_y', '--center_z',
    '--size_x', '--size_y', '--size_z',
    '--exhaustiveness', '--num_modes', '--scoring',
    '--cnn_scoring', '--cnn', '--pose_sort_order', '--seed',
    '--flexres', '--flexdist', '--flexdist_ligand', '--flex_max',
    '--no_gpu', '--cpu', '--minimize', '--score_only',
})
BOOL_FLAGS = frozenset({'--no_gpu', '--minimize', '--score_only'})
VALUE_FLAGS = ALLOWED_FLAGS - BOOL_FLAGS
SIGNED_NUM_RE = re.compile(r'^-?\d+(?:\.\d+)?$')


class CommandError(ValueError):
    pass


def output_path(job_dir):
    return Path(job_dir) / 'output' / OUTPUT_NAME


def build_argv(binary, job_dir, spec):
    job = Path(job_dir)
    inputs = job / 'inputs'
    argv = [
        str(binary),
        '-r', str(inputs / spec.files['receptor'].stored_name),
        '-l', str(inputs / spec.files['ligand'].stored_name),
    ]
    if spec.box is not None:
        argv += [
            '--center_x', format_number(spec.box['center_x']),
            '--center_y', format_number(spec.box['center_y']),
            '--center_z', format_number(spec.box['center_z']),
            '--size_x', format_number(spec.box['size_x']),
            '--size_y', format_number(spec.box['size_y']),
            '--size_z', format_number(spec.box['size_z']),
        ]
    elif 'autobox_ligand' in spec.files:
        argv += ['--autobox_ligand', str(inputs / spec.files['autobox_ligand'].stored_name)]
        if spec.autobox_add is not None:
            argv += ['--autobox_add', format_number(spec.autobox_add)]

    if spec.exhaustiveness is not None:
        argv += ['--exhaustiveness', format_number(spec.exhaustiveness)]
    if spec.num_modes is not None:
        argv += ['--num_modes', format_number(spec.num_modes)]
    if spec.scoring is not None and spec.scoring != 'default':
        argv += ['--scoring', spec.scoring]
    if spec.cnn_scoring is not None:
        argv += ['--cnn_scoring', spec.cnn_scoring]
    if spec.cnn is not None and spec.cnn != 'default':
        argv += ['--cnn', spec.cnn]
    if spec.pose_sort_order is not None:
        argv += ['--pose_sort_order', spec.pose_sort_order]
    if spec.seed is not None:
        argv += ['--seed', format_number(spec.seed)]
    if spec.flexres is not None:
        argv += ['--flexres', spec.flexres]
    if spec.flexdist is not None and 'autobox_ligand' in spec.files:
        argv += [
            '--flexdist', format_number(spec.flexdist),
            '--flexdist_ligand', str(inputs / spec.files['autobox_ligand'].stored_name),
        ]
    if spec.flex_max is not None:
        argv += ['--flex_max', format_number(spec.flex_max)]
    if spec.device == 'cpu':
        argv += ['--no_gpu']
    if spec.cpu_threads is not None:
        argv += ['--cpu', format_number(spec.cpu_threads)]
    if spec.run_mode == 'minimize':
        argv += ['--minimize']
    elif spec.run_mode == 'score_only':
        argv += ['--score_only']

    argv += ['-o', str(output_path(job))]
    check_argv(argv, binary, job)
    return argv


def check_argv(argv, binary, job_dir):
    """Defense in depth: re-verify any argument list before it is executed."""
    if not isinstance(argv, list) or not all(isinstance(item, str) for item in argv):
        raise CommandError('Argument list must contain only strings')
    if not argv or argv[0] != str(binary):
        raise CommandError('First argument must be the pinned binary')
    root = str(Path(job_dir)) + '/'
    index = 1
    while index < len(argv):
        flag = argv[index]
        if flag not in ALLOWED_FLAGS:
            raise CommandError('Flag not allowed')
        if flag in BOOL_FLAGS:
            index += 1
            continue
        if index + 1 >= len(argv):
            raise CommandError('Flag without value')
        value = argv[index + 1]
        if '\x00' in value:
            raise CommandError('Unsafe value')
        if flag in SIGNED_NUMBER_FLAGS:
            if not SIGNED_NUM_RE.match(value):
                raise CommandError('Unsafe coordinate value')
        elif value.startswith('-'):
            raise CommandError('Unsafe value')
        if flag in PATH_FLAGS and not value.startswith(root):
            raise CommandError('Path outside the job directory')
        index += 2


def argv_digest(argv):
    return hashlib.sha256(json.dumps(argv, separators=(',', ':')).encode('utf-8')).hexdigest()
