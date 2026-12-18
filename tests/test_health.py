import asyncio
import httpx
from backend.main import app

async def request(path, host='127.0.0.1'):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=f'http://{host}') as client:
        return await client.get(path)

def test_health():
    r = asyncio.run(request('/api/v1/health'))
    assert r.status_code == 200
    assert r.json() == {'status':'healthy','application':'GNINA Studio','version':'1.2.1.dev0','mode':'review','engine_execution':False}

def test_index():
    r = asyncio.run(request('/'))
    assert r.status_code == 200 and 'Review project' in r.text and 'FastAPI · Review only' in r.text

def test_schema():
    r = asyncio.run(request('/openapi.json'))
    assert r.status_code == 200 and '/api/v1/health' in r.json()['paths']

def test_nonlocal_host_rejected():
    assert asyncio.run(request('/api/v1/health','example.invalid')).status_code == 400

def test_no_execution_endpoint():
    assert asyncio.run(request('/api/v1/jobs')).status_code == 404


def test_favicon():
    assert asyncio.run(request('/favicon.ico')).status_code == 200

def test_molstar_asset_allowlist():
    assert asyncio.run(request('/vendor/molstar/not-an-asset')).status_code == 404

def test_review_has_no_legacy_execution():
    r = asyncio.run(request('/'))
    assert '/api/validate' not in r.text and 'runReferenceValidation' not in r.text
    async def post():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
            return await client.post('/api/validate',json={})
    assert asyncio.run(post()).status_code == 404


def test_release_identity_consistent():
    """The review build label and version agree across release surfaces."""
    from pathlib import Path
    import tomllib
    from backend.config import APP_VERSION

    root = Path(__file__).resolve().parents[1]
    metadata = tomllib.loads((root / 'pyproject.toml').read_text(encoding='utf-8'))
    schema = asyncio.run(request('/openapi.json')).json()
    page = asyncio.run(request('/')).text
    assert metadata['project']['version'] == APP_VERSION == '1.2.1.dev0'
    assert schema['info']['version'] == APP_VERSION
    assert schema['info']['title'] == 'GNINA Studio'
    assert '<title>GNINA Studio · GS25A-07 · 1.2.1.dev0 · Visualization workspace Amber workspace</title>' in page


def test_current_milestone_metadata_and_visible_identity():
    from backend.config import APP_VERSION, APP_MILESTONE
    health_response = asyncio.run(request('/api/v1/health'))
    page = asyncio.run(request('/')).text
    assert health_response.headers.get('X-Studio-Milestone') == APP_MILESTONE == 'GS25A-07'
    assert health_response.json()['version'] == APP_VERSION
    assert '<title>GNINA Studio · GS25A-07 · 1.2.1.dev0' in page
    assert 'GS25A-07 · 1.2.1.dev0 · Visualization workspace · Review workspace' in page
    assert "modal('About GNINA Studio',studioAboutContent())" in page
    assert f'GNINA Studio · v{APP_VERSION} · {APP_MILESTONE} (development candidate)' in page
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    assert (root / 'RELEASE-NOTES.md').read_text().splitlines()[0] == f'# GNINA Studio — v{APP_VERSION} ({APP_MILESTONE})'
    for name in ('README.md', 'PROJECT-GOALS.md', 'docs/API.md', 'docs/ARCHITECTURE.md', 'docs/TESTING.md', 'docs/DEVELOPMENT-STATUS.md', 'docs/AMBERFLOW-INTEGRATION.md'):
        assert f'**Current build: {APP_MILESTONE} / v{APP_VERSION}' in (root / name).read_text(), name
