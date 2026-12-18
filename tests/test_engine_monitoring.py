"""Stage 3 tests: incremental log tailing, GNINA progress parsing, and SSE streaming."""
import json
from fastapi.testclient import TestClient

from backend.api.engine_jobs import _parse_gnina_progress
from backend.main import app
from tests import engine_helpers as h


def test_parse_gnina_progress_exact():
    assert _parse_gnina_progress('gnina v1.3.3\nno bar yet\n') is None
    header = '0%   10   20   30   40   50   60   70   80   90   100%\n|----|----|----|----|----|----|----|----|----|----|\n'
    assert _parse_gnina_progress(header + '*' * 25) == 49
    assert _parse_gnina_progress(header + '*' * 51) == 100


def test_incremental_log_offset_and_sse_stream(tmp_path, monkeypatch):
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    ws = tmp_path / 'ws'
    env = h.make_environment(bin_dir)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE', str(ws))

    with TestClient(app, base_url='http://127.0.0.1:8505') as client:
        res = client.post(
            '/api/v1/engine-jobs',
            json=h.request_body(),
            headers={'X-Studio-Request': 'review-project'},
        )
        assert res.status_code == 201, res.text
        job_id = res.json()['id']

        events = []
        with client.stream('GET', f'/api/v1/engine-jobs/{job_id}/stream') as resp:
            assert resp.status_code == 200
            assert resp.headers['content-type'].startswith('text/event-stream')
            current_event = None
            for line in resp.iter_lines():
                if line.startswith('event: '):
                    current_event = line.split('event: ', 1)[1]
                elif line.startswith('data: ') and current_event:
                    events.append((current_event, json.loads(line.split('data: ', 1)[1])))
                    current_event = None

        event_names = [name for name, _ in events]
        assert 'status' in event_names
        assert 'done' in event_names
        done_payload = dict(events)['done']
        assert done_payload['status'] == 'succeeded'
        assert done_payload['exit_code'] == 0

        full = client.get(f'/api/v1/engine-jobs/{job_id}/logs/stdout')
        assert full.status_code == 200
        full_data = full.json()
        assert full_data['offset'] == 0
        assert full_data['next_offset'] == full_data['size']
        assert 'progress_pct' in full_data

        if full_data['size'] > 4:
            partial = client.get(f'/api/v1/engine-jobs/{job_id}/logs/stdout?offset=4')
            assert partial.status_code == 200
            part_data = partial.json()
            assert part_data['offset'] == 4
            assert part_data['next_offset'] == full_data['size']
            assert len(part_data['text'].encode('utf-8')) == full_data['size'] - 4

        tail_empty = client.get(f'/api/v1/engine-jobs/{job_id}/logs/stdout?offset={full_data["next_offset"]}')
        assert tail_empty.status_code == 200
        assert tail_empty.json()['text'] == ''
