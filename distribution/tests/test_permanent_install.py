"""Permanent installation tests use isolated user paths and inert stored records."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

APP = Path(__file__).resolve().parents[2]

class PermanentInstallationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='GS24A install ')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / 'extracted source'
        shutil.copytree(APP, self.source)
        self.home = self.root / 'home'; self.home.mkdir()
        self.data = self.home / 'local data'
        self.workspace = self.home / 'saved workspace'
        self.desktop = self.home / 'Desktop'
        self.bin = self.root / 'fake bin'; self.bin.mkdir()
        opener = self.bin / 'xdg-open'; opener.write_text('#!/bin/sh\nexit 0\n'); opener.chmod(0o700)
        self.env = dict(os.environ, HOME=str(self.home), XDG_DATA_HOME=str(self.data),
                        CONDA_DEFAULT_ENV='gnina-studio', CONDA_PREFIX=sys.prefix,
                        PATH=str(self.bin)+os.pathsep+os.environ['PATH'])
        self.target = self.data / 'gnina-studio/releases/1.2.1.dev0-GS25A-07'
        self.menu = self.data / 'applications/gnina-studio-1.2.1.dev0-GS25A-07.desktop'
        self.shortcut = self.desktop / self.menu.name
    def run_install(self, *args):
        return subprocess.run(['bash', str(self.source/'distribution/install-permanent.sh'), *map(str,args)],
                              env=self.env, capture_output=True, text=True, timeout=30)
    def install_ok(self, *args):
        result = self.run_install(*args)
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
    def digest_tree(self, root):
        return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in root.rglob('*') if p.is_file()}
    def test_versioned_copy_and_two_shortcuts_spaces(self):
        self.install_ok('--workspace', self.workspace)
        self.assertEqual(self.digest_tree(self.source), self.digest_tree(self.target))
        self.assertEqual(self.menu.read_bytes(), self.shortcut.read_bytes())
        text = self.menu.read_text()
        self.assertIn(f'Exec=/bin/bash "{self.target}/distribution/launch-review.sh" "{sys.prefix}" "{self.workspace}"', text)
        self.assertIn(f'Icon={self.target}/distribution/app-icon.svg', text)
        self.assertTrue(self.workspace.is_dir())
    def test_repeat_install_refuses_without_modifying_source_or_workspace(self):
        self.workspace.mkdir(); (self.workspace/'notes.txt').write_bytes(b'keep original bytes\x00')
        self.install_ok('--workspace',self.workspace)
        before = self.digest_tree(self.home)
        result = self.run_install('--workspace',self.workspace)
        self.assertNotEqual(result.returncode,0); self.assertEqual(before,self.digest_tree(self.home))
    def test_tampered_source_rejected_before_install(self):
        (self.source/'README.md').write_text('changed')
        self.assertNotEqual(self.run_install('--workspace',self.workspace).returncode,0)
        self.assertFalse(self.target.exists()); self.assertFalse(self.workspace.exists())
    def test_workspace_and_source_links_refused(self):
        self.workspace.mkdir(); alias=self.home/'linked'; alias.symlink_to(self.workspace, target_is_directory=True)
        self.assertNotEqual(self.run_install('--workspace',alias).returncode,0)
        self.assertNotEqual(self.run_install('--workspace',self.source/'workspace').returncode,0)
        self.assertFalse(self.target.exists())
    def test_previous_release_and_shortcut_preserved_for_rollback(self):
        prior=self.data/'gnina-studio/releases/previous'; prior.mkdir(parents=True)
        (prior/'keep.txt').write_bytes(b'previous source')
        old=self.data/'applications/gnina-studio-review.desktop'; old.parent.mkdir(parents=True)
        old.write_text('previous shortcut\n')
        self.workspace.mkdir(); (self.workspace/'notes.txt').write_bytes(b'old project data')
        old_before=self.digest_tree(prior); workspace_before=self.digest_tree(self.workspace)
        self.install_ok('--workspace',self.workspace)
        self.assertEqual(self.digest_tree(prior),old_before)
        self.assertEqual(old.read_text(),'previous shortcut\n')
        self.assertEqual(self.digest_tree(self.workspace),workspace_before)
    def test_existing_shortcut_collision_is_non_destructive(self):
        self.desktop.mkdir(); self.shortcut.write_text('existing shortcut')
        self.assertNotEqual(self.run_install('--workspace',self.workspace).returncode,0)
        self.assertEqual(self.shortcut.read_text(),'existing shortcut')
        self.assertFalse(self.target.exists()); self.assertFalse(self.menu.exists())
    def test_existing_default_workspace_requires_explicit_choice(self):
        default=self.data/'gnina-studio/workspace'; default.mkdir(parents=True)
        (default/'notes.txt').write_text('existing data')
        self.assertNotEqual(self.run_install().returncode,0)
        self.assertEqual((default/'notes.txt').read_text(),'existing data')
        self.assertFalse(self.target.exists())
    def test_extra_source_file_is_rejected(self):
        (self.source/'unexpected.cache').write_text('extra')
        self.assertNotEqual(self.run_install('--workspace',self.workspace).returncode,0)
        self.assertFalse(self.target.exists())

if __name__=='__main__': unittest.main(verbosity=2)
