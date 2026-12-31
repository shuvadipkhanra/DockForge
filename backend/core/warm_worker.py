"""Persistent JSON-line worker daemon pools to eliminate Python/RDKit/ProLIF cold-start lag."""
from __future__ import annotations

import atexit
import json
import os
import queue
import select
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from backend.core.compute_scheduler import scheduler


class WarmWorkerTimeout(TimeoutError):
    pass


class WarmWorkerError(RuntimeError):
    pass


class _DaemonProcess:
    def __init__(self, argv: list[str], env: dict[str, str], lane: str) -> None:
        self.argv = argv
        self.env = env
        self.lane = lane
        self.proc: subprocess.Popen[bytes] | None = None
        self._buf = bytearray()

    def _ensure_started(self) -> subprocess.Popen[bytes]:
        if self.proc is not None and self.proc.poll() is None:
            return self.proc
        self.close()
        self._buf.clear()
        self.proc = subprocess.Popen(
            self.argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
            shell=False,
            env=self.env,
            close_fds=True,
            **scheduler.pin_kwargs(self.lane, subprocess.Popen),
        )
        return self.proc

    def request(self, payload: dict[str, Any], timeout: float, max_bytes: int = 16 * 1024 * 1024) -> dict[str, Any]:
        proc = self._ensure_started()
        assert proc.stdin is not None and proc.stdout is not None
        line = (json.dumps(payload, separators=(',', ':')) + '\n').encode('utf-8')
        try:
            proc.stdin.write(line)
            proc.stdin.flush()
        except OSError as exc:
            self.close()
            raise WarmWorkerError(f'Worker write failed: {exc}') from None

        fd = proc.stdout.fileno()
        deadline = time.monotonic() + float(timeout)
        while True:
            nl = self._buf.find(b'\n')
            if nl != -1:
                raw_line = bytes(self._buf[:nl])
                del self._buf[: nl + 1]
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                self.close()
                raise WarmWorkerTimeout('Warm worker timed out')
            ready, _, _ = select.select([fd], [], [], min(0.25, remaining))
            if not ready:
                if proc.poll() is not None:
                    err = self._drain_stderr(proc)
                    self.close()
                    raise WarmWorkerError(err or 'Worker exited unexpectedly')
                continue
            chunk = os.read(fd, 65536)
            if not chunk:
                err = self._drain_stderr(proc)
                self.close()
                raise WarmWorkerError(err or 'Worker closed stdout unexpectedly')
            self._buf.extend(chunk)
            if len(self._buf) > max_bytes:
                self.close()
                raise WarmWorkerError('Worker response exceeded size limit')

        try:
            msg = json.loads(raw_line.decode('utf-8'))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.close()
            raise WarmWorkerError('Worker returned malformed JSON') from None

        if not isinstance(msg, dict):
            raise WarmWorkerError('Worker returned unexpected payload')
        if not msg.get('ok'):
            raise WarmWorkerError(str(msg.get('error') or 'Worker execution failed'))
        return msg.get('data')

    @staticmethod
    def _drain_stderr(proc: subprocess.Popen[bytes]) -> str:
        if proc.stderr is None:
            return ''
        try:
            fd = proc.stderr.fileno()
            ready, _, _ = select.select([fd], [], [], 0.05)
            if ready:
                raw = os.read(fd, 4096).decode('utf-8', errors='replace').strip()
                if raw:
                    return raw.splitlines()[-1][:240]
        except OSError:
            pass
        return ''

    def close(self) -> None:
        if self.proc is not None:
            try:
                if self.proc.stdin:
                    self.proc.stdin.close()
            except OSError:
                pass
            try:
                if self.proc.poll() is None:
                    self.proc.terminate()
                    self.proc.wait(timeout=1.5)
            except Exception:
                try:
                    self.proc.kill()
                except OSError:
                    pass
            for s in (self.proc.stdout, self.proc.stderr):
                try:
                    if s:
                        s.close()
                except OSError:
                    pass
            self.proc = None


class WarmWorkerPool:
    """Bounded pool of persistent workers keyed by (lane, python_exe, script)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._queues: dict[tuple[str, str, str], queue.LifoQueue[_DaemonProcess]] = {}
        self._all: list[_DaemonProcess] = []
        atexit.register(self.shutdown)

    def _pool_size(self, lane: str) -> int:
        counts = scheduler.plan.to_dict()['counts']
        return max(1, min(4, int(counts.get(lane, 1))))

    def _get_queue(self, lane: str, python_exe: Path, script: Path, env: dict[str, str]) -> queue.LifoQueue[_DaemonProcess]:
        key = (lane, str(python_exe), str(script))
        with self._lock:
            q = self._queues.get(key)
            if q is None:
                size = self._pool_size(lane)
                q = queue.LifoQueue(maxsize=size)
                argv = [str(python_exe), '-E', '-B', str(script), '--daemon']
                for _ in range(size):
                    w = _DaemonProcess(argv, dict(env), lane)
                    self._all.append(w)
                    q.put(w)
                self._queues[key] = q
            return q

    def call(
        self,
        lane: str,
        python_exe: Path,
        script: Path,
        payload: dict[str, Any],
        *,
        env: dict[str, str],
        timeout: float,
        max_bytes: int = 16 * 1024 * 1024,
    ) -> Any:
        q = self._get_queue(lane, python_exe, script, env)
        worker = q.get()
        try:
            return worker.request(payload, timeout=timeout, max_bytes=max_bytes)
        except WarmWorkerError:
            # Retry once on a fresh process in case an idle daemon died between calls
            if worker.proc is None:
                return worker.request(payload, timeout=timeout, max_bytes=max_bytes)
            raise
        finally:
            q.put(worker)

    def shutdown(self) -> None:
        with self._lock:
            for w in self._all:
                w.close()
            self._all.clear()
            self._queues.clear()


warm_workers = WarmWorkerPool()
