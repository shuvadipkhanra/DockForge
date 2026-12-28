"""Canonical residue identifier utilities for DockForge v2.0.

Standardizes residue identifiers across ProLIF, Pose QC, and AtomDockExplain
into the canonical format: CHAIN:RESNAME:RESNUM (e.g. A:ASP:831 or A:ASP:831A).
"""
from __future__ import annotations

import re
from typing import Any

_CANON_RE = re.compile(r'^([A-Za-z0-9_]+):([A-Za-z0-9]{1,5}):(-?\d+[A-Za-z]?)$')
_PROLIF_RE = re.compile(r'^([A-Za-z]{1,5})(-?\d+[A-Za-z]?)(?:\.([A-Za-z0-9_]+))?$')
_CHAIN_RES_RE = re.compile(r'^([A-Za-z0-9_]+)[:_\s-]+([A-Za-z]{1,5})[:_\s-]*(-?\d+[A-Za-z]?)$')
_RES_NUM_CHAIN_RE = re.compile(r'^([A-Za-z]{1,5})[:_\s-]+(-?\d+[A-Za-z]?)[:_\s-]+([A-Za-z0-9_]+)$')
_NUM_ICODE_RE = re.compile(r'^(-?\d+)([A-Za-z]?)$')


def _split_num_icode(val: Any) -> tuple[int | None, str]:
    if val is None:
        return None, ''
    s = str(val).strip()
    m = _NUM_ICODE_RE.match(s)
    if not m:
        return None, ''
    return int(m.group(1)), m.group(2).upper()


def format_canonical_residue(
    chain: str | None,
    resname: str | None,
    resnum: int | str | None,
    icode: str = '',
) -> str:
    """Format components as CHAIN:RESNAME:RESNUM (with optional insertion code)."""
    ch = str(chain or '').strip() or '_'
    rn = str(resname or '').strip().upper() or 'UNK'
    num_int, parsed_ic = _split_num_icode(resnum)
    ic = (str(icode or '').strip() or parsed_ic).upper()
    if num_int is None:
        num_str = str(resnum or '0').strip()
    else:
        num_str = f'{num_int}{ic}'
    return f'{ch}:{rn}:{num_str}'


def parse_residue_id(
    raw: Any,
    *,
    chain: str | None = None,
    resname: str | None = None,
    resnum: int | str | None = None,
    icode: str = '',
) -> dict[str, Any]:
    """Parse any common residue string into canonical components."""
    raw_str = str(raw or '').strip()
    c_ch = str(chain or '').strip() or None
    c_rn = str(resname or '').strip().upper() or None
    c_num, c_ic = _split_num_icode(resnum)
    if icode:
        c_ic = str(icode).strip().upper()

    if raw_str and not (c_ch and c_rn and c_num is not None):
        # Strip trailing atom selector if present (e.g. ASP831.A:OD1 or A:ASP:831:OD1)
        cleaned = raw_str.strip()
        m = _CANON_RE.match(cleaned)
        if m:
            p_ch, p_rn, p_num_s = m.group(1), m.group(2).upper(), m.group(3)
            p_num, p_ic = _split_num_icode(p_num_s)
        else:
            # Try ProLIF style: ASP831.A or ASP831
            m = _PROLIF_RE.match(cleaned)
            if m:
                p_rn, p_num_s, p_ch = m.group(1).upper(), m.group(2), m.group(3) or '_'
                p_num, p_ic = _split_num_icode(p_num_s)
            else:
                # Try CHAIN:RESNAME_RESNUM or CHAIN_RESNAME_RESNUM (e.g. A:ASP831)
                m = _CHAIN_RES_RE.match(cleaned)
                if m:
                    p_ch, p_rn, p_num_s = m.group(1), m.group(2).upper(), m.group(3)
                    p_num, p_ic = _split_num_icode(p_num_s)
                else:
                    # Try RESNAME_RESNUM_CHAIN (e.g. ASP 831 A or ASP:831:A)
                    m = _RES_NUM_CHAIN_RE.match(cleaned)
                    if m:
                        p_rn, p_num_s, p_ch = m.group(1).upper(), m.group(2), m.group(3)
                        p_num, p_ic = _split_num_icode(p_num_s)
                    else:
                        p_ch, p_rn, p_num, p_ic = None, None, None, ''

        c_ch = c_ch or p_ch
        c_rn = c_rn or p_rn
        if c_num is None and p_num is not None:
            c_num = p_num
        if not c_ic and p_ic:
            c_ic = p_ic

    final_chain = c_ch or '_'
    final_resname = c_rn or (raw_str.upper() if raw_str else 'UNK')
    canonical = (
        format_canonical_residue(final_chain, final_resname, c_num, c_ic)
        if c_num is not None
        else (raw_str or f'{final_chain}:{final_resname}:0')
    )
    return {
        'canonical': canonical,
        'chain': final_chain,
        'residue_name': final_resname,
        'residue_number': c_num,
        'icode': c_ic,
    }


def canonicalize_residue_id(
    raw: Any,
    *,
    chain: str | None = None,
    resname: str | None = None,
    resnum: int | str | None = None,
    icode: str = '',
) -> str:
    """Return the canonical CHAIN:RESNAME:RESNUM string."""
    return parse_residue_id(
        raw, chain=chain, resname=resname, resnum=resnum, icode=icode
    )['canonical']


def normalize_residue_record(rec: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of a residue dict enriched with canonical CHAIN:RESNAME:RESNUM."""
    out = dict(rec)
    raw = (
        out.get('canonical_residue')
        or out.get('residue')
        or out.get('residue_id')
        or out.get('res_id')
        or out.get('label')
        or ''
    )
    parsed = parse_residue_id(
        raw,
        chain=out.get('chain') or out.get('chain_id'),
        resname=out.get('residue_name') or out.get('resname') or out.get('res_name'),
        resnum=out.get('residue_number') if out.get('residue_number') is not None else out.get('resnum', out.get('res_num')),
        icode=out.get('icode', ''),
    )
    if raw and str(raw) != parsed['canonical'] and 'legacy_residue' not in out:
        out['legacy_residue'] = str(raw)
    out['residue'] = parsed['canonical']
    out['canonical_residue'] = parsed['canonical']
    out['chain'] = parsed['chain']
    out['residue_name'] = parsed['residue_name']
    if parsed['residue_number'] is not None:
        out['residue_number'] = parsed['residue_number']
    return out
