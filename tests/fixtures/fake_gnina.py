#!/usr/bin/env python3
"""TEST STUB. This is NOT GNINA and produces no scientific output.

Behaviour is chosen by the first line of the ligand file so tests can exercise the runner.
"""
import gzip
import os
import signal
import subprocess
import sys
import time


def main():
    args = sys.argv[1:]
    opts = dict(zip(args[::2], args[1::2]))
    with open(opts['-l'], 'rb') as handle:
        mode = handle.readline().decode().strip()
    out = opts['-o']
    print('gnina v0.0.0 FAKE-STUB (not GNINA)', flush=True)

    def write_output(payload=b'FAKE POSES\n'):
        with gzip.open(out, 'wb') as g:
            g.write(payload)

    if mode == 'ok':
        write_output()
    elif mode == 'fail':
        print('stub failure', file=sys.stderr)
        sys.exit(3)
    elif mode == 'nooutput':
        pass
    elif mode == 'envdump':
        lines = [f'{k}={v}' for k, v in sorted(os.environ.items())]
        lines.append('ARGS=' + ' '.join(args))
        write_output(('\n'.join(lines) + '\n').encode())
    elif mode in ('sleep', 'child', 'ignoreterm'):
        if mode == 'ignoreterm':
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
        if mode in ('child', 'ignoreterm'):
            child = subprocess.Popen([sys.executable, '-c',
                                      'import signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(60)']
                                     if mode == 'ignoreterm' else [sys.executable, '-c', 'import time; time.sleep(60)'])
            with open('child.pid', 'w') as handle:
                handle.write(str(child.pid))
        with open('started', 'w') as handle:
            handle.write('1')
        time.sleep(60)
    elif mode == 'biglog':
        sys.stdout.write('x' * 50000)
        sys.stdout.flush()
        time.sleep(60)
    elif mode == 'bigout':
        try:
            with open(out, 'wb') as handle:
                for _ in range(100):
                    handle.write(b'y' * 1000)
                    handle.flush()
        except OSError:
            pass
        time.sleep(60)
    else:
        sys.exit(9)


main()
