"""Regression for import-safe inventory root selection; no application writes."""
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

class InventoryInvocationTests(unittest.TestCase):
    def test_import_preserves_pytest_arguments_and_detects_application_root(self):
        script = Path(__file__).with_name('test_manifest.py')
        spec = importlib.util.spec_from_file_location('inventory_under_test', script)
        module = importlib.util.module_from_spec(spec)
        argv = ['pytest', '-q', 'distribution/tests/test_manifest.py']
        with patch.object(sys, 'argv', argv.copy()):
            spec.loader.exec_module(module)
            self.assertEqual(sys.argv, argv)
            self.assertEqual(module.ROOT, script.resolve().parents[2])

if __name__ == '__main__':
    unittest.main(verbosity=2)
