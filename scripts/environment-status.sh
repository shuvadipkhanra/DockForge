#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/review-python.sh
review_python - <<'PY'
import importlib.metadata as metadata
import os
import platform
import site
import sys

print('Application environment status (local review commands)')
print('Python:', platform.python_version())
print('Interpreter:', sys.executable)
print('Prefix:', sys.prefix)
print('Python environment variables ignored:', bool(sys.flags.ignore_environment))
print('User site disabled:', site.ENABLE_USER_SITE is False)
print('Inherited PYTHONPATH/PYTHONHOME/PYTHONUSERBASE removed:',
      all(name not in os.environ for name in ('PYTHONPATH', 'PYTHONHOME', 'PYTHONUSERBASE')))
for group, packages in [('Runtime', ('fastapi', 'uvicorn', 'pydantic')),
                        ('Test', ('httpx', 'pytest'))]:
    print(group + ' distribution metadata (not import or compatibility tests):')
    for package in packages:
        try:
            version = metadata.version(package)
        except metadata.PackageNotFoundError:
            version = 'not installed'
        print(f'  {package}: {version}')
print('ProLIF 2.2.1 in base Conda: owner-reported, not integrated; compatibility not qualified.')
print('Dependency consistency: not tested by this command; review check reports pip check separately.')
PY
