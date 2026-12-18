"""Keep every test independent of the developer's shell: the engine is OFF unless a test enables it."""
import pytest

ENGINE_ENV = ('GNINA_STUDIO_ENGINE_ENABLED', 'GNINA_STUDIO_GNINA_PATH', 'GNINA_STUDIO_GNINA_SHA256',
              'GNINA_STUDIO_GPU_UUID', 'GNINA_STUDIO_ENGINE_TIMEOUT_SECONDS',
              'GNINA_STUDIO_ENGINE_LIBRARY_PATH', 'GNINA_STUDIO_NVIDIA_SMI')


@pytest.fixture(autouse=True)
def engine_env_cleared(monkeypatch):
    for name in ENGINE_ENV:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def isolated_workspace_preferences(monkeypatch, tmp_path):
    monkeypatch.setenv('GNINA_STUDIO_WORKSPACE_CONFIG', str(tmp_path / 'preferences' / 'workspace.json'))
