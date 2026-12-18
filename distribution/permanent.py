"""Install a verified review release side-by-side, without migrating any workspace."""
import argparse
import csv
import hashlib
import os
from pathlib import Path
import shutil
import stat
import sys

from desktop import APP, directory, plain_path, workspace_path

# Read the authoritative application metadata without importing the server.
import ast


def release_identity():
    tree = ast.parse((APP / 'backend/config.py').read_text(encoding='utf-8'))
    values = {node.targets[0].id: ast.literal_eval(node.value)
              for node in tree.body if isinstance(node, ast.Assign)
              and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
              and node.targets[0].id in {'APP_VERSION', 'APP_MILESTONE'}}
    return values['APP_VERSION'], values['APP_MILESTONE']


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_tree(root):
    """Exact file membership and digests; no symlinks or nonregular entries."""
    files = {}
    for path in root.rglob('*'):
        mode = path.lstat().st_mode
        if stat.S_ISDIR(mode):
            continue
        if not stat.S_ISREG(mode) or path.stat().st_nlink != 1:
            raise RuntimeError('Unsafe application file or filesystem link.')
        files[path.relative_to(root).as_posix()] = path
    manifest = 'SHA256SUMS'
    inventory = 'release/source-inventory.tsv'
    entries = {}
    for line in files[manifest].read_text(encoding='utf-8').splitlines():
        sha, name = line.split('  ', 1)
        if name in entries:
            raise RuntimeError('Duplicate source manifest entry.')
        entries[name] = sha
    if set(entries) != set(files) - {manifest} or any(digest(files[n]) != h for n, h in entries.items()):
        raise RuntimeError('Source manifest mismatch. Extract a clean verified release.')
    with files[inventory].open(newline='', encoding='utf-8') as stream:
        rows = list(csv.DictReader(stream, delimiter='\t'))
    names = [row['path'] for row in rows]
    if len(set(names)) != len(names) or set(names) != set(files) - {manifest, inventory}:
        raise RuntimeError('Source inventory membership mismatch.')
    if any(int(row['bytes']) != files[row['path']].stat().st_size or
           row['sha256'] != entries[row['path']] for row in rows):
        raise RuntimeError('Source inventory metadata mismatch.')
    return entries


def overlaps(a, b):
    return a.is_relative_to(b) or b.is_relative_to(a)


def absent(path):
    if path.exists() or path.is_symlink():
        raise RuntimeError(f'Installation or shortcut already exists: {path}. Nothing replaced.')


def install(args):
    verify_tree(APP)
    version, milestone = release_identity()
    release = f'{version}-{milestone}'
    prefix = plain_path(os.environ['CONDA_PREFIX'])
    home = plain_path(Path.home())
    data = plain_path(os.environ.get('XDG_DATA_HOME') or str(home / '.local/share'))
    releases = data / 'gnina-studio/releases'
    target = plain_path(releases / release)
    if overlaps(APP, target):
        raise RuntimeError('Extract source outside the permanent release directory.')
    desktop = plain_path(args.desktop_dir or home / 'Desktop')
    shortcuts = [data / 'applications' / f'gnina-studio-{release}.desktop',
                 desktop / f'gnina-studio-{release}.desktop']
    if len(set(shortcuts)) != 2 or any(overlaps(p, target) or overlaps(p, APP) for p in shortcuts):
        raise RuntimeError('Choose separate application-menu and desktop locations.')
    workspace = plain_path(args.workspace or data / 'gnina-studio/workspace')
    if overlaps(workspace, releases) or overlaps(workspace, APP) or any(overlaps(workspace, p.parent) for p in shortcuts):
        raise RuntimeError('Workspace must be separate from application releases and shortcut directories.')
    if not shutil.which('xdg-open'):
        raise RuntimeError('xdg-open is unavailable; no dependencies have been installed.')
    for path in [target, *shortcuts]:
        absent(path)
    # Validate directory chains before using them; do not follow symbolic links.
    for parent in [releases, *(p.parent for p in shortcuts)]:
        directory(parent, create=True)
    if not args.workspace and workspace.exists() and any(workspace.iterdir()):
        raise RuntimeError('Default workspace contains data; explicitly select a backed-up workspace.')
    workspace = workspace_path(workspace, create=True)
    launcher = plain_path(target / 'distribution/launch-review.sh')
    icon = plain_path(target / 'distribution/app-icon.svg')
    text = ('[Desktop Entry]\nType=Application\n'
            f'Name=GNINA Studio {version} ({milestone} Review)\n'
            'Comment=Review and Visualization Edition - local application\n'
            f'Exec=/bin/bash "{launcher}" "{prefix}" "{workspace}"\n'
            f'Icon={icon}\nTerminal=true\nCategories=Education;Science;\nStartupNotify=false\n')
    created = []
    target_created = False
    try:
        # Reserve a new directory exclusively; never replace a prior installation.
        target.mkdir(mode=0o700)
        target_created = True
        shutil.copytree(APP, target, dirs_exist_ok=True, copy_function=shutil.copy2)
        if verify_tree(target) != verify_tree(APP):
            raise RuntimeError('Installed source differs from the verified extraction.')
        for path in shortcuts:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o700)
            created.append(path)
            with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                stream.write(text)
    except Exception:
        # Remove only artifacts created by this invocation. Never remove workspace data.
        for path in created:
            path.unlink()
        if target_created:
            shutil.rmtree(target)
        raise
    print(f'Application: {target}\nWorkspace: {workspace}\nMenu: {shortcuts[0]}\nDesktop: {shortcuts[1]}')
    print('Previous releases and workspace contents were not replaced. Save then Ctrl+C to stop the launcher.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', help='Explicit absolute persistent workspace; required to reuse existing data')
    parser.add_argument('--desktop-dir', help='Absolute desktop folder (default: HOME/Desktop)')
    args = parser.parse_args()
    try:
        install(args)
    except (RuntimeError, OSError, ValueError, KeyError) as exc:
        print(f'Permanent installation refused: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
