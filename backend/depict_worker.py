"""Isolated RDKit 2D SMILES-to-SVG depiction worker."""
from __future__ import annotations
import json
import sys


def depict_batch(smiles_list, width: int, height: int) -> list[dict]:
    from rdkit import Chem, RDLogger
    from rdkit.Chem.Draw import rdMolDraw2D

    RDLogger.DisableLog('rdApp.*')
    results = []
    for raw in smiles_list:
        if not isinstance(raw, str) or not raw.strip():
            results.append({'ok': False, 'svg': None, 'error': 'Empty SMILES'})
            continue
        mol = Chem.MolFromSmiles(raw.strip())
        if mol is None:
            results.append({'ok': False, 'svg': None, 'error': 'Unrecognized SMILES'})
            continue
        try:
            try:
                rdMolDraw2D.PrepareMolForDrawing(mol)
            except Exception:
                rdMolDraw2D.PrepareMolForDrawing(mol, kekulize=False)
            drawer = rdMolDraw2D.MolDraw2DSVG(width, height)
            drawer.DrawMolecule(mol)
            drawer.FinishDrawing()
            results.append({'ok': True, 'svg': drawer.GetDrawingText(), 'error': None})
        except Exception:
            results.append({'ok': False, 'svg': None, 'error': '2D drawing failed'})
    return results


def _run_daemon() -> int:
    # Pre-import RDKit once on startup
    from rdkit import Chem, RDLogger  # noqa: F401
    from rdkit.Chem.Draw import rdMolDraw2D  # noqa: F401
    RDLogger.DisableLog('rdApp.*')
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
            items = depict_batch(
                payload.get('smiles', []),
                int(payload.get('width', 260)),
                int(payload.get('height', 180)),
            )
            resp = {'ok': True, 'data': {'items': items}}
        except Exception as exc:
            resp = {'ok': False, 'error': f'{type(exc).__name__}: {exc}'}
        sys.stdout.write(json.dumps(resp, separators=(',', ':')) + '\n')
        sys.stdout.flush()
    return 0


def main() -> int:
    if '--daemon' in sys.argv:
        return _run_daemon()
    try:
        payload = json.loads(sys.stdin.read() or '{}')
        items = depict_batch(
            payload.get('smiles', []),
            int(payload.get('width', 260)),
            int(payload.get('height', 180)),
        )
    except Exception as exc:
        sys.stderr.write(f'{type(exc).__name__}: {exc}\n')
        return 1
    sys.stdout.write(json.dumps({'items': items}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
