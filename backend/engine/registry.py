"""Docking engine catalog and runtime binary discovery."""
from __future__ import annotations

from pathlib import Path
import shutil


ENGINE_CATALOG = (
    {
        'id': 'gnina',
        'label': 'GNINA',
        'binary_name': 'gnina',
        'description': 'Deep-learning CNN + empirical scoring (GPU/CPU)',
        'default_rank_metric': 'CNNscore',
        'capabilities': {
            'cnn_scoring': True,
            'autobox': True,
            'gpu': True,
            'flexible_residues': True,
            'needs_pdbqt': False,
        },
    },
    {
        'id': 'vina',
        'label': 'AutoDock Vina',
        'binary_name': 'vina',
        'description': 'Classic empirical Vina / Vinardo scoring (CPU)',
        'default_rank_metric': 'Energy',
        'capabilities': {
            'cnn_scoring': False,
            'autobox': True,  # Computed in Python from reference ligand
            'gpu': False,
            'flexible_residues': False,
            'needs_pdbqt': True,
        },
    },
    {
        'id': 'smina',
        'label': 'smina',
        'binary_name': 'smina',
        'description': 'AutoDock Vina fork with native SDF/MOL2 and custom scoring',
        'default_rank_metric': 'Energy',
        'capabilities': {
            'cnn_scoring': False,
            'autobox': True,
            'gpu': False,
            'flexible_residues': True,
            'needs_pdbqt': False,
        },
    },
    {
        'id': 'qvina2',
        'label': 'QuickVina 2',
        'binary_name': 'qvina2',
        'description': 'Accelerated Vina search heuristic (CPU)',
        'default_rank_metric': 'Energy',
        'capabilities': {
            'cnn_scoring': False,
            'autobox': True,
            'gpu': False,
            'flexible_residues': False,
            'needs_pdbqt': True,
        },
    },
)

SUPPORTED_EXECUTION_ENGINES = frozenset({'gnina', 'vina'})


def discover_engines(gnina_binary: str | Path | None = None) -> dict:
    """Return installed docking engines, helper tools, and readiness flags."""
    obabel_path = shutil.which('obabel')
    engines = []
    for meta in ENGINE_CATALOG:
        eid = meta['id']
        if eid == 'gnina' and gnina_binary:
            p = Path(gnina_binary)
            bin_path = str(p) if p.is_file() else None
        else:
            bin_path = shutil.which(meta['binary_name'])

        installed = bool(bin_path)
        needs_pdbqt = bool(meta['capabilities']['needs_pdbqt'])
        implemented = eid in SUPPORTED_EXECUTION_ENGINES
        ready = installed and implemented and (bool(obabel_path) if needs_pdbqt else True)

        note = None
        if not installed:
            note = f"{meta['binary_name']} binary not found in PATH"
        elif not implemented:
            note = 'Binary detected; runner adapter planned in a future release'
        elif needs_pdbqt and not obabel_path:
            note = 'Requires Open Babel (obabel) for PDBQT conversion'

        engines.append({
            'id': eid,
            'label': meta['label'],
            'description': meta['description'],
            'default_rank_metric': meta['default_rank_metric'],
            'capabilities': dict(meta['capabilities']),
            'installed': installed,
            'implemented': implemented,
            'ready': ready,
            'binary': bin_path,
            'note': note,
        })

    default_engine = next((e['id'] for e in engines if e['ready']), 'gnina')
    return {
        'engines': engines,
        'default_engine': default_engine,
        'tools': {
            'obabel': obabel_path,
        },
    }
