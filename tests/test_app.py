import io


def upload(client, data=b"hello DSCC", name="notes.txt", title="My notes", note="Unit 1"):
    return client.post(
        "/upload",
        data={"file": (io.BytesIO(data), name), "title": title, "note": note},
        content_type="multipart/form-data",
    )


def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.data == b"ok"


def test_home_page_shows_platform_and_form(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert b"Development laptop" in resp.data
    assert b"Upload a file" in resp.data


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

    download = client.get(f"/files/{record['id']}")
    assert download.status_code == 200
    assert download.data == b"hello DSCC"
    assert "attachment" in download.headers["Content-Disposition"]

    assert client.post(f"/files/{record['id']}/delete").status_code == 302
    assert client.get("/api/files").get_json() == []
    assert client.get(f"/files/{record['id']}").status_code == 404


def test_multiple_uploads_are_listed(client):
    upload(client, title="first")
    upload(client, title="second")
    titles = [f["title"] for f in client.get("/api/files").get_json()]
    assert set(titles) == {"first", "second"}
    assert len(titles) == 2


def test_title_defaults_to_filename(client):
    upload(client, title="")
    assert client.get("/api/files").get_json()[0]["title"] == "notes.txt"


def test_filename_is_sanitised(client):
    upload(client, name="../../etc/passwd")
    filename = client.get("/api/files").get_json()[0]["filename"]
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


def test_delete_unknown_file_is_harmless(client):
    assert client.post("/files/does-not-exist/delete").status_code == 302


def test_api_info_reports_backends(client):
    info = client.get("/api/info").get_json()
    assert info["provider"] == "Local machine"
    assert info["model"] == "Local"
    assert info["storage"].startswith("Local disk")
    assert info["database"].startswith("SQLite")
    assert info["requests_served"] >= 1
