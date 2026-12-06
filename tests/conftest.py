import importlib

import pytest

ENV_TO_CLEAR = ("APP_PASSWORD", "QUOTA_MB", "MAX_UPLOAD_MB", "TRUST_PROXY", "SECRET_KEY")


@pytest.fixture()
def make_app(tmp_path, monkeypatch):
    """Build the app against a temporary folder. Pass env vars as keyword arguments."""
    import cloud_info

    def build(**env):
        for name in ENV_TO_CLEAR:
            monkeypatch.delenv(name, raising=False)
        settings = {
            "STORAGE_BACKEND": "local",
            "DB_BACKEND": "sqlite",
            "UPLOAD_DIR": tmp_path / "uploads",
            "SQLITE_PATH": tmp_path / "test.db",
            "CLOUDSHELF_FORCE_LOCAL": "1",  # never probe real metadata servers
            **env,
        }
        for name, value in settings.items():
            monkeypatch.setenv(name, str(value))
        cloud_info._cache = None

        import main
        module = importlib.reload(main)  # re-create storage/db with the env above
        module.app.config.update(TESTING=True)
        return module

    yield build
    cloud_info._cache = None


@pytest.fixture()
def app_module(make_app):
    return make_app()


@pytest.fixture()
def client(app_module):
    with app_module.app.test_client() as test_client:
        yield test_client
