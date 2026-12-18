"""GS-09B execution core, tested against a fake GNINA stub (never real GNINA, never a real GPU)."""
import base64
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import time
import unittest
from unittest import mock

import engine_helpers as h
from backend.engine import command, store as store_module
from backend.engine.settings import EngineConfigError, engine_ready, load_settings
from backend.engine.spec import MAX_INPUT_BYTES, SpecError, parse_request
from backend.engine.store import (EngineJobConflict, EngineJobLimit, EngineJobStore, EngineRefused,
                                  EngineStoreError)

ENGINE_SOURCES = sorted((Path(__file__).resolve().parents[1] / 'backend' / 'engine').glob('*.py'))


class Base(unittest.TestCase):
    timeout = '60'

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='gs09b-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / 'bin').mkdir()
        (self.tmp / 'ws').mkdir()
        self.env = h.make_environment(self.tmp / 'bin', self.timeout)
        self.settings = load_settings(self.env)
        for name, value in (('GRACE_SECONDS', 0.3),):
            patcher = mock.patch.object(store_module, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.store = EngineJobStore(self.tmp / 'ws', self.settings)
        self.store.initialize()
        self.addCleanup(self.reap)

    def reap(self):
        self.drop_runtime()

    def drop_runtime(self):
        """Kill and reap any process a test left behind and close its log handles."""
        for ident in list(self.store._runtime):
            runtime = self.store._runtime.pop(ident)
            try:
                os.killpg(runtime['proc'].pid, 9)
            except OSError:
                pass
            try:
                runtime['proc'].wait(timeout=3)
            except Exception:
                pass
            for handle in (runtime['out'], runtime['err']):
                handle.close()

    def submit(self, mode='ok', **extra):
        return self.store.create(parse_request(h.request_body(mode, **extra)))

    def run_until(self, ident, states, limit=15):
        end = time.monotonic() + limit
        while time.monotonic() < end:
            self.store.tick()
            record = self.store.get(ident)
            if record['status'] in states:
                return record
            time.sleep(0.05)
        self.fail(f'no state in {states}; last {self.store.get(ident)["status"]}')

    def child_pid(self, record):
        path = Path(record['directory']) / 'work' / 'child.pid'
        end = time.monotonic() + 5
        while time.monotonic() < end and not path.exists():
            time.sleep(0.05)
        return int(path.read_text())


class SpecAndCommand(unittest.TestCase):
    def test_rejects_unknown_fields_and_bad_values(self):
        good = h.request_body()
        bad_bodies = [
            {**good, 'cpu': True}, {**good, 'no_gpu': True}, {**good, 'device': 0},
            {**good, 'exhaustiveness': True}, {**good, 'exhaustiveness': 8.5}, {**good, 'exhaustiveness': 0},
            {**good, 'exhaustiveness': 65}, {**good, 'autobox_add': -1}, {**good, 'autobox_add': 21},
            {**good, 'autobox_add': 'x'}, {**good, 'cnn_scoring': 'rescore; rm -rf /'},
            {**good, 'cnn_scoring': 3}, [], 'text',
        ]
        for body in bad_bodies:
            with self.subTest(body=str(body)[:40]), self.assertRaises(SpecError):
                parse_request(body)
        for key in ('receptor', 'ligand', 'autobox_ligand'):
            body = dict(good)
            del body[key]
            with self.assertRaises(SpecError):
                parse_request(body)

    def test_rejects_hostile_names_and_bad_files(self):
        for name in ('../x.pdb', 'a b.pdb', 'x;rm.pdb', '$(id).pdb', 'a/b.pdb', '.hidden.pdb', 'x.exe', 'x.pdb\n', '',
                     'a' * 70 + '.pdb'):
            body = h.request_body()
            body['receptor']['name'] = name
            with self.subTest(name=name), self.assertRaises(SpecError):
                parse_request(body)
        body = h.request_body()
        body['ligand']['data_base64'] = '!!!notbase64'
        with self.assertRaises(SpecError):
            parse_request(body)
        body = h.request_body()
        body['receptor']['data_base64'] = h.b64(b'AT\x00OM')
        with self.assertRaises(SpecError):
            parse_request(body)
        body = h.request_body()
        body['ligand'] = {'name': 'l.sdf.gz', 'data_base64': h.b64(b'not gzip')}
        with self.assertRaises(SpecError):
            parse_request(body)
        body = h.request_body()
        body['receptor']['data_base64'] = h.b64(b'A' * (MAX_INPUT_BYTES + 1))
        with self.assertRaises(SpecError):
            parse_request(body)
        body = h.request_body()
        body['receptor']['data_base64'] = ''
        with self.assertRaises(SpecError):
            parse_request(body)

    def test_argv_allowlist_and_defense_in_depth(self):
        spec = parse_request(h.request_body(exhaustiveness=16, autobox_add=4.5, cnn_scoring='none'))
        argv = command.build_argv('/opt/g/gnina', '/ws/engine-jobs/j', spec)
        self.assertEqual(argv[0], '/opt/g/gnina')
        self.assertEqual(argv[argv.index('--autobox_add') + 1], '4.5')
        self.assertEqual(argv[argv.index('--exhaustiveness') + 1], '16')
        self.assertEqual(argv[argv.index('--cnn_scoring') + 1], 'none')
        self.assertTrue(argv[argv.index('-o') + 1].startswith('/ws/engine-jobs/j/output/'))
        for flag in ('--device', '--config', '-x', '--out_flex'):
            with self.subTest(flag=flag), self.assertRaises(command.CommandError):
                command.check_argv(argv + [flag, '1'], '/opt/g/gnina', '/ws/engine-jobs/j')
        for bad in (argv + ['--exhaustiveness'], argv[:-1] + ['--evil'], ['other'] + argv[1:]):
            with self.assertRaises(command.CommandError):
                command.check_argv(bad, '/opt/g/gnina', '/ws/engine-jobs/j')
        outside = list(argv)
        outside[outside.index('-r') + 1] = '/etc/passwd'
        with self.assertRaises(command.CommandError):
            command.check_argv(outside, '/opt/g/gnina', '/ws/engine-jobs/j')

    def test_number_formatting_has_no_exponent(self):
        self.assertEqual(command.format_number(0.00001), '0')
        self.assertEqual(command.format_number(4), '4')
        self.assertEqual(command.format_number(2.50), '2.5')

    def test_static_scan_no_shell(self):
        text = '\n'.join(p.read_text() for p in ENGINE_SOURCES)
        for forbidden in ('shell=True', 'os.system', 'os.popen', 'eval(', 'exec(', 'import socket'):
            self.assertNotIn(forbidden, text, forbidden)
        self.assertIn('shell=False', text)


class Settings(unittest.TestCase):
    def test_disabled_by_default(self):
        self.assertIsNone(load_settings({}))
        self.assertFalse(engine_ready({}))
        self.assertIsNone(load_settings({'GNINA_STUDIO_ENGINE_ENABLED': '0'}))
        self.assertIsNone(load_settings({'GNINA_STUDIO_ENGINE_ENABLED': 'true'}))

    def test_enabled_requires_complete_valid_configuration(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        env = h.make_environment(tmp)
        self.assertTrue(engine_ready(env))
        variants = {
            'GNINA_STUDIO_GNINA_PATH': ['relative/gnina', '/nonexistent/gnina', str(tmp)],
            'GNINA_STUDIO_GNINA_SHA256': ['', 'abc', 'Z' * 64],
            'GNINA_STUDIO_GPU_UUID': ['', '0', 'GPU-123', 'all'],
            'GNINA_STUDIO_ENGINE_TIMEOUT_SECONDS': ['x', '0', '999999999'],
            'GNINA_STUDIO_ENGINE_LIBRARY_PATH': ['relative', '/nonexistent/dir'],
            'GNINA_STUDIO_NVIDIA_SMI': ['/nonexistent/smi', str(tmp)],
        }
        for key, values in variants.items():
            for value in values:
                with self.subTest(key=key, value=value):
                    broken = dict(env, **{key: value})
                    with self.assertRaises(EngineConfigError):
                        load_settings(broken)
                    self.assertFalse(engine_ready(broken))
        for key in ('GNINA_STUDIO_GNINA_PATH', 'GNINA_STUDIO_GNINA_SHA256', 'GNINA_STUDIO_GPU_UUID'):
            broken = dict(env)
            del broken[key]
            with self.assertRaises(EngineConfigError):
                load_settings(broken)

    def test_nothing_is_created_when_disabled(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        self.assertIsNone(load_settings({}))
        self.assertEqual(list(tmp.iterdir()), [])


class Lifecycle(Base):
    def test_successful_run_records_everything(self):
        queued = self.submit('ok', exhaustiveness=4)
        self.assertEqual(queued['status'], 'queued')
        record = self.run_until(queued['id'], {'succeeded', 'failed'})
        self.assertEqual(record['status'], 'succeeded', record)
        self.assertEqual(record['exit_code'], 0)
        spec = parse_request(h.request_body('ok', exhaustiveness=4))
        for role, item in spec.files.items():
            self.assertEqual(record['inputs'][role]['sha256'], hashlib.sha256(item.data).hexdigest())
            self.assertEqual(record['inputs'][role]['size'], len(item.data))
        self.assertEqual(record['binary']['sha256'], self.settings.binary_sha256)
        self.assertTrue(record['binary']['banner'].startswith('gnina v0.0.0 FAKE-STUB'))
        self.assertEqual(record['gpu']['uuid'], h.GPU_UUID)
        self.assertEqual(record['gpu']['driver_version'], '999.99')
        self.assertEqual(record['argv_sha256'], command.argv_digest(record['argv']))
        self.assertIsInstance(record['argv'], list)
        job = Path(record['directory'])
        output = job / 'output' / 'docked.sdf.gz'
        self.assertEqual(record['output']['sha256'], hashlib.sha256(output.read_bytes()).hexdigest())
        for name in ('stdout', 'stderr'):
            data = (job / 'logs' / f'{name}.log').read_bytes()
            self.assertEqual(record['logs'][name], {'sha256': hashlib.sha256(data).hexdigest(), 'size': len(data)})
        self.assertEqual([e['event'] for e in record['events']], ['queued', 'started', 'succeeded'])
        for flag in ('execution_verified', 'association_verified', 'scientifically_validated', 'demonstration'):
            self.assertIs(record[flag], False)
        self.assertEqual(record['process']['pgid'], record['process']['pid'])
        self.assertEqual(oct((job / 'inputs' / 'receptor.pdb').stat().st_mode & 0o777), '0o600')
        self.assertEqual(oct(job.stat().st_mode & 0o777), '0o700')
        self.assertEqual(self.store.list()['jobs'][0]['id'], record['id'])

    def test_gpu_pinning_and_clean_environment(self):
        with mock.patch.dict(os.environ, {'SECRET_CANARY': 'leak', 'LD_PRELOAD': '/evil.so'}):
            record = self.run_until(self.submit('envdump')['id'], {'succeeded', 'failed'})
        self.assertEqual(record['status'], 'succeeded', record)
        text = gzip.decompress((Path(record['directory']) / 'output' / 'docked.sdf.gz').read_bytes()).decode()
        env = dict(line.split('=', 1) for line in text.splitlines() if '=' in line and not line.startswith('ARGS'))
        self.assertEqual(env['CUDA_VISIBLE_DEVICES'], h.GPU_UUID)
        self.assertNotIn('SECRET_CANARY', env)
        self.assertNotIn('LD_PRELOAD', env)
        self.assertNotIn('--no_gpu', text)
        self.assertTrue(env['HOME'].endswith('/work'))

    def test_library_path_is_passed_only_when_configured(self):
        libs = self.tmp / 'libs'
        libs.mkdir()
        self.store.settings = load_settings(dict(self.env, GNINA_STUDIO_ENGINE_LIBRARY_PATH=str(libs)))
        record = self.run_until(self.submit('envdump')['id'], {'succeeded', 'failed'})
        text = gzip.decompress((Path(record['directory']) / 'output' / 'docked.sdf.gz').read_bytes()).decode()
        self.assertIn(f'LD_LIBRARY_PATH={libs}', text)

    def test_nonzero_exit_and_missing_output(self):
        failed = self.run_until(self.submit('fail')['id'], {'failed', 'succeeded'})
        self.assertEqual((failed['status'], failed['error_code'], failed['exit_code']), ('failed', 'nonzero_exit', 3))
        none = self.run_until(self.submit('nooutput')['id'], {'failed', 'succeeded'})
        self.assertEqual((none['status'], none['error_code']), ('failed', 'no_output'))
        self.assertIsNone(none['output'])

    def test_one_job_at_a_time_and_cancel_queued(self):
        first, second = self.submit('sleep'), self.submit('ok')
        self.store.tick()
        statuses = [self.store.get(i['id'])['status'] for i in (first, second)]
        self.assertEqual(statuses, ['running', 'queued'])
        cancelled = self.store.cancel(second['id'])
        self.assertEqual(cancelled['status'], 'cancelled')
        self.assertFalse((Path(second['directory']) / 'logs' / 'stdout.log').exists())
        stopped = self.store.cancel(first['id'])
        self.assertEqual(stopped['status'], 'cancelled')

    def test_cancel_running_kills_the_whole_group(self):
        job = self.submit('child')
        running = self.run_until(job['id'], {'running'})
        child = self.child_pid(running)
        self.assertTrue(h.alive(child) and h.alive(running['process']['pid']))
        done = self.store.cancel(job['id'])
        self.assertEqual(done['status'], 'cancelled')
        self.assertTrue(done['cancel_requested'])
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and (h.alive(child) or h.alive(running['process']['pid'])):
            time.sleep(0.05)
        self.assertFalse(h.alive(child))
        self.assertFalse(h.alive(running['process']['pid']))
        with self.assertRaises(EngineJobConflict):
            self.store.cancel(job['id'])
        self.assertIsNone(self.store.cancel('00000000-0000-4000-8000-000000000000'))

    def test_cancel_escalates_to_kill_when_term_is_ignored(self):
        job = self.submit('ignoreterm')
        running = self.run_until(job['id'], {'running'})
        child = self.child_pid(running)
        start = time.monotonic()
        done = self.store.cancel(job['id'])
        self.assertEqual(done['status'], 'cancelled')
        self.assertLess(time.monotonic() - start, 5)
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and h.alive(child):
            time.sleep(0.05)
        self.assertFalse(h.alive(child))


class Timeout(Base):
    timeout = '1'

    def test_timeout_kills_process_and_children(self):
        job = self.submit('child')
        running = self.run_until(job['id'], {'running'})
        child = self.child_pid(running)
        record = self.run_until(job['id'], {'failed', 'succeeded'}, limit=15)
        self.assertEqual((record['status'], record['error_code']), ('failed', 'timeout'))
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and h.alive(child):
            time.sleep(0.05)
        self.assertFalse(h.alive(child))


class Limits(Base):
    def test_log_limit(self):
        with mock.patch.object(store_module, 'MAX_LOG_BYTES', 1000):
            record = self.run_until(self.submit('biglog')['id'], {'failed', 'succeeded'})
        self.assertEqual((record['status'], record['error_code']), ('failed', 'log_limit'))

    def test_output_limit(self):
        with mock.patch.object(store_module, 'MAX_OUTPUT_BYTES', 2000):
            record = self.run_until(self.submit('bigout')['id'], {'failed', 'succeeded'})
        self.assertEqual((record['status'], record['error_code']), ('failed', 'output_limit'))
        self.assertIsNone(record['output'])

    def test_active_job_limit(self):
        with mock.patch.object(store_module, 'MAX_QUEUED', 2):
            self.submit('sleep')
            self.submit('sleep')
            with self.assertRaises(EngineJobLimit):
                self.submit('sleep')
        self.assertEqual(len(self.store.list()['jobs']), 2)
        self.store.shutdown()

    def test_total_job_limit(self):
        with mock.patch.object(store_module, 'MAX_JOBS', 1):
            self.submit('ok')
            with self.assertRaises(EngineJobLimit):
                self.submit('ok')


class Refusals(Base):
    def test_missing_gpu_refused_at_create_and_leaves_no_job(self):
        h.nvidia_smi(self.tmp / 'bin', h.OTHER_UUID)
        with self.assertRaises(EngineRefused) as caught:
            self.submit('ok')
        self.assertEqual(caught.exception.code, 'gpu_unavailable')
        self.assertEqual(self.store.list()['jobs'], [])
        self.assertFalse((self.tmp / 'ws' / 'engine-jobs').exists())

    def test_gpu_lost_before_start_means_no_run_and_no_cpu_fallback(self):
        job = self.submit('ok')
        h.nvidia_smi(self.tmp / 'bin', h.OTHER_UUID)
        record = self.run_until(job['id'], {'failed', 'succeeded'})
        self.assertEqual((record['status'], record['error_code']), ('failed', 'gpu_unavailable'))
        self.assertIsNone(record['process'])
        self.assertFalse((Path(record['directory']) / 'logs' / 'stdout.log').exists())

    def test_binary_hash_mismatch_refused(self):
        job = self.submit('ok')
        binary = Path(self.settings.binary)
        binary.write_text(binary.read_text() + '\n# tampered\n')
        record = self.run_until(job['id'], {'failed', 'succeeded'})
        self.assertEqual((record['status'], record['error_code']), ('failed', 'binary_hash_mismatch'))
        self.assertIsNone(record['process'])

    def test_input_tampering_refused(self):
        job = self.submit('ok')
        path = Path(job['directory']) / 'inputs' / 'receptor.pdb'
        path.write_text('changed')
        record = self.run_until(job['id'], {'failed', 'succeeded'})
        self.assertEqual((record['status'], record['error_code']), ('failed', 'input_changed'))
        self.assertIsNone(record['process'])

    def test_input_symlink_refused(self):
        job = self.submit('ok')
        path = Path(job['directory']) / 'inputs' / 'ligand.sdf'
        path.unlink()
        path.symlink_to(self.tmp / 'bin' / 'fake-gnina')
        record = self.run_until(job['id'], {'failed', 'succeeded'})
        self.assertEqual(record['error_code'], 'input_changed')


class Recovery(Base):
    def test_restart_stops_leftover_process_group_and_marks_interrupted(self):
        job = self.submit('child')
        running = self.run_until(job['id'], {'running'})
        child, leader = self.child_pid(running), running['process']['pid']
        old = self.store._runtime[job['id']]['proc']
        import threading
        threading.Thread(target=old.wait, daemon=True).start()  # reap like init would after a real crash
        fresh = EngineJobStore(self.tmp / 'ws', self.settings)
        fresh.initialize()
        record = fresh.get(job['id'])
        self.assertEqual((record['status'], record['error_code']), ('interrupted', 'interrupted'))
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline and (h.alive(child) or h.alive(leader)):
            time.sleep(0.05)
        self.assertFalse(h.alive(child))
        self.assertFalse(h.alive(leader))

    def test_restart_marks_queued_interrupted_and_keeps_terminal_records(self):
        done = self.run_until(self.submit('ok')['id'], {'succeeded'})
        queued = self.submit('ok')
        fresh = EngineJobStore(self.tmp / 'ws', self.settings)
        fresh.initialize()
        self.assertEqual(fresh.get(done['id']), done)
        self.assertEqual(fresh.get(queued['id'])['status'], 'interrupted')

    def test_recovery_ignores_a_reused_pid_with_a_different_identity(self):
        job = self.submit('sleep')
        running = self.run_until(job['id'], {'running'})
        with self.store.database() as con:
            rec = self.store._records(con)[0]
            rec['process']['start_ticks'] += 1  # the pid now "belongs" to someone else
            self.store._save(con, rec)
        fresh = EngineJobStore(self.tmp / 'ws', self.settings)
        fresh.initialize()
        self.assertEqual(fresh.get(job['id'])['status'], 'interrupted')
        self.assertTrue(h.alive(running['process']['pid']))  # an unverified process is never signalled
        self.drop_runtime()

    def test_shutdown_kills_running_and_interrupts_active_jobs(self):
        first, second = self.submit('child'), self.submit('ok')
        running = self.run_until(first['id'], {'running'})
        child = self.child_pid(running)
        self.store.shutdown()
        self.assertEqual(self.store.get(first['id'])['status'], 'interrupted')
        self.assertEqual(self.store.get(second['id'])['status'], 'interrupted')
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline and h.alive(child):
            time.sleep(0.05)
        self.assertFalse(h.alive(child))
        self.assertFalse(self.store.worker_available)


class Integrity(Base):
    def rewrite(self, fn, fix_digest):
        con = sqlite3.connect(self.store.path)
        ident, text = con.execute('SELECT id, record FROM engine_jobs').fetchone()
        rec = json.loads(text)
        fn(rec)
        new = json.dumps(rec, sort_keys=True, separators=(',', ':'), ensure_ascii=True)
        digest = hashlib.sha256(new.encode()).hexdigest() if fix_digest else con.execute(
            'SELECT digest FROM engine_jobs').fetchone()[0]
        con.execute('UPDATE engine_jobs SET record=?, digest=?', (new, digest))
        con.commit()
        con.close()
        return ident

    def test_edited_record_is_rejected(self):
        job = self.submit('ok')
        self.rewrite(lambda r: r.update(argv=['evil']), fix_digest=False)
        with self.assertRaises(EngineStoreError):
            self.store.get(job['id'])
        with self.assertRaises(EngineStoreError):
            self.store.list()

    def test_structurally_invalid_records_are_rejected_even_with_a_valid_digest(self):
        job = self.submit('ok')
        mutations = [
            lambda r: r.update(execution_verified=True),
            lambda r: r.update(scientifically_validated=True),
            lambda r: r.update(association_verified=True),
            lambda r: r.update(demonstration=True),
            lambda r: r.update(status='succeeded'),
            lambda r: r.update(error_code='nonzero_exit', error='made up'),
            lambda r: r.update(extra='field'),
            lambda r: r.update(id='00000000-0000-4000-8000-000000000000'),
            lambda r: r.update(events=[]),
        ]
        original = sqlite3.connect(self.store.path).execute('SELECT record, digest FROM engine_jobs').fetchone()
        for mutate in mutations:
            with self.subTest(mutation=mutations.index(mutate)):
                con = sqlite3.connect(self.store.path)
                con.execute('UPDATE engine_jobs SET record=?, digest=?', original)
                con.commit()
                con.close()
                self.rewrite(mutate, fix_digest=True)
                with self.assertRaises(EngineStoreError):
                    self.store.get(job['id'])

    def test_foreign_schema_is_refused(self):
        con = sqlite3.connect(self.store.path)
        con.execute('CREATE TABLE extra (x)')
        con.commit()
        con.close()
        with self.assertRaises(EngineStoreError):
            EngineJobStore(self.tmp / 'ws', self.settings).initialize()

    def test_symlinked_storage_is_refused(self):
        other = self.tmp / 'other'
        other.mkdir()
        (other / 'engine-jobs.sqlite3').write_bytes(b'')
        (other / 'engine-jobs.sqlite3').rename(other / 'real.sqlite3')
        (other / 'ws').mkdir()
        (other / 'ws' / 'engine-jobs.sqlite3').symlink_to(other / 'real.sqlite3')
        with self.assertRaises(EngineStoreError):
            EngineJobStore(other / 'ws', self.settings).initialize()

    def test_symlinked_jobs_directory_is_refused(self):
        target = self.tmp / 'elsewhere'
        target.mkdir()
        shutil.rmtree(self.tmp / 'ws' / 'engine-jobs', ignore_errors=True)
        (self.tmp / 'ws' / 'engine-jobs').symlink_to(target)
        with self.assertRaises(EngineStoreError):
            self.submit('ok')
        self.assertEqual(list(target.iterdir()), [])

    def test_alias_of_project_database_is_refused(self):
        ws = self.tmp / 'ws2'
        ws.mkdir()
        (ws / 'projects.sqlite3').symlink_to(ws / 'engine-jobs.sqlite3')
        with self.assertRaises(EngineStoreError):
            EngineJobStore(ws, self.settings).initialize()

    def test_other_databases_are_never_created_or_touched(self):
        self.run_until(self.submit('ok')['id'], {'succeeded'})
        names = sorted(p.name for p in (self.tmp / 'ws').iterdir())
        self.assertEqual(names, ['engine-jobs', 'engine-jobs.sqlite3'])


if __name__ == '__main__':
    unittest.main()
