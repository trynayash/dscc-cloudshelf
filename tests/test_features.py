import os
import time

import pytest

from helpers import api_upload, first_file, upload


def ids_for(client, **params):
    return [f["title"] for f in client.get("/api/files", query_string=params).get_json()]


@pytest.fixture()
def shelf(client, app_module):
    """Five files of different types, sizes and ages."""
    now = time.time()
    samples = [
        ("alpha-notes.txt", b"a" * 100, "Alpha notes", "cloud basics", 5),
        ("beta.png", b"\x89PNG" + b"b" * 5000, "Beta picture", "", 4),
        ("gamma.py", b"print('g')" * 50, "Gamma script", "100%_literal", 3),
        ("delta.zip", b"d" * 20000, "Delta archive", "backup", 2),
        ("epsilon.pdf", b"%PDF-1.4 e" * 30, "Epsilon report", "Cloud REPORT", 1),
    ]
    for name, data, title, note, days in samples:
        app_module.ingest(name, data, None, title, note, uploaded_ts=now - days * 86400)
    return client


# ---- search, filter, sort --------------------------------------------------

def test_search_is_case_insensitive_across_title_filename_and_note(shelf):
    assert ids_for(shelf, q="ALPHA") == ["Alpha notes"]
    assert ids_for(shelf, q="gamma.py") == ["Gamma script"]
    assert sorted(ids_for(shelf, q="cloud")) == ["Alpha notes", "Epsilon report"]
    assert ids_for(shelf, q="nothing matches this") == []


def test_search_treats_percent_and_underscore_literally(shelf):
    assert ids_for(shelf, q="100%_literal") == ["Gamma script"]
    assert ids_for(shelf, q="%") == ["Gamma script"]
    assert ids_for(shelf, q="_") == ["Gamma script"]


def test_filter_by_type(shelf):
    assert ids_for(shelf, type="Images") == ["Beta picture"]
    assert ids_for(shelf, type="Code") == ["Gamma script"]
    assert ids_for(shelf, type="Archives") == ["Delta archive"]
    assert sorted(ids_for(shelf, type="Documents")) == ["Alpha notes", "Epsilon report"]
    assert len(ids_for(shelf, type="NotACategory")) == 5   # unknown type is ignored


def test_search_and_type_combine(shelf):
    assert ids_for(shelf, q="cloud", type="Documents") == ["Epsilon report", "Alpha notes"]
    assert ids_for(shelf, q="cloud", type="Images") == []


def test_sort_orders(shelf):
    assert ids_for(shelf)[0] == "Epsilon report"                       # newest first
    assert ids_for(shelf, sort="oldest")[0] == "Alpha notes"
    assert ids_for(shelf, sort="name") == [
        "Alpha notes", "Beta picture", "Delta archive", "Epsilon report", "Gamma script"]
    assert ids_for(shelf, sort="size")[0] == "Delta archive"
    assert len(ids_for(shelf, sort="nonsense")) == 5                   # falls back to newest


def test_most_downloaded_sort(shelf):
    gamma = next(f for f in shelf.get("/api/files").get_json() if f["title"] == "Gamma script")
    shelf.get(f"/files/{gamma['id']}")
    shelf.get(f"/files/{gamma['id']}")
    assert ids_for(shelf, sort="downloads")[0] == "Gamma script"


def test_ui_fragment_endpoint(shelf):
    data = shelf.get("/ui/files", query_string={"q": "beta"}).get_json()
    assert data["count"] == 1 and data["total"] == 5
    assert "Beta picture" in data["rows"]
    assert "Storage used" in data["strip"]
    none = shelf.get("/ui/files", query_string={"q": "zzz"}).get_json()
    assert "No files match" in none["rows"]


def test_page_renders_search_results_without_javascript(shelf):
    page = shelf.get("/", query_string={"q": "delta"}).data.decode()
    assert "Delta archive" in page and "Alpha notes" not in page
    assert "1 of 5 files" in page


# ---- duplicates, quota, editing ---------------------------------------------

def test_duplicate_upload_is_refused_by_checksum(client):
    first = api_upload(client, data=b"same bytes", name="a.txt")
    assert first.status_code == 201
    again = api_upload(client, data=b"same bytes", name="renamed.txt", title="Other")
    assert again.status_code == 409
    result = again.get_json()["results"][0]
    assert result["code"] == "duplicate"
    assert result["duplicate_of"] == first_file(client)["id"]
    assert len(client.get("/api/files").get_json()) == 1


def test_duplicate_through_the_form_shows_a_message(client):
    upload(client, data=b"same")
    upload(client, data=b"same", name="again.txt")
    assert b"already on the shelf" in client.get("/").data


