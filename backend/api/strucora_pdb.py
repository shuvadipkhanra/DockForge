"""DockForge x Strucora ("Get PDB") transactional handoff & protein validation API."""
from __future__ import annotations

import hashlib
import re
import threading
import time
import urllib.error
import urllib.request
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

router = APIRouter(tags=['strucora_pdb'])

_PDB_ID_RE = re.compile(r'^[0-9][A-Za-z0-9]{3}$')
_SESSION_TTL_SEC = 1800.0
_LOCK = threading.Lock()
_SESSIONS: dict[str, dict[str, Any]] = {}


def _prune_expired_sessions(now: float) -> None:
    expired = [k for k, v in _SESSIONS.items() if now - float(v.get('created_at') or 0.0) > _SESSION_TTL_SEC]
    for k in expired:
        _SESSIONS.pop(k, None)


def _require_studio_header(request: Request) -> None:
    hdr = (request.headers.get('X-Studio-Request') or '').strip()
    if hdr != 'review-project':
        raise HTTPException(status_code=403, detail='Missing or invalid X-Studio-Request header')


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8', errors='replace')).hexdigest()


def analyze_pdb_structure(pdb_text: str, pdb_id: str = '', source_url: str = '') -> dict[str, Any]:
    """Compute Strucora-style structural validation & chain/HETATM/altloc audit from PDB text."""
    lines = pdb_text.splitlines()
    chains: dict[str, dict[str, Any]] = {}
    hetatms: list[dict[str, Any]] = []
    altloc_count = 0
    atom_count = 0
    missing_res_notes: list[str] = []
    resolution: float | None = None
    experiment: str = ''
    title: str = ''

    for ln in lines:
        rec = ln[:6].strip()
        if rec == 'TITLE':
            title = (title + ' ' + ln[10:].strip()).strip()
        elif rec == 'EXPDTA':
            experiment = (experiment + ' ' + ln[10:].strip()).strip()
        elif rec == 'REMARK' and 'RESOLUTION.' in ln.upper():
            m = re.search(r'RESOLUTION\.\s+([0-9]+(?:\.[0-9]+)?)', ln, re.IGNORECASE)
            if m:
                try:
                    resolution = float(m.group(1))
                except ValueError:
                    pass
        elif rec == 'REMARK' and ('MISSING RESIDUES' in ln.upper() or 'MISSING ATOMS' in ln.upper()):
            msg = ln[11:].strip()
            if msg and len(missing_res_notes) < 12:
                missing_res_notes.append(msg)
        elif rec == 'ATOM' and len(ln) >= 27:
            atom_count += 1
            alt = ln[16:17].strip()
            if alt:
                altloc_count += 1
            ch = ln[21:22].strip() or 'A'
            resseq = ln[22:26].strip()
            resname = ln[17:20].strip()
            entry = chains.setdefault(ch, {'chain': ch, 'atoms': 0, 'residues': set()})
            entry['atoms'] += 1
            entry['residues'].add(f'{resname}:{resseq}')
        elif rec == 'HETATM' and len(ln) >= 27:
            ch = ln[21:22].strip() or 'A'
            resseq = ln[22:26].strip()
            resname = ln[17:20].strip()
            bfac = 0.0
            if len(ln) >= 66:
                try:
                    bfac = float(ln[60:66].strip())
                except ValueError:
                    bfac = 0.0
            hetatms.append({'id': f'{ch}:{resname}:{resseq}', 'resname': resname, 'chain': ch, 'resseq': resseq, 'bfactor': bfac})

    chain_summary = [
        {'chain': k, 'atoms': v['atoms'], 'residues': len(v['residues'])}
        for k, v in sorted(chains.items())
    ]

    het_agg: dict[str, dict[str, Any]] = {}
    for h in hetatms:
        hid = h['id']
        cur = het_agg.setdefault(hid, {'id': hid, 'resname': h['resname'], 'chain': h['chain'], 'resseq': h['resseq'], 'atoms': 0, 'bfactor_sum': 0.0})
        cur['atoms'] += 1
        cur['bfactor_sum'] += h['bfactor']
    het_summary = [
        {
            'id': v['id'],
            'resname': v['resname'],
            'chain': v['chain'],
            'resseq': v['resseq'],
            'atoms': v['atoms'],
            'mean_bfactor': round(v['bfactor_sum'] / max(1, v['atoms']), 2),
        }
        for v in sorted(het_agg.values(), key=lambda x: (x['resname'] in ('HOH', 'WAT'), x['id']))
    ]

    waters = sum(1 for h in het_summary if h['resname'] in ('HOH', 'WAT', 'DOD'))
    metals = sum(1 for h in het_summary if h['resname'] in ('MG', 'MN', 'ZN', 'FE', 'FE2', 'CA', 'CU', 'CO', 'NI', 'NA', 'K'))

    issues: list[str] = []
    if atom_count == 0:
        issues.append('No ATOM records found in structure.')
    if altloc_count > 0:
        issues.append(f'{altloc_count} alternate-location (altloc) atom records detected; verify occupancy before docking.')
    if missing_res_notes:
        issues.append('PDB header reports missing residues/atoms; consider PDBFixer repair.')

    disposition = 'FAIL' if atom_count == 0 else ('WARN' if issues else 'PASS')
    return {
        'pdb_id': pdb_id.upper() if pdb_id else '',
        'source_url': source_url,
        'title': title[:240],
        'experiment': experiment[:120],
        'resolution_a': resolution,
        'atom_count': atom_count,
        'chain_count': len(chain_summary),
        'chains': chain_summary,
        'hetatm_groups': len(het_summary),
        'waters': waters,
        'metals': metals,
        'hetatms': het_summary[:60],
        'altloc_atoms': altloc_count,
        'missing_header_notes': missing_res_notes,
        'issues': issues,
        'disposition': disposition,
        'sha256': _sha256_text(pdb_text),
    }


