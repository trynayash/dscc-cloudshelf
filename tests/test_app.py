import hashlib

from helpers import api_upload, first_file, upload


def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.data == b"ok"


def test_home_page_shows_platform_and_upload_area(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert b"Development laptop" in resp.data
    assert b"Drop files here" in resp.data
    assert b"Nothing on the shelf yet" in resp.data


def test_upload_list_download_delete(client):
    assert upload(client).status_code == 302

    files = client.get("/api/files").get_json()
    assert len(files) == 1
    record = files[0]
    assert record["title"] == "My notes"
    assert record["note"] == "Unit 1"
    assert record["filename"] == "notes.txt"
    assert record["size"] == len(b"hello DSCC")
    assert record["uploaded_via"] == "Development laptop"
    assert record["category"] == "Documents"
    assert record["sha256"] == hashlib.sha256(b"hello DSCC").hexdigest()
    assert record["downloads"] == 0

    download = client.get(f"/files/{record['id']}")
    assert download.status_code == 200
    assert download.data == b"hello DSCC"
    assert "attachment" in download.headers["Content-Disposition"]
    assert first_file(client)["downloads"] == 1

    assert client.post(f"/files/{record['id']}/delete").status_code == 302
    assert client.get("/api/files").get_json() == []
    assert client.get(f"/files/{record['id']}").status_code == 404


def test_multiple_uploads_are_listed(client):
    upload(client, data=b"one", title="first")
    upload(client, data=b"two", title="second")
    titles = [f["title"] for f in client.get("/api/files").get_json()]
    assert set(titles) == {"first", "second"}
    assert len(titles) == 2


def test_title_defaults_to_filename(client):
    upload(client, title="")
    assert first_file(client)["title"] == "notes.txt"


def test_filename_is_sanitised(client):
    upload(client, name="../../etc/passwd")
    filename = first_file(client)["filename"]
    assert "/" not in filename
    assert ".." not in filename


def test_upload_without_file_is_rejected(client):
    resp = client.post("/upload", data={}, content_type="multipart/form-data",
                       follow_redirects=True)
    assert b"Choose a file first" in resp.data
    assert client.get("/api/files").get_json() == []


def test_too_large_upload_is_rejected(client):
    resp = upload(client, data=b"0" * (11 * 1024 * 1024))
    assert resp.status_code == 302
    assert client.get("/api/files").get_json() == []
    flashed = client.get("/").data
    assert b"limit is 10 MB" in flashed


def test_api_upload_reports_each_failure(client):
    resp = api_upload(client, data=b"0" * (11 * 1024 * 1024))
    assert resp.status_code == 413
    assert resp.get_json()["results"][0]["code"] == "too_large"


def test_oversized_request_gets_json_error_on_api(client):
    resp = client.post("/api/upload", data=b"x" * (33 * 1024 * 1024),
                       content_type="multipart/form-data; boundary=x")
    assert resp.status_code == 413
    assert resp.get_json()["error"] == "request_entity_too_large"


def test_empty_file_is_rejected(client):
    resp = api_upload(client, data=b"")
    assert resp.status_code == 400
    assert resp.get_json()["results"][0]["code"] == "empty_file"


def test_delete_unknown_file_is_harmless(client):
    assert client.post("/files/does-not-exist/delete").status_code == 302


def test_api_info_reports_backends(client):
    info = client.get("/api/info").get_json()
    assert info["provider"] == "Local machine"
    assert info["model"] == "Local"
    assert info["storage"].startswith("Local disk")
    assert info["database"].startswith("SQLite")
    assert info["requests_served"] >= 1


def test_security_headers_are_set(client):
    resp = client.get("/")
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "SAMEORIGIN"
    assert "script-src" not in resp.headers["Content-Security-Policy"]
    assert "default-src 'self'" in resp.headers["Content-Security-Policy"]
    assert resp.headers["Cache-Control"] == "no-store"


def test_html_404_and_json_404(client):
    page = client.get("/files/nope")
    assert page.status_code == 404
    assert b"does not exist" in page.data
    assert b"<html" in page.data
    api = client.get("/api/files/nope")
    assert api.status_code == 404
    assert api.get_json()["error"] == "not_found"


def test_server_error_is_handled(client, app_module, monkeypatch):
    def boom(*_args, **_kwargs):
        raise RuntimeError("database exploded")

    monkeypatch.setattr(app_module.db, "list_files", boom)
    resp = client.get("/")
    assert resp.status_code == 500
    assert b"Something went wrong" in resp.data
    assert client.get("/api/files").status_code == 500