def test_quota_is_enforced(make_app):
    module = make_app(QUOTA_MB="1")
    client = module.app.test_client()
    assert api_upload(client, data=os.urandom(600 * 1024), name="a.bin").status_code == 201
    full = api_upload(client, data=os.urandom(600 * 1024), name="b.bin")
    assert full.status_code == 507
    assert full.get_json()["results"][0]["code"] == "quota_exceeded"
    stats = client.get("/api/stats").get_json()
    assert stats["quota"]["limit"] == 1024 * 1024
    assert 50 < stats["quota"]["percent"] < 60


def test_multi_file_api_upload_with_a_mixed_result(client):
    api_upload(client, data=b"existing", name="x.txt")
    import io
    resp = client.post("/api/upload", content_type="multipart/form-data", data={
        "file": [(io.BytesIO(b"existing"), "dup.txt"), (io.BytesIO(b"fresh"), "new.txt")]})
    assert resp.status_code == 207
    assert [r["ok"] for r in resp.get_json()["results"]] == [False, True]


def test_edit_title_and_note(client):
    upload(client)
    record = first_file(client)
    resp = client.patch(f"/api/files/{record['id']}", json={"title": "  Renamed ", "note": "n2"})
    assert resp.status_code == 200
    assert resp.get_json()["title"] == "Renamed"
    assert first_file(client)["note"] == "n2"


def test_edit_validation(client):
    upload(client)
    fid = first_file(client)["id"]
    assert client.patch(f"/api/files/{fid}", json={"title": "  "}).status_code == 400
    assert client.patch(f"/api/files/{fid}", json={}).status_code == 400
    assert client.patch("/api/files/missing", json={"title": "x"}).status_code == 404


def test_api_delete(client):
    upload(client)
    fid = first_file(client)["id"]
    assert client.delete(f"/api/files/{fid}").get_json()["deleted"] == fid
    assert client.delete(f"/api/files/{fid}").status_code == 404


def test_delete_removes_the_stored_file(client, app_module):
    upload(client)
    record = first_file(client)
    path = app_module.storage._path(record["storage_key"])
    assert os.path.exists(path)
    client.delete(f"/api/files/{record['id']}")
    assert not os.path.exists(path)


# ---- share links ----------------------------------------------------------------

def test_share_link_lifecycle(client, app_module):
    upload(client, data=b"secret notes", title="Shared notes")
    fid = first_file(client)["id"]
    created = client.post(f"/api/files/{fid}/share", json={"hours": 2})
    assert created.status_code == 201
    body = created.get_json()
    assert body["shared"] is True and "/s/" in body["share_url"]
    assert "share_token" not in body
    token = body["share_url"].rsplit("/", 1)[1]

    page = client.get(f"/s/{token}")
    assert page.status_code == 200 and b"Shared notes" in page.data
    download = client.get(f"/s/{token}/download")
    assert download.data == b"secret notes"
    assert first_file(client)["downloads"] == 1
    assert client.get(f"/s/{token}/preview").mimetype == "text/plain"

    revoked = client.delete(f"/api/files/{fid}/share")
    assert revoked.get_json()["shared"] is False
    for path in (f"/s/{token}", f"/s/{token}/download", f"/s/{token}/preview"):
        assert client.get(path).status_code == 410


def test_share_link_expires(client, app_module):
    upload(client)
    fid = first_file(client)["id"]
    url = client.post(f"/api/files/{fid}/share", json={"hours": 1}).get_json()["share_url"]
    token = url.rsplit("/", 1)[1]
    assert client.get(f"/s/{token}").status_code == 200
    app_module.db.update_file(fid, share_expires_ts=time.time() - 5)
    assert client.get(f"/s/{token}").status_code == 410
    assert first_file(client)["shared"] is False


def test_share_hours_are_clamped_and_unknown_token_is_gone(client):
    upload(client)
    fid = first_file(client)["id"]
    body = client.post(f"/api/files/{fid}/share", json={"hours": 99999}).get_json()
    assert body["share_expires_ts"] - time.time() <= 720 * 3600 + 5
    assert client.post(f"/api/files/{fid}/share", json={"hours": "abc"}).status_code == 201
    assert client.get("/s/not-a-real-token").status_code == 410
    assert client.post("/api/files/missing/share").status_code == 404


def test_creating_a_new_link_replaces_the_old_one(client):
    upload(client)
    fid = first_file(client)["id"]
    old = client.post(f"/api/files/{fid}/share").get_json()["share_url"]
    new = client.post(f"/api/files/{fid}/share").get_json()["share_url"]
    assert old != new
    assert client.get("/s/" + old.rsplit("/", 1)[1]).status_code == 410
    assert client.get("/s/" + new.rsplit("/", 1)[1]).status_code == 200


# ---- previews --------------------------------------------------------------------

def test_text_preview_is_plain_text_and_sandboxed(client):
    upload(client, data=b"line one\nline two", name="readme.md")
    resp = client.get(f"/files/{first_file(client)['id']}/preview")
    assert resp.mimetype == "text/plain"
    assert resp.data == b"line one\nline two"
    assert "sandbox" in resp.headers["Content-Security-Policy"]
    assert resp.headers["Content-Disposition"].startswith("inline")


