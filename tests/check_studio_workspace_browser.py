"""Optional browser acceptance test; requires Playwright and Chromium. Inert projects only."""
import os
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def server(env):
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    url = f'http://127.0.0.1:{port}'
    process = subprocess.Popen([sys.executable, '-B', '-m', 'uvicorn', 'backend.main:app',
                                '--host', '127.0.0.1', '--port', str(port), '--log-level', 'warning'],
                               cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError('Disposable server exited')
            try:
                if httpx.get(url + '/api/v1/workspace', timeout=1, trust_env=False).status_code == 200:
                    break
            except httpx.TransportError:
                pass
            time.sleep(.1)
        else:
            raise RuntimeError('Disposable server unavailable')
        yield url
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def settings(page):
    page.locator('#studioSettingsBtn').click()
    expect(page.get_by_role('button', name='Save workspace preference')).to_be_enabled()
    return page.locator('#modalBody')


def main():
    with tempfile.TemporaryDirectory(prefix='studio-inert-') as temp, sync_playwright() as pw:
        root = Path(temp)
        env = {k: v for k, v in os.environ.items() if not k.startswith('GNINA_STUDIO_')}
        env.update(GNINA_STUDIO_WORKSPACE=str(root / 'initial'),
                   GNINA_STUDIO_WORKSPACE_CONFIG=str(root / 'config' / 'workspace.json'))
        target = root / 'selected'
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROMIUM_BIN', '/usr/bin/chromium'), args=['--no-sandbox'])
        try:
            with server(env) as url:
                context = browser.new_context()
                page = context.new_page()
                page.on('dialog', lambda dialog: dialog.accept())
                page.goto(url)
                box = settings(page)
                expect(box).to_contain_text('Selection not confirmed as remembered')
                expect(page.locator('#wsPathInput')).to_be_hidden()
                page.locator('#studioWorkspacePath').fill(str(target))
                box.get_by_role('button', name='Save workspace preference').click()
                expect(box).to_contain_text('Workspace preference saved on server: ' + str(target))
                expect(box).to_contain_text('Temporary location')
                expect(page.locator('.shell')).to_have_js_property('inert', True)
                with page.expect_navigation():
                    box.get_by_role('button', name='Reload application').click()
                box = settings(page)
                expect(box).to_contain_text('Selection remembered across server restarts')
                expect(page.locator('#studioWorkspacePath')).to_have_value(str(target))
                print('PASS: actual Settings selection, read-back, reload, temporary designation', flush=True)
                page.locator('#closeModal').click()
                page.locator('#jobName').fill('Inert workspace acceptance')
                page.locator('#notes').fill('Plain text only; no scientific records.')
                box = settings(page)
                page.locator('#studioWorkspacePath').fill(str(root / 'blocked'))
                box.get_by_role('button', name='Save workspace preference').click()
                expect(box).to_contain_text('Save or discard project changes')
                assert not (root / 'blocked').exists()
                box.get_by_role('button', name='Save current project').click()
                expect(box).to_contain_text('Saved to workspace')
                expect(box.get_by_role('button', name='Save workspace preference')).to_be_enabled()
                records = page.request.get(url + '/api/v1/projects').json()
                assert len(records) == 1 and records[0]['name'] == 'Inert workspace acceptance'
                bad = root / 'not-a-directory'
                bad.write_text('keep me')
                page.locator('#studioWorkspacePath').fill(str(bad))
                box.get_by_role('button', name='Save workspace preference').click()
                expect(box).to_contain_text('Workspace switch failed:')
                assert bad.read_text() == 'keep me'
                assert page.request.get(url + '/api/v1/workspace').json()['location'] == str(target)
                assert page.request.get(url + '/api/v1/projects').json() == records
                print('PASS: unsaved guard, save, invalid directory, saved record preservation', flush=True)
                context.close()
            with server(env) as url:
                context = browser.new_context()
                page = context.new_page()
                page.goto(url)
                box = settings(page)
                expect(box).to_contain_text(str(target))
                expect(box).to_contain_text('Selection remembered across server restarts')
                box.get_by_role('button', name='Open saved projects').click()
                page.get_by_role('button', name='Inert workspace acceptance', exact=False).click()
                page.get_by_role('button', name='Continue', exact=True).click()
                expect(page.locator('#jobName')).to_have_value('Inert workspace acceptance')
                expect(page.locator('#notes')).to_have_value('Plain text only; no scientific records.')
                print('PASS: server restart, new browser context, reopen saved inert project', flush=True)
                context.close()
        finally:
            browser.close()


if __name__ == '__main__':
    main()
