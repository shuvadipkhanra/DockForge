"""Inert stubs: a failing existing processing step must never report success."""
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from backend.engine.prep import PrepError, smiles_records_to_sdf


@pytest.mark.parametrize('failure', ['exception', 'nonzero'])
def test_existing_processing_failure_is_explicit(monkeypatch, failure):
    writer = Mock()
    # Simulate only an opaque output write, without any molecular operation.
    def factory(buf):
        writer.write.side_effect = lambda _: buf.write('inert output')
        return writer
    obj = Mock()
    step = Mock(side_effect=RuntimeError('/private/path') if failure == 'exception' else None,
                return_value=1)
    chem = SimpleNamespace(SDWriter=factory, MolFromSmiles=lambda _: obj, AddHs=lambda x: x)
    chem.AllChem = SimpleNamespace(ETKDGv3=SimpleNamespace, EmbedMolecule=lambda *_: 0,
                                  MMFFHasAllMoleculeParams=lambda _: True,
                                  MMFFOptimizeMolecule=step)
    monkeypatch.setitem(sys.modules, 'rdkit', SimpleNamespace(Chem=chem))
    monkeypatch.setitem(sys.modules, 'rdkit.Chem', chem)
    with pytest.raises(PrepError, match='record 1') as error:
        smiles_records_to_sdf([{'name': 'synthetic', 'smiles': 'opaque'}])
    assert '/private/path' not in str(error.value)
    writer.write.assert_not_called()
    writer.close.assert_called_once()
