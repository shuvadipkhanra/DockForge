"""Optional 3D ligand preparation from SMILES/CSV records using RDKit."""
import io

MAX_SMILES_RECORDS = 500
MAX_SMILES_LENGTH = 512
MAX_NAME_LENGTH = 120


class PrepError(ValueError):
    """Raised when SMILES-to-3D preparation cannot be completed safely."""


def smiles_records_to_sdf(records: list[dict]) -> bytes:
    """Convert validated [{name, smiles}, ...] records into a 3D SDF byte payload."""
    if not isinstance(records, list) or not records:
        raise PrepError('smiles_records must be a non-empty list')
    if len(records) > MAX_SMILES_RECORDS:
        raise PrepError(f'smiles_records exceeds maximum of {MAX_SMILES_RECORDS} molecules per run')
    try:
        from rdkit import Chem
        from rdkit.Chem import AllChem
    except ImportError as exc:
        raise PrepError(
            'RDKit is required to dock SMILES or CSV libraries directly. '
            'Install rdkit in the gnina-studio environment or upload 3D .sdf/.mol/.mol2 files.'
        ) from exc

    buf = io.StringIO()
    writer = Chem.SDWriter(buf)
    written = 0
    try:
        for idx, item in enumerate(records, start=1):
            if not isinstance(item, dict):
                raise PrepError(f'SMILES record {idx} must be an object')
            smiles = str(item.get('smiles', '')).strip()
            name = str(item.get('name', '')).strip() or f'mol_{idx}'
            if not smiles or len(smiles) > MAX_SMILES_LENGTH:
                raise PrepError(f'SMILES record {idx} ("{name}") has missing or overly long SMILES')
            if len(name) > MAX_NAME_LENGTH or any(ch in name for ch in '\r\n\x00'):
                raise PrepError(f'SMILES record {idx} has an invalid molecule name')
            mol = Chem.MolFromSmiles(smiles)
            if mol is None:
                raise PrepError(f'Invalid SMILES at record {idx} ("{name}")')
            mol = Chem.AddHs(mol)
            params = AllChem.ETKDGv3()
            params.randomSeed = 42
            status = AllChem.EmbedMolecule(mol, params)
            if status != 0:
                params.useRandomCoords = True
                status = AllChem.EmbedMolecule(mol, params)
            if status != 0:
                raise PrepError(f'Could not generate 3D coordinates for record {idx} ("{name}")')
            try:
                if AllChem.MMFFHasAllMoleculeParams(mol):
                    status = AllChem.MMFFOptimizeMolecule(mol, maxIters=200)
                else:
                    status = AllChem.UFFOptimizeMolecule(mol, maxIters=200)
            except Exception:
                raise PrepError(f'Processing failed at record {idx}; no partial output accepted') from None
            if status != 0:
                raise PrepError(f'Processing failed at record {idx}; no partial output accepted')
            mol.SetProp('_Name', name)
            mol.SetProp('Input_SMILES', smiles)
            writer.write(mol)
            written += 1
    finally:
        writer.close()
    sdf_bytes = buf.getvalue().encode('utf-8')
    if written == 0 or not sdf_bytes.strip():
        raise PrepError('No valid 3D molecules were generated from SMILES records')
    return sdf_bytes
