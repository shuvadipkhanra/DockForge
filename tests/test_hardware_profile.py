from fastapi.testclient import TestClient

from backend.engine.hardware import compute_hardware_profile
from backend.main import app


def test_laptop_safe_profile_for_tuf_f15_specs():
    prof = compute_hardware_profile(
        logical_cpus=16,
        ram_total_mib=15605,
        ram_available_mib=8700,
        gpus=[{'index': '0', 'uuid': 'GPU-1111', 'name': 'RTX 3050 Mobile', 'driver_version': '550.163.01', 'memory_total_mib': 4096}],
        environ={},
    )
    assert prof['tier'] == 'laptop_safe'
    assert prof['sequential_engines'] is True
    assert prof['max_concurrent_jobs'] == 1
    assert prof['recommended']['gnina_cpu'] == 6
    assert prof['recommended']['vina_cpu'] == 6
    assert prof['recommended']['gnina_cnn_scoring'] == 'rescore'


def test_workstation_profile_for_4090_30core():
    prof = compute_hardware_profile(
        logical_cpus=30,
        ram_total_mib=65536,
        ram_available_mib=52000,
        gpus=[{'index': '0', 'uuid': 'GPU-4090', 'name': 'RTX 4090', 'driver_version': '555.0', 'memory_total_mib': 24564}],
        environ={},
    )
    assert prof['tier'] == 'workstation'
    assert prof['sequential_engines'] is True
    assert prof['max_concurrent_jobs'] == 1
    assert prof['recommended']['gnina_cpu'] == 16
    assert prof['recommended']['vina_cpu'] == 24


def test_cpu_only_and_env_overrides():
    prof = compute_hardware_profile(
        logical_cpus=8,
        ram_total_mib=16384,
        ram_available_mib=8192,
        gpus=[],
        environ={'DOCKFORGE_GNINA_CPU': '4', 'DOCKFORGE_VINA_CPU': '5'},
    )
    assert prof['tier'] == 'cpu_only'
    assert prof['gpu_available'] is False
    assert prof['recommended']['gnina_cpu'] == 4
    assert prof['recommended']['vina_cpu'] == 5


def test_hardware_api_endpoint():
    with TestClient(app, base_url='http://127.0.0.1') as client:
        r = client.get('/api/v1/hardware')
    assert r.status_code == 200
    body = r.json()
    assert body['sequential_engines'] is True
    assert body['max_concurrent_jobs'] == 1
    assert body['tier'] in ('laptop_safe', 'workstation', 'cpu_only')
    assert body['recommended']['gnina_cpu'] >= 1
    assert body['recommended']['vina_cpu'] >= 1
