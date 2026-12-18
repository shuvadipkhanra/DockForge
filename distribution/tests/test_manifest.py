"""Distribution-only check. Run against a freshly extracted application directory."""
import csv
import hashlib
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INDEX = 'release/source-inventory.tsv'
MANIFEST = 'SHA256SUMS'

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def payload():
    return {p.relative_to(ROOT).as_posix(): p for p in ROOT.rglob('*') if p.is_file()}

class DistributionInventoryTests(unittest.TestCase):
    def test_inventory_exact(self):
        files = payload()
        with (ROOT / INDEX).open(newline='', encoding='utf-8') as stream:
            rows = list(csv.DictReader(stream, delimiter='\t'))
        names = [r['path'] for r in rows]
        self.assertEqual(len(names), len(set(names)), 'Duplicate inventory path')
        expected = set(files) - {INDEX, MANIFEST}
        mismatches = []
        for row in rows:
            path = files.get(row['path'])
            if path is None or str(path.stat().st_size) != row['bytes'] or digest(path) != row['sha256']:
                mismatches.append(row['path'])
        self.assertEqual((sorted(expected - set(names)), sorted(set(names) - expected), mismatches), ([], [], []))

    def test_manifest_exact(self):
        files = payload()
        lines = (ROOT / MANIFEST).read_text(encoding='utf-8').splitlines()
        entries = [line.split('  ', 1) for line in lines]
        entries = [(name.removeprefix('./'), sha) for sha, name in entries]
        self.assertEqual(len(entries), len(dict(entries)), 'Duplicate manifest path')
        self.assertEqual(set(dict(entries)), set(files) - {MANIFEST})
        self.assertEqual([name for name, sha in entries if digest(files[name]) != sha], [])

if __name__ == '__main__':
    # Parse the optional standalone root only here; never consume pytest arguments.
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', nargs='?', type=Path, default=ROOT)
    args, unittest_args = parser.parse_known_args()
    ROOT = args.root.resolve()
    unittest.main(argv=[sys.argv[0], *unittest_args], verbosity=2)
