"""Qualification hygiene regression tests using only temporary inert files."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

APP = Path(__file__).resolve().parents[2]


class QualificationHygieneTests(unittest.TestCase):
    def test_review_subprocess_does_not_generate_bytecode(self):
        with tempfile.TemporaryDirectory(prefix='GS23A isolation ') as directory:
            root = Path(directory)
            (root / 'probe.py').write_text('value = 7\n', encoding='utf-8')
            env = dict(os.environ, CONDA_DEFAULT_ENV='gnina-studio', CONDA_PREFIX=sys.prefix,
                       PYTHONDONTWRITEBYTECODE='1')
            result = subprocess.run(['bash', '-c', 'source "$1"; review_python -c "$2"',
                                     'probe', str(APP / 'scripts/review-python.sh'),
                                     'import probe,sys; assert probe.value==7; assert sys.flags.ignore_environment; assert sys.dont_write_bytecode'],
                                    cwd=root, env=env, capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertFalse((root / '__pycache__').exists())

    def test_exact_inventory_rejects_subprocess_generated_cache(self):
        # A miniature exact distribution with an intentional cache-producing control.
        with tempfile.TemporaryDirectory(prefix='GS23A inventory ') as directory:
            root = Path(directory)
            (root / 'release').mkdir()
            module = root / 'probe.py'
            module.write_text('value = 7\n', encoding='utf-8')
            digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
            index = root / 'release/source-inventory.tsv'
            index.write_text(f'path\tbytes\tsha256\tstatus\nprobe.py\t{module.stat().st_size}\t{digest(module)}\tunchanged\n', encoding='utf-8')
            (root / 'SHA256SUMS').write_text(f'{digest(module)}  probe.py\n{digest(index)}  release/source-inventory.tsv\n', encoding='utf-8')
            command = [sys.executable, '-E', '-B', '-s', str(APP / 'distribution/tests/test_manifest.py'), str(root)]
            first = subprocess.run(command, capture_output=True, text=True, timeout=20)
            self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
            subprocess.run([sys.executable, '-E', '-s', '-c', 'import probe'], cwd=root, check=True, timeout=20)
            self.assertTrue(list(root.glob('__pycache__/*.pyc')))
            failed = subprocess.run(command, capture_output=True, text=True, timeout=20)
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn('__pycache__', failed.stdout + failed.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=2)
