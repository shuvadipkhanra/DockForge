"""Download saved project metadata without exporting file contents or interpreting results."""
from fastapi import APIRouter, HTTPException, Response

from .archives import canonical, manifest_file, saved
from .imported_records import read_rows
from .original_bytes import index_original_files
from .projects import database, project_id

router = APIRouter(tags=['Project summaries'])
MAX_SUMMARY_BYTES = 4 * 1024 * 1024


def summarize_file(file, originals):
    # Reuse the archive manifest's checked snapshot semantics, distinguishing
    # the recorded size from the measured stored-text size and digest.
    metadata = manifest_file(file, originals)
    metadata['recorded_size'] = file['size']
    metadata['stored_text_sha256'] = metadata.pop('sha256')
    return metadata


@router.get('/projects/{identifier}/summary', response_class=Response,
            responses={200: {'content': {'application/json': {}}}})
def download_summary(identifier: str):
    identifier = project_id(identifier)
    with database(unavailable_detail='Project summary storage unavailable') as con:
        # One consistent read transaction; no snapshot capture or record writes.
        con.execute('BEGIN')
        _, sha, project = saved(con, identifier)
        originals = index_original_files(project.get('original_files'))
        report = {
            'schema_version': 1,
            'project': {key: project[key] for key in ('id', 'name', 'updated', 'mode', 'demo')},
            'snapshot_sha256': sha,
            'integrity': 'stored_checksums_matched',
            'integrity_scope': 'Stored snapshot, preserved original bytes and included manual records only; not source authenticity or scientific verification',
            'file_hash_basis': 'stored_text_sha256 hashes UTF-8 stored text; original_bytes.sha256 hashes preserved original bytes when available; recorded_size is saved metadata',
            'files': [summarize_file(file, originals) for file in project['files']],
            'imported_records': [metadata for metadata, _ in read_rows(con, identifier)],
            'execution_verified': False,
            'association_verified': False,
            'scientifically_validated': False,
        }
        body = canonical(report)
        if len(body) > MAX_SUMMARY_BYTES:
            raise HTTPException(413, 'Project summary exceeds 4 MiB limit')
    return Response(body, media_type='application/json', headers={
        'Content-Disposition': f'attachment; filename="project-summary-{identifier}.json"',
        'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'})
