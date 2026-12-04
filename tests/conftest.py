import importlib

import pytest


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """A Flask test client using local disk + SQLite in a temporary folder."""
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("DB_BACKEND", "sqlite")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("CLOUDSHELF_FORCE_LOCAL", "1")  # never probe real metadata servers

    import cloud_info
    cloud_info._cache = None

    import main
    main = importlib.reload(main)  # re-create storage/db with the env above
    main.app.config.update(TESTING=True)

    with main.app.test_client() as test_client:
        yield test_client

    cloud_info._cache = None