class CreateSessionRequest(BaseModel):
    project_id: str = Field(default='', max_length=128)
    epoch: int = Field(default=1, ge=1)
    source_pdb_id: str = Field(default='', max_length=16)


class CommitHandoffRequest(BaseModel):
    handoff_id: str = Field(..., min_length=6, max_length=128)
    epoch: int = Field(..., ge=1)
    pdb_id: str = Field(default='', max_length=16)
    filename: str = Field(default='receptor_strucora.pdb', max_length=180)
    pdb_text: str = Field(..., min_length=20, max_length=12_000_000)
    sha256: str = Field(default='', max_length=128)
    source_url: str = Field(default='', max_length=512)
    notes: str = Field(default='', max_length=2000)


@router.post('/receptor/strucora/session')
def create_strucora_session(req: CreateSessionRequest, request: Request):
    _require_studio_header(request)
    now = time.time()
    hid = hashlib.sha256(f'{now}:{req.project_id}:{req.epoch}:{id(req)}'.encode('utf-8')).hexdigest()[:24]
    with _LOCK:
        _prune_expired_sessions(now)
        _SESSIONS[hid] = {
            'handoff_id': hid,
            'project_id': req.project_id,
            'epoch': req.epoch,
            'source_pdb_id': req.source_pdb_id.upper(),
            'status': 'pending',
            'created_at': now,
            'committed_at': None,
            'payload': None,
        }
    return {'handoff_id': hid, 'epoch': req.epoch, 'status': 'pending', 'expires_in_sec': int(_SESSION_TTL_SEC)}


@router.get('/receptor/strucora/fetch/{pdb_id}')
def fetch_rcsb_pdb(pdb_id: str, request: Request):
    _require_studio_header(request)
    clean_id = (pdb_id or '').strip().upper()
    if not _PDB_ID_RE.match(clean_id):
        raise HTTPException(status_code=422, detail='Invalid PDB ID; expected 4-character alphanumeric code (e.g., 4JX9).')
    url = f'https://files.rcsb.org/download/{clean_id}.pdb'
    req = urllib.request.Request(url, headers={'User-Agent': 'DockForge-Strucora/2.2'})
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            raw = resp.read().decode('utf-8', errors='replace')
    except urllib.error.HTTPError as exc:
        raise HTTPException(status_code=502 if exc.code >= 500 else exc.code, detail=f'RCSB fetch failed ({exc.code}) for {clean_id}.')
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f'RCSB download error: {str(exc)[:180]}')

    if 'ATOM' not in raw and 'HETATM' not in raw:
        raise HTTPException(status_code=422, detail=f'Downloaded {clean_id}.pdb contains no ATOM/HETATM records.')

    validation = analyze_pdb_structure(raw, pdb_id=clean_id, source_url=url)
    return {
        'pdb_id': clean_id,
        'filename': f'{clean_id.lower()}_strucora.pdb',
        'source_url': url,
        'pdb_text': raw,
        'validation': validation,
    }


@router.post('/receptor/strucora/commit')
def commit_strucora_handoff(req: CommitHandoffRequest, request: Request):
    _require_studio_header(request)
    now = time.time()
    with _LOCK:
        _prune_expired_sessions(now)
        sess = _SESSIONS.get(req.handoff_id)
        if not sess:
            raise HTTPException(status_code=404, detail='Handoff session expired or not found.')
        if int(sess['epoch']) != int(req.epoch):
            sess['status'] = 'stale_epoch'
            raise HTTPException(status_code=409, detail='Handoff epoch is stale; reopen Get PDB from DockForge.')
        computed_hash = _sha256_text(req.pdb_text)
        if req.sha256 and req.sha256.strip().lower() != computed_hash.lower():
            sess['status'] = 'checksum_mismatch'
            raise HTTPException(status_code=409, detail='SHA-256 checksum mismatch on committed PDB payload.')

        validation = analyze_pdb_structure(req.pdb_text, pdb_id=req.pdb_id, source_url=req.source_url)
        safe_name = re.sub(r'[^A-Za-z0-9._-]+', '_', (req.filename or 'receptor_strucora.pdb').strip()) or 'receptor_strucora.pdb'
        if not safe_name.lower().endswith('.pdb'):
            safe_name += '.pdb'
        payload = {
            'handoff_id': req.handoff_id,
            'epoch': req.epoch,
            'filename': safe_name,
            'pdb_text': req.pdb_text,
            'sha256': computed_hash,
            'notes': req.notes,
            'validation': validation,
        }
        sess['status'] = 'committed'
        sess['committed_at'] = now
        sess['payload'] = payload
    return {'status': 'committed', 'handoff_id': req.handoff_id, 'filename': safe_name, 'sha256': computed_hash, 'validation': validation}


@router.get('/receptor/strucora/session/{handoff_id}')
def get_strucora_session(handoff_id: str, request: Request, consume: bool = False):
    _require_studio_header(request)
    now = time.time()
    with _LOCK:
        _prune_expired_sessions(now)
        sess = _SESSIONS.get(handoff_id)
        if not sess:
            raise HTTPException(status_code=404, detail='Handoff session not found or expired.')
        out = {
            'handoff_id': sess['handoff_id'],
            'epoch': sess['epoch'],
            'status': sess['status'],
            'payload': sess['payload'],
        }
        if consume and sess['status'] == 'committed':
            sess['status'] = 'consumed'
            sess['payload'] = None
    return out