def test_uploaded_html_can_never_run_as_a_page(client):
    upload(client, data=b"<script>alert(1)</script>", name="evil.html")
    resp = client.get(f"/files/{first_file(client)['id']}/preview")
    assert resp.mimetype == "text/plain"
    assert resp.headers["X-Content-Type-Options"] == "nosniff"


def test_image_and_pdf_previews(client):
    upload(client, data=b"\x89PNG....", name="pic.png")
    upload(client, data=b"%PDF-1.4 hi", name="doc.pdf")
    by_name = {f["filename"]: f for f in client.get("/api/files").get_json()}
    assert client.get(f"/files/{by_name['pic.png']['id']}/preview").mimetype == "image/png"
    assert client.get(f"/files/{by_name['doc.pdf']['id']}/preview").mimetype == "application/pdf"
    assert by_name["pic.png"]["preview"] == "image" and by_name["doc.pdf"]["preview"] == "pdf"


def test_svg_and_archives_have_no_preview(client):
    upload(client, data=b"<svg onload=alert(1)/>", name="x.svg")
    upload(client, data=b"PK", name="x.zip")
    for f in client.get("/api/files").get_json():
        assert f["preview"] is None
        assert client.get(f"/files/{f['id']}/preview").status_code == 404


# ---- dashboard, activity, system ----------------------------------------------------

def test_stats(shelf):
    stats = shelf.get("/api/stats").get_json()
    assert stats["total_files"] == 5
    assert stats["total_bytes"] == 100 + 5004 + 500 + 20000 + 300
    assert len(stats["uploads_by_day"]) == 7
    assert sum(d["count"] for d in stats["uploads_by_day"]) == 5
    names = [c["category"] for c in stats["by_category"]]
    assert names[0] == "Archives" and set(names) == {"Archives", "Images", "Code", "Documents"}
    assert stats["quota"]["limit"] == 100 * 1024 * 1024


def test_activity_log_records_everything(client):
    upload(client, title="Tracked")
    fid = first_file(client)["id"]
    client.get(f"/files/{fid}")
    client.patch(f"/api/files/{fid}", json={"title": "Tracked 2"})
    client.post(f"/api/files/{fid}/share")
    client.delete(f"/api/files/{fid}/share")
    client.delete(f"/api/files/{fid}")
    actions = [a["action"] for a in client.get("/api/activity").get_json()]
    assert actions[::-1] == ["upload", "download", "edit", "share", "unshare", "delete"]
    only = client.get("/api/activity", query_string={"action": "download"}).get_json()
    assert len(only) == 1 and only[0]["platform"] == "Development laptop"
    assert len(client.get("/api/activity", query_string={"limit": 2}).get_json()) == 2


def test_activity_page_filters(client):
    upload(client, title="Tracked")
    client.get(f"/files/{first_file(client)['id']}")
    page = client.get("/activity", query_string={"action": "download"}).data.decode()
    table = page.split("<tbody>")[1].split("</tbody>")[0]
    assert "Downloaded" in table and "Uploaded" not in table
    assert b"No activity" in client.get("/activity", query_string={"action": "login"}).data


def test_pages_render(shelf):
    for path, needle in [("/overview", "Uploads, last 7 days"), ("/system", "Service check"),
                         ("/docs", "/api/upload"), ("/activity", "Activity")]:
        resp = shelf.get(path)
        assert resp.status_code == 200 and needle.encode() in resp.data, path


def test_system_page_shows_live_values(client):
    upload(client)
    page = client.get("/system").data.decode()
    for needle in ("Compute", "Storage", "Network", "Database", "Additional services",
                   "SQLite", "SHA-256", "Request metrics", "files"):
        assert needle in page


def test_request_metrics_are_recorded(client, app_module):
    client.get("/health")
    client.get("/health")
    row = next(r for r in app_module.METRICS.snapshot() if r["endpoint"] == "health")
    assert row["count"] == 2 and row["errors"] == 0


def test_selftest_passes_and_cleans_up(client, app_module):
    resp = client.post("/api/selftest")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["ok"] is True
    assert len(data["checks"]) == 8 and all(c["ok"] and c["ms"] >= 0 for c in data["checks"])
    assert client.get("/api/files").get_json() == []
    leftovers = [f for _, _, files in os.walk(app_module.storage.root) for f in files]
    assert leftovers == []


def test_selftest_reports_a_broken_storage_service(client, app_module, monkeypatch):
    monkeypatch.setattr(app_module.storage, "read", lambda key: b"corrupted")
    resp = client.post("/api/selftest")
    assert resp.status_code == 500
    data = resp.get_json()
    assert data["ok"] is False
    failed = [c for c in data["checks"] if not c["ok"]]
    assert [c["name"] for c in failed] == ["Storage: read back and compare"]
    assert client.get("/api/files").get_json() == []          # still cleaned up
