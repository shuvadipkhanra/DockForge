"""Subprocess worker for Stage 0 RDKit ligand triage and 3D conformer generation."""
from __future__ import annotations
import json
import sys


def _evaluate_rdkit_triage(mol, prefilter):
    from rdkit.Chem import Descriptors, FilterCatalog, Lipinski, rdMolDescriptors

    mw = round(float(Descriptors.MolWt(mol)), 2)
    clogp = round(float(Descriptors.MolLogP(mol)), 2)
    hbd = int(Lipinski.NumHDonors(mol))
    hba = int(Lipinski.NumHAcceptors(mol))
    tpsa = round(float(rdMolDescriptors.CalcTPSA(mol)), 2)
    rotb = int(Lipinski.NumRotatableBonds(mol))

    pains_alert = ''
    try:
        params = FilterCatalog.FilterCatalogParams()
        params.AddCatalog(FilterCatalog.FilterCatalogParams.FilterCatalogs.PAINS)
        catalog = FilterCatalog.FilterCatalog(params)
        entry = catalog.GetFirstMatch(mol)
        if entry is not None:
            pains_alert = entry.GetDescription()
    except Exception:
        pains_alert = ''

    props = {
        'mw': mw,
        'clogp': clogp,
        'hbd': hbd,
        'hba': hba,
        'tpsa': tpsa,
        'rotatable_bonds': rotb,
        'pains_alert': pains_alert,
    }
    if not prefilter.get('enabled', False):
        return props, 'passed', ''

    reasons = []
    lipinski_violations = 0
    if mw > float(prefilter.get('max_mw', 500.0)):
        lipinski_violations += 1
    if clogp > float(prefilter.get('max_clogp', 5.0)):
        lipinski_violations += 1
    if hbd > int(prefilter.get('max_hbd', 5)):
        lipinski_violations += 1
    if hba > int(prefilter.get('max_hba', 10)):
        lipinski_violations += 1

    max_vio = int(prefilter.get('max_lipinski_violations', 1))
    if lipinski_violations > max_vio:
        reasons.append(f'Lipinski violations ({lipinski_violations} > {max_vio})')
    if tpsa > float(prefilter.get('max_tpsa', 140.0)):
        reasons.append(f'TPSA {tpsa} > {prefilter.get("max_tpsa", 140.0)}')
    if rotb > int(prefilter.get('max_rotatable_bonds', 10)):
        reasons.append(f'Rotatable bonds {rotb} > {prefilter.get("max_rotatable_bonds", 10)}')
    if prefilter.get('exclude_pains', True) and pains_alert:
        reasons.append(f'PAINS alert: {pains_alert}')

    if reasons:
        return props, 'filtered', '; '.join(reasons)
    return props, 'passed', ''


