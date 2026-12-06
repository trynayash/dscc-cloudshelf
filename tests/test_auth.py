import re

import pytest

from helpers import api_upload, upload

PASSWORD = "correct horse"


@pytest.fixture()
def secured(make_app):
    module = make_app(APP_PASSWORD=PASSWORD, SECRET_KEY="test-key")
    return module.app.test_client()


def csrf_from(client):
    page = client.get("/").data.decode()
    return re.search(r'name="csrf-token" content="([0-9a-f]+)"', page).group(1)


def log_in(client, password=PASSWORD, next_url=None):
    url = "/login" + (f"?next={next_url}" if next_url else "")
    return client.post(url, data={"password": password})


def test_open_mode_has_no_login(client):
    assert client.get("/login").status_code == 302
    assert client.get("/").status_code == 200


def test_pages_redirect_to_login(secured):
    resp = secured.get("/overview")
    assert resp.status_code == 302 and "/login?next=/overview" in resp.headers["Location"]


def test_api_returns_401_json(secured):
    resp = secured.get("/api/files")
    assert resp.status_code == 401 and resp.get_json()["error"] == "unauthorized"


def test_health_and_static_stay_public(secured):
    assert secured.get("/health").status_code == 200
    assert secured.get("/static/style.css").status_code == 200


def test_wrong_password_is_rejected(secured):
    resp = log_in(secured, "nope")
    assert resp.status_code == 401 and b"not correct" in resp.data
    assert secured.get("/api/files").status_code == 401


def test_login_logout_flow(secured):
    assert log_in(secured).status_code == 302
    assert secured.get("/").status_code == 200
    token = csrf_from(secured)
    assert secured.post("/logout", data={"csrf_token": token}).status_code == 302
    assert secured.get("/api/files").status_code == 401


def test_login_redirects_to_next_but_never_off_site(secured):
    assert log_in(secured, next_url="/system").headers["Location"].endswith("/system")
    secured.post("/logout", data={"csrf_token": csrf_from(secured)})
    assert log_in(secured, next_url="//evil.example").headers["Location"].endswith("/")


def test_csrf_is_enforced_for_logged_in_sessions(secured):
    log_in(secured)
    assert upload(secured).status_code == 403
    token = csrf_from(secured)
    assert upload(secured, headers={"X-CSRF-Token": token}).status_code == 302
    assert api_upload(secured, data=b"two", headers={"X-CSRF-Token": "wrong"}).status_code == 403
    assert api_upload(secured, data=b"two", headers={"X-CSRF-Token": token}).status_code == 201


def test_bearer_token_works_for_scripts(secured):
    headers = {"Authorization": f"Bearer {PASSWORD}"}
    assert api_upload(secured, headers=headers).status_code == 201
    assert secured.get("/api/files", headers=headers).status_code == 200
    assert secured.get("/api/files", headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_share_links_work_without_logging_in(secured):
    headers = {"Authorization": f"Bearer {PASSWORD}"}
    upload(secured, headers=headers)
    fid = secured.get("/api/files", headers=headers).get_json()[0]["id"]
    url = secured.post(f"/api/files/{fid}/share", headers=headers).get_json()["share_url"]
    public = secured.application.test_client()          # a visitor with no cookie
    assert public.get("/s/" + url.rsplit("/", 1)[1]).status_code == 200
    assert public.get(f"/files/{fid}").status_code == 302      # the file itself stays private


def test_login_is_throttled_after_repeated_failures(secured):
    for _ in range(5):
        assert log_in(secured, "bad").status_code == 401
    blocked = log_in(secured, PASSWORD)
    assert blocked.status_code == 401 and b"Too many attempts" in blocked.data


def test_logins_appear_in_the_audit_log(secured):
    log_in(secured)
    actions = [a["action"] for a in secured.get("/api/activity").get_json()]
    assert "login" in actions
