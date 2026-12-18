"""Compare stored review records only. No scientific execution or score inference."""
from fastapi import APIRouter, HTTPException
from .projects import database, project_id
from .archives import saved, describe_with_project, manifest, digest, canonical

router = APIRouter(tags=['Review record integrity'])


def file_metadata(file):
    return {key: value for key, value in file.items() if key != 'data'}


def comparison_file(file, summary):
    if file is None:
        return None
    return {**summary, 'recorded_size': file['size'],
            'metadata_sha256': digest(canonical(file_metadata(file)))}


def compare_files(old, new, old_manifest, new_manifest):
    before = {f['id']: f for f in old}
    after = {f['id']: f for f in new}
    old_summary = {f['id']: f for f in old_manifest}
    new_summary = {f['id']: f for f in new_manifest}
    changes = []
    for identity in sorted(before.keys() | after.keys()):
        a, b = before.get(identity), after.get(identity)
        changed_metadata = []
        old_original = old_summary.get(identity, {}).get('original_bytes')
        new_original = new_summary.get(identity, {}).get('original_bytes')
        original_changed = old_original != new_original
        if a is None:
            state = 'added'
        elif b is None:
            state = 'removed'
        else:
            am, bm = file_metadata(a), file_metadata(b)
            changed_metadata = sorted(key for key in am.keys() | bm.keys()
                                      if key not in am or key not in bm
                                      or canonical(am[key]) != canonical(bm[key]))
            state = 'changed' if changed_metadata or a['data'] != b['data'] or original_changed else 'unchanged'
        item = {'id': identity, 'status': state,
                        'archived': comparison_file(a, old_summary.get(identity)),
                        'current': comparison_file(b, new_summary.get(identity)),
                        'changed_metadata_fields': changed_metadata}
        if old_original is not None or new_original is not None:
            item['original_bytes_changed'] = original_changed
        changes.append(item)
    return changes


def order_changed(old, new):
    # Membership changes are already reported as added/removed. Compare the
    # relative order of identities common to both lists independently.
    common = {f['id'] for f in old} & {f['id'] for f in new}
    return ([f['id'] for f in old if f['id'] in common] !=
            [f['id'] for f in new if f['id'] in common])


@router.get('/projects/{identifier}/archives/{archive_id}/comparison')
def comparison(identifier: str, archive_id: str):
    identifier, archive_id = project_id(identifier), project_id(archive_id)
    with database() as con:
        con.execute('BEGIN')
        _, sha, current = saved(con, identifier)
        row = con.execute('SELECT id,created,payload,digest,record_digest FROM review_archives WHERE project_id=? AND id=?', (identifier, archive_id)).fetchone()
        if row is None:
            raise HTTPException(404, 'Archive not found in project')
        old, archived = describe_with_project(identifier, *row)
        new = manifest(current, sha)
    files = compare_files(archived['files'], current['files'], old['files'], new['files'])
    file_order_changed = order_changed(archived['files'], current['files'])
    # Review metadata only; never infer which input actually produced a result.
    fields = ['name', 'mode', 'notes', 'config', 'configNotes', 'smiles', 'library', 'rankMetric', 'ligMode', 'demo']
    changed_fields = [key for key in fields if canonical(archived.get(key)) != canonical(current.get(key))]
    rows_changed = old['results_sha256'] != new['results_sha256']
    files_changed = file_order_changed or any(f['status'] != 'unchanged' for f in files)
    return {
        'schema_version': 2, 'project_id': identifier, 'archive_id': archive_id,
        'archived_snapshot_sha256': old['snapshot_sha256'],
        'current_snapshot_sha256': new['snapshot_sha256'],
        'snapshot_identical': old['snapshot_sha256'] == new['snapshot_sha256'],
        'file_changes': files, 'files_changed': files_changed,
        'file_order_changed': file_order_changed,
        'changed_review_fields': changed_fields,
        'result_records_changed': rows_changed,
        'archived_result_row_count': old['result_row_count'],
        'current_result_row_count': new['result_row_count'],
        'archived_results_sha256': old['results_sha256'],
        'current_results_sha256': new['results_sha256'],
        'review_content_changed': files_changed or bool(changed_fields) or rows_changed,
        'execution_verified': False, 'scientifically_validated': False,
        'association_verified': False,
        'hash_basis': ('Stored UTF-8 text and canonical JSON; original_bytes.sha256 hashes preserved raw bytes separately'
                       if any('original_bytes_changed' in item for item in files) else
                       'Stored UTF-8 text and canonical JSON; not original upload bytes'),
        'scope': 'Saved review record comparison only; not evidence of result-to-input association',
    }