def _obabel_mol2_to_sdf(block: str) -> str:
    import shutil, subprocess
    obabel = shutil.which('obabel') or '/usr/bin/obabel'
    try:
        done = subprocess.run(
            [obabel, '-imol2', '-osdf'],
            input=block,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if done.returncode == 0 and done.stdout.strip():
            return done.stdout
    except Exception:
        pass
    return ''


def _parse_block_to_mol_and_sdf(Chem, name: str, block: str):
    if '@<TRIPOS>MOLECULE' in block:
        mol = Chem.MolFromMol2Block(block, sanitize=True, removeHs=False)
        if mol is None:
            mol = Chem.MolFromMol2Block(block, sanitize=False, removeHs=False)
            if mol is not None:
                try:
                    Chem.SanitizeMol(mol)
                except Exception:
                    mol = None
        if mol is None:
            converted = _obabel_mol2_to_sdf(block)
            if converted:
                mol = Chem.MolFromMolBlock(converted, sanitize=True, removeHs=False)
        if mol is None:
            return None, name, ''
        lines = block.splitlines()
        mol2_name = ''
        for i, ln in enumerate(lines):
            if ln.strip() == '@<TRIPOS>MOLECULE' and i + 1 < len(lines):
                cand = lines[i + 1].strip()
                if cand and not cand.startswith('#'):
                    mol2_name = cand[:120]
                break
        clean_name = mol2_name or (name if not name.startswith('#') else 'mol2_ligand')
        mol.SetProp('_Name', clean_name)
        sdf_out = Chem.MolToMolBlock(mol) + '\n$$$$\n'
        return mol, clean_name, sdf_out
    mol = Chem.MolFromMolBlock(block, sanitize=True, removeHs=False)
    return mol, name, block


def main() -> int:
    from rdkit import Chem
    from rdkit.Chem import AllChem

    payload = json.loads(sys.stdin.read())
    pf = payload.get('prefilter') or {'enabled': False}
    smiles_records = payload.get('smiles_records')
    sdf_blocks = payload.get('sdf_blocks')
    ligands = []

    if smiles_records:
        for idx, item in enumerate(smiles_records, start=1):
            smi = str(item.get('smiles', '')).strip()
            name = (str(item.get('name', '')).strip() or f'mol_{idx}')[:120]
            mol = Chem.MolFromSmiles(smi) if smi else None
            if mol is None:
                ligands.append({
                    'idx': idx, 'name': name, 'smiles': smi, 'sdf_text': '',
                    'triage_status': 'filtered', 'triage_reason': 'Invalid SMILES',
                    'mw': None, 'clogp': None, 'hbd': None, 'hba': None,
                    'tpsa': None, 'rotatable_bonds': None, 'pains_alert': '',
                })
                continue
            props, t_status, t_reason = _evaluate_rdkit_triage(mol, pf)
            sdf_block = ''
            if t_status == 'passed':
                mol3d = Chem.AddHs(mol)
                params = AllChem.ETKDGv3()
                params.randomSeed = 42
                rc = AllChem.EmbedMolecule(mol3d, params)
                if rc != 0:
                    params.useRandomCoords = True
                    rc = AllChem.EmbedMolecule(mol3d, params)
                if rc != 0:
                    t_status, t_reason = 'filtered', '3D conformer embedding failed'
                else:
                    try:
                        if AllChem.MMFFHasAllMoleculeParams(mol3d):
                            AllChem.MMFFOptimizeMolecule(mol3d, maxIters=200)
                        else:
                            AllChem.UFFOptimizeMolecule(mol3d, maxIters=200)
                    except Exception:
                        pass
                    mol3d.SetProp('_Name', name)
                    mol3d.SetProp('Input_SMILES', smi)
                    sdf_block = Chem.MolToMolBlock(mol3d) + '\n$$$$\n'
            ligands.append({
                'idx': idx, 'name': name, 'smiles': smi, 'sdf_text': sdf_block,
                'triage_status': t_status, 'triage_reason': t_reason,
                **props,
            })
    elif sdf_blocks:
        for idx, pair in enumerate(sdf_blocks, start=1):
            name, block = pair[0], pair[1]
            mol, clean_name, sdf_out = _parse_block_to_mol_and_sdf(Chem, name, block)
            if mol is None:
                fmt = 'MOL2' if '@<TRIPOS>MOLECULE' in block else 'SDF'
                ligands.append({
                    'idx': idx, 'name': clean_name, 'smiles': '', 'sdf_text': '',
                    'triage_status': 'filtered', 'triage_reason': f'Unparseable {fmt} molecule',
                    'mw': None, 'clogp': None, 'hbd': None, 'hba': None,
                    'tpsa': None, 'rotatable_bonds': None, 'pains_alert': '',
                })
                continue
            smi = Chem.MolToSmiles(Chem.RemoveHs(mol))
            props, t_status, t_reason = _evaluate_rdkit_triage(mol, pf)
            ligands.append({
                'idx': idx, 'name': clean_name, 'smiles': smi, 'sdf_text': sdf_out,
                'triage_status': t_status, 'triage_reason': t_reason,
                **props,
            })

    sys.stdout.write(json.dumps({'ligands': ligands}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
