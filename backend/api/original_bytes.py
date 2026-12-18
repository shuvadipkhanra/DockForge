"""Validate optional original-byte records in workspace JSON snapshots.

No filenames are interpreted as paths. The existing SQLite transaction persists
these records together with the review snapshot, including immutable archives.
"""
import base64
import hashlib
import re


FIELDS = {'file_id', 'encoding', 'data_base64', 'sha256'}


def index_original_files(entries):
    """Index already validated entries by exact file identity."""
    return {entry['file_id']: entry for entry in (entries or [])}


def validate_original_files(entries, files, max_bytes):
    """Check canonical encoding, size, digest, preview and file association.

    Absence is the legacy contract; an explicit extension must be nonempty.
    The preview uses the same UTF-8 replacement/BOM behavior as File.text().
    """
    if not isinstance(entries, list) or not entries:
        raise ValueError('Original file records must be a nonempty list')
    by_id = {file['id']: file for file in files}
    seen = set()
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != FIELDS:
            raise ValueError('Invalid original file record fields')
        identity = entry['file_id']
        if not isinstance(identity, str) or identity not in by_id or identity in seen:
            raise ValueError('Invalid original file identity')
        seen.add(identity)
        file = by_id[identity]
        encoded, claimed = entry['data_base64'], entry['sha256']
        size = file['size']
        if (entry['encoding'] != 'base64' or not isinstance(encoded, str)
                or not isinstance(claimed, str) or not re.fullmatch(r'[0-9a-f]{64}', claimed)
                or size > max_bytes or len(encoded) != 4 * ((size + 2) // 3)):
            raise ValueError('Invalid original file encoding or size')
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) != size or base64.b64encode(raw).decode('ascii') != encoded:
            raise ValueError('Noncanonical original file encoding or size mismatch')
        if hashlib.sha256(raw).hexdigest() != claimed:
            raise ValueError('Original file checksum mismatch')
        if raw.decode('utf-8-sig', errors='replace') != file['data']:
            raise ValueError('Original file preview mismatch')
