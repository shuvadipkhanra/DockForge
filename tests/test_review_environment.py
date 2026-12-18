"""Inert application-launch isolation checks; no scientific workloads."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'scripts'


def run(command, env, cwd=ROOT):
    return subprocess.run(command, cwd=cwd, env=env, capture_output=True,
                          text=True, timeout=20)


@pytest.fixture
def clean_probe(tmp_path):
    poison = tmp_path / 'foreign-python'
    poison.mkdir()
    marker = tmp_path / 'unexpected-import'
    (poison / 'sitecustomize.py').write_text(
        f'from pathlib import Path\nPath({str(marker)!r}).touch()\n')
    fake_bin = tmp_path / 'bin'
    fake_bin.mkdir()
    trap = fake_bin / 'python'
    trap.write_text('#!/bin/sh\necho WRONG_INTERPRETER >&2\nexit 97\n')
    trap.chmod(0o755)
    env = dict(os.environ, CONDA_DEFAULT_ENV='gnina-studio',
               CONDA_PREFIX=sys.prefix, PYTHONPATH=str(poison),
               PYTHONHOME=str(poison), PYTHONUSERBASE=str(poison),
               PATH=str(fake_bin) + os.pathsep + os.environ['PATH'])
    return env, poison, marker


def test_review_python_ignores_inherited_python_paths(clean_probe):
    env, poison, marker = clean_probe
    code = ('import json,os,site,sys; print(json.dumps(dict('
            'path=sys.path,prefix=sys.prefix,ignore=sys.flags.ignore_environment,'
            'no_user=sys.flags.no_user_site,user_site=site.ENABLE_USER_SITE,'
            'pythonpath=os.getenv("PYTHONPATH"),home=os.getenv("PYTHONHOME"),'
            'userbase=os.getenv("PYTHONUSERBASE"))))')
    result = run(['bash', '-c', 'source scripts/review-python.sh; review_python -c "$1"',
                  'probe', code], env)
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert Path(data['prefix']).resolve() == Path(sys.prefix).resolve()
    assert data['ignore'] == data['no_user'] == 1
    assert data['user_site'] is False
    assert all(str(poison) not in p for p in data['path'])
    assert data['pythonpath'] is data['home'] is data['userbase'] is None
    assert not marker.exists()
    assert env['PYTHONPATH'] == str(poison)


@pytest.mark.parametrize('script', ['start.sh', 'check.sh', 'environment-status.sh'])
def test_wrong_prefix_rejected_before_application_launch(script, clean_probe, tmp_path):
    env, _, _ = clean_probe
    env['CONDA_PREFIX'] = str(tmp_path / 'missing-prefix')
    result = run(['bash', str(SCRIPTS / script)], env)
    assert result.returncode != 0
    assert 'WRONG_INTERPRETER' not in result.stderr
    assert 'gnina-studio' in result.stderr
    assert str(tmp_path) not in result.stderr


def test_named_environment_alone_is_not_enough(clean_probe, tmp_path):
    env, _, _ = clean_probe
    fake = tmp_path / 'fake-prefix' / 'bin'
    fake.mkdir(parents=True)
    (fake / 'python').symlink_to(Path(sys.prefix) / 'bin/python')
    env['CONDA_PREFIX'] = str(fake.parent)
    result = run(['bash', 'scripts/environment-status.sh'], env)
    assert result.returncode != 0
    assert 'prefix' in result.stderr.lower()


def test_environment_report_uses_metadata_not_scientific_imports(clean_probe):
    env, poison, marker = clean_probe
    result = run(['bash', 'scripts/environment-status.sh'], env)
    assert result.returncode == 0, result.stderr
    assert 'Python:' in result.stdout and 'fastapi:' in result.stdout
    assert 'uvicorn:' in result.stdout and 'pydantic:' in result.stdout
    assert 'ProLIF 2.2.1' in result.stdout and 'owner-reported' in result.stdout
    assert 'not integrated' in result.stdout
    assert str(poison) not in result.stdout
    assert not marker.exists()


def test_review_check_stops_on_dependency_failure_and_selects_review_tests(tmp_path):
    # Exercise the actual shell selection and isolation with recording stand-ins.
    scripts = tmp_path / 'scripts'
    scripts.mkdir()
    for name in ('check.sh', 'review-suite.sh'):
        shutil.copyfile(SCRIPTS / name, scripts / name)
    (scripts / 'environment-status.sh').write_text('echo environment-probe\n')
    (scripts / 'review-python.sh').write_text(
        'review_python_init() { :; }\n'
        'review_python() { printf "%s\\n" "$*"; '
        'printf "WORKSPACE=%s CONFIG=%s ENGINE=%s\\n" "$GNINA_STUDIO_WORKSPACE" '
        '"$GNINA_STUDIO_WORKSPACE_CONFIG" "${GNINA_STUDIO_ENGINE_ENABLED:-off}"; '
        'if [[ "$*" == "-m pip check" ]]; then return "${FAIL_CHECK:-0}"; fi; }\n')
    tests = tmp_path / 'tests'; tests.mkdir()
    for path in (*ROOT.glob('tests/test_*.py'), *ROOT.glob('tests/*.cjs')):
        (tests / path.name).touch()
    fake_bin = tmp_path / 'bin'; fake_bin.mkdir()
    node = fake_bin / 'node'; node.write_text('#!/bin/sh\nprintf "NODE %s\\n" "$*"\n'); node.chmod(0o755)
    owner = tmp_path / 'owner'; owner.mkdir(); marker = owner / 'workspace.json'; marker.write_text('untouched')
    env = dict(os.environ, CONDA_DEFAULT_ENV='gnina-studio', FAIL_CHECK='1',
               PATH=str(fake_bin)+os.pathsep+os.environ['PATH'],
               GNINA_STUDIO_WORKSPACE=str(owner), GNINA_STUDIO_WORKSPACE_CONFIG=str(marker),
               GNINA_STUDIO_ENGINE_ENABLED='1')
    failed = run(['bash', str(scripts / 'check.sh')], env, tmp_path)
    assert failed.returncode != 0 and '-m pip check' in failed.stdout
    assert 'pytest' not in failed.stdout and 'NODE --test' not in failed.stdout
    diagnostic = run(['bash', str(scripts / 'check.sh'), '--diagnostic'], env, tmp_path)
    assert diagnostic.returncode != 0 and '-m pytest' in diagnostic.stdout
    env['FAIL_CHECK'] = '0'
    ok = run(['bash', str(scripts / 'check.sh')], env, tmp_path)
    assert ok.returncode == 0, ok.stderr
    assert '-m pytest' in ok.stdout and 'NODE --test' in ok.stdout
    for suite in (*ROOT.glob('tests/test_engine*.py'), ROOT/'tests/test_prolif_runtime.py',
                  ROOT/'tests/test_fullinput_error_integrity.py', ROOT/'tests/test_stage4_results_ui.cjs',
                  ROOT/'tests/test_stage6_prolif_ui.cjs'):
        assert f'tests/{suite.name}' not in ok.stdout
    assert 'tests/test_workspace_preferences.py::test_loopback_server_restart' in ok.stdout
    assert 'tests/test_studio_settings.cjs' in ok.stdout
    assert str(owner) not in ok.stdout and 'ENGINE=off' in ok.stdout
    assert marker.read_text() == 'untouched'
    (tests / 'test_unclassified.py').touch()
    unknown = run(['bash', str(scripts / 'check.sh')], env, tmp_path)
    assert unknown.returncode != 0 and 'Unclassified review test' in unknown.stderr
    assert '-m pytest' not in unknown.stdout
