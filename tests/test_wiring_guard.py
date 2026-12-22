"""Permanent regression guard for frontend-backend route, DOM ID, and asset wiring."""
from pathlib import Path
import re

from backend.main import app

ROOT = Path(__file__).resolve().parents[1]
INDEX_HTML = ROOT / 'frontend' / 'index.html'

# Routes intentionally excluded from OpenAPI schema (include_in_schema=False)
NON_SCHEMA_STATIC_ROUTES = {
    '/api/v1/auth/logo/primary',
    '/api/v1/auth/logo/secondary',
    '/vendor/molstar/',
}


def _backend_paths() -> list[tuple[str, re.Pattern[str]]]:
    schema = app.openapi()
    paths = list(schema.get('paths', {}).keys()) + list(NON_SCHEMA_STATIC_ROUTES)
    compiled = []
    for p in paths:
        pat = '^' + re.sub(r'\{[^}]+\}', '[^/]+', p) + '$'
        compiled.append((p, re.compile(pat)))
    return compiled


def test_frontend_api_urls_match_backend_routes():
    html = INDEX_HTML.read_text(encoding='utf-8')
    routes = _backend_paths()
    raw_urls = set(re.findall(r"""['"`]((?:/api/v1|/vendor)[^'"`\s?#]*)""", html))
    assert raw_urls, 'Expected /api/v1 or /vendor URLs in frontend/index.html'

    unmatched = []
    for raw in sorted(raw_urls):
        norm = re.sub(r'\$\{[^}]+\}', 'placeholder', raw)
        norm = re.sub(r'\$\{.*$', 'placeholder', norm).rstrip('),;')
        hit = any(
            rx.match(norm) or (norm.endswith('/') and rx.match(norm.rstrip('/')))
            for _, rx in routes
        )
        if not hit:
            # Allow string-concatenation prefixes and template-suffix routes (e.g. report.${fmt})
            prefix = norm.split('placeholder')[0]
            hit = any(
                p.startswith(norm)
                or norm.rstrip('/') == p.split('/{')[0]
                or (prefix and p.startswith(prefix))
                for p, _ in routes
            )
        if not hit:
            unmatched.append(raw)

    assert not unmatched, f'Unmatched frontend API/vendor URLs: {unmatched}'


def test_frontend_dom_ids_exist():
    html = INDEX_HTML.read_text(encoding='utf-8')
    html_ids = set(re.findall(r"""\bid\s*=\s*["']([^"']+)["']""", html))
    dyn_ids = set(re.findall(r"""\.id\s*=\s*['"]([^'"]+)['"]""", html))
    defined = html_ids | dyn_ids

    js_refs = set(re.findall(r"""document\.getElementById\(\s*['"]([^'"]+)['"]\s*\)""", html))
    # Match single-$ $('id') helper while excluding $$('css selector')
    js_refs |= set(re.findall(r"""(?<![A-Za-z0-9_$])\$\(\s*['"]([^'"]+)['"]\s*\)""", html))

    missing = sorted(i for i in js_refs if i not in defined)
    assert not missing, f'Frontend JS references undefined DOM IDs: {missing}'


def test_required_local_assets_exist():
    required = [
        'frontend/index.html',
        'frontend/favicon.svg',
        'frontend/assets/logo-primary.png',
        'frontend/assets/logo-secondary.png',
        'vendor/molstar/molstar.js',
        'vendor/molstar/molstar.css',
    ]
    missing = [rel for rel in required if not (ROOT / rel).is_file()]
    assert not missing, f'Missing required local assets: {missing}'


def test_frontend_inline_scripts_have_valid_js_syntax():
    import shutil
    import subprocess
    import tempfile

    node = shutil.which('node')
    if not node:
        return
    html = INDEX_HTML.read_text(encoding='utf-8')
    scripts = list(re.finditer(r'<script\b[^>]*>(.*?)</script>', html, re.S | re.I))
    assert scripts, 'Expected inline <script> blocks in frontend/index.html'
    for idx, match in enumerate(scripts):
        body = match.group(1)
        if not body.strip():
            continue
        with tempfile.NamedTemporaryFile('w', suffix='.js', encoding='utf-8', delete=False) as tf:
            tf.write(body)
            tmp_name = tf.name
        try:
            proc = subprocess.run([node, '--check', tmp_name], capture_output=True, text=True)
        finally:
            Path(tmp_name).unlink(missing_ok=True)
        assert proc.returncode == 0, f'Inline <script> #{idx} failed node --check:\n{proc.stderr}'
