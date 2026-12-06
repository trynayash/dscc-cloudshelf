"""
CloudShelf - a file-sharing web app that demonstrates cloud services.

The SAME code runs on:
  * Your laptop               -> local folder + SQLite            (everything works offline)
  * A virtual machine (IaaS)  -> AWS EC2 / Azure VM / Compute Engine,
                                 files on the VM disk (or S3), records in SQLite
  * Google App Engine (PaaS)  -> files in Cloud Storage, records in Firestore

Which services are used is chosen with environment variables:
  STORAGE_BACKEND = local | gcs | s3          DB_BACKEND = sqlite | firestore

Optional settings:
  APP_PASSWORD   turn on login (share links stay public until they expire)
  QUOTA_MB       total storage allowed (default 100)    MAX_UPLOAD_MB  per file (default 10)
  SECRET_KEY     signs the login cookie (set it when APP_PASSWORD is used)
  TRUST_PROXY=1  read the real client address when running behind Nginx
"""

import hashlib
import io
import os
import secrets
import threading
import time
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from urllib.parse import quote

from flask import (
    Flask,
    Response,
    abort,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.exceptions import HTTPException
from werkzeug.utils import secure_filename

import cloud_info
from database import get_database
from storage import get_storage
from util import (
    CATEGORIES,
    IMAGE_TYPES,
    TEXT_PREVIEW_BYTES,
    ago,
    categorize,
    extension,
    guess_content_type,
    human_size,
    preview_kind,
    until,
    utc_text,
)

MB = 1024 * 1024
MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "10"))
QUOTA_MB = int(os.environ.get("QUOTA_MB", "100"))
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * MB
QUOTA_BYTES = QUOTA_MB * MB
APP_PASSWORD = os.environ.get("APP_PASSWORD", "")
AUTH_ENABLED = bool(APP_PASSWORD)
SORTS = {"newest": "Newest first", "oldest": "Oldest first", "name": "Name (A to Z)",
         "size": "Largest first", "downloads": "Most downloaded"}
ACTION_LABELS = {"upload": "Uploaded", "download": "Downloaded",
                 "shared_download": "Downloaded via share link", "edit": "Edited",
                 "share": "Created share link", "unshare": "Revoked share link",
                 "delete": "Deleted", "selftest": "Ran service check", "login": "Signed in"}
PUBLIC_ENDPOINTS = {"health", "login", "shared", "shared_download", "shared_preview", "static"}

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 32 * MB          # whole request; each file is capped below
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["PERMANENT_SESSION_LIFETIME"] = 8 * 3600
app.secret_key = os.environ.get("SECRET_KEY", "dscc-cloudshelf-demo")
app.json.sort_keys = False

if os.environ.get("TRUST_PROXY") == "1":
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

storage = get_storage()
db = get_database()
STARTED_AT = time.time()
REQUESTS_SERVED = 0


# ---- request metrics (a tiny Cloud Monitoring) -----------------------------

class Metrics:
    """Per-process request counters. Gunicorn runs several workers, each with its own."""

    def __init__(self):
        self.lock = threading.Lock()
        self.routes = defaultdict(lambda: {"count": 0, "errors": 0, "total_ms": 0.0, "max_ms": 0.0})

    def record(self, endpoint, status, ms):
        with self.lock:
            entry = self.routes[endpoint]
            entry["count"] += 1
            entry["errors"] += status >= 500
            entry["total_ms"] += ms
            entry["max_ms"] = max(entry["max_ms"], ms)

    def snapshot(self):
        with self.lock:
            rows = [{"endpoint": name, "count": e["count"], "errors": e["errors"],
                     "avg_ms": round(e["total_ms"] / e["count"], 1),
                     "max_ms": round(e["max_ms"], 1)}
                    for name, e in self.routes.items()]
        return sorted(rows, key=lambda r: -r["count"])


METRICS = Metrics()


# ---- helpers ----------------------------------------------------------------

def platform_name():
    return cloud_info.detect()["service"]


def uptime():
    seconds = int(time.time() - STARTED_AT)
    hours, rest = divmod(seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m {seconds}s"
    return f"{seconds}s"


def wants_json():
    return request.path.startswith("/api/") or request.accept_mimetypes.best == "application/json"


def client_ip():
    forwarded = request.headers.get("X-Forwarded-For", "")
    return forwarded.split(",")[0].strip() if forwarded else request.remote_addr


def present(record, now=None):
    """A file record plus the fields the UI and API need."""
    now = now or time.time()
    out = dict(record)
    expires = out.get("share_expires_ts") or 0
    active = bool(out.get("share_token")) and expires > now
    out["ext"] = (extension(out["filename"]) or "file")[:5].upper()
    out["preview"] = preview_kind(out["filename"])
    out["shared"] = active
    out["share_url"] = (url_for("shared", token=out["share_token"], _external=True)
                        if active else None)
    out["share_expires_ts"] = expires if active else None
    out.pop("share_token", None)
    return out


def quota_view(stats):
    used = stats["total_bytes"]
    return {"used": used, "limit": QUOTA_BYTES, "free": max(0, QUOTA_BYTES - used),
            "percent": min(100.0, round(used * 100 / QUOTA_BYTES, 1)) if QUOTA_BYTES else 0.0}


def read_filters():
    q = (request.args.get("q") or "").strip()[:100]
    category = request.args.get("type")
    sort = request.args.get("sort")
    return (q, category if category in CATEGORIES else None,
            sort if sort in SORTS else "newest")


def log(action, record=None, detail="", ts=None):
    db.log_activity(action, record["id"] if record else None,
                    detail or (record["title"] if record else ""), platform_name(), ts=ts)


def safe_next(target):
    if target and target.startswith("/") and not target.startswith("//") and "\\" not in target:
        return target
    return url_for("index")


def get_or_404(file_id):
    record = db.get_file(file_id)
    if not record:
        abort(404, "That file does not exist (it may have been deleted).")
    return record


def read_blob(record):
    try:
        return storage.read(record["storage_key"])
    except FileNotFoundError:
        abort(404, "The file's contents are missing from storage.")


def attachment(record, data):
    name = record["filename"]
    return Response(data, mimetype=record["content_type"] or "application/octet-stream", headers={
        "Content-Disposition": f"attachment; filename=\"{name}\"; filename*=UTF-8''{quote(name)}",
        "Content-Length": str(len(data)),
    })


def inline(record):
    """Show a file in the browser, but only as a type we choose, never the uploader's."""
    kind = preview_kind(record["filename"])
    if not kind:
        abort(404, "This file type cannot be previewed.")
    data = read_blob(record)
    if kind == "text":
        text = data[:TEXT_PREVIEW_BYTES].decode("utf-8", "replace")
        resp = Response(text, mimetype="text/plain")
        resp.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    elif kind == "image":
        resp = Response(data, mimetype=IMAGE_TYPES[extension(record["filename"])])
        resp.headers["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; sandbox"
    else:
        resp = Response(data, mimetype="application/pdf")
        resp.headers["Content-Security-Policy"] = "frame-ancestors 'self'"
    resp.headers["Content-Disposition"] = f"inline; filename=\"{record['filename']}\""
    resp.headers["Cache-Control"] = "private, max-age=300"
    return resp


class UploadError(Exception):
    def __init__(self, status, code, message, **extra):
        super().__init__(message)
        self.status, self.code, self.message, self.extra = status, code, message, extra


def ingest(filename, data, content_type=None, title="", note="", uploaded_ts=None):
    """Validate one file, write it to storage and record it in the database."""
    filename = secure_filename(filename or "") or "file"
    if not data:
        raise UploadError(400, "empty_file", f"“{filename}” is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise UploadError(413, "too_large", f"“{filename}” is {human_size(len(data))}. "
                          f"The limit is {MAX_UPLOAD_MB} MB per file.")
    digest = hashlib.sha256(data).hexdigest()
    twin = db.find_by_checksum(digest)
    if twin:
        raise UploadError(409, "duplicate", f"“{filename}” is already on the shelf as "
                          f"“{twin['title']}”.", duplicate_of=twin["id"])
    used = db.stats()["total_bytes"]
    if used + len(data) > QUOTA_BYTES:
        left = human_size(QUOTA_BYTES - used)
        raise UploadError(507, "quota_exceeded",
                          f"Not enough space: {left} left of {QUOTA_MB} MB.")

    content_type = guess_content_type(filename, content_type)
    file_id = uuid.uuid4().hex[:12]
    stamp = uploaded_ts or time.time()
    record = {
        "id": file_id,
        "title": (title or "").strip()[:120] or filename,
        "note": (note or "").strip()[:500],
        "filename": filename,
        "content_type": content_type,
        "size": len(data),
        "storage_key": f"uploads/{file_id}-{filename}",
        "uploaded_at": datetime.fromtimestamp(stamp, timezone.utc).strftime(
            "%Y-%m-%d %H:%M:%S UTC"),
        "uploaded_ts": stamp,
        "uploaded_via": platform_name(),
        "category": categorize(filename, content_type),
        "sha256": digest,
        "downloads": 0,
    }
    storage.save(record["storage_key"], io.BytesIO(data), content_type)
    db.add_file(record)
    log("upload", record, f"{filename} · {human_size(len(data))}", ts=uploaded_ts)
    return record


def remove_file(file_id):
    record = db.get_file(file_id)
    if record:
        storage.delete(record["storage_key"])
        db.delete_file(file_id)
        log("delete", record, record["title"])
    return record


def uploaded_files():
    return [f for f in request.files.getlist("file") if f and f.filename]


# ---- request lifecycle: metrics, login, security headers -------------------

@app.before_request
def before():
    global REQUESTS_SERVED
    REQUESTS_SERVED += 1
    g.t0 = time.perf_counter()

    if not AUTH_ENABLED or request.endpoint in PUBLIC_ENDPOINTS or request.endpoint is None:
        return None
    header = request.headers.get("Authorization", "")
    if header.startswith("Bearer ") and secrets.compare_digest(
            header[7:].encode(), APP_PASSWORD.encode()):
        return None                                   # scripts and curl: no cookie, no CSRF
    if not session.get("auth"):
        if wants_json():
            return jsonify(error="unauthorized", message="Log in, or send "
                           "'Authorization: Bearer <password>'."), 401
        return redirect(url_for("login", next=request.full_path.rstrip("?")))
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        sent = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token") or ""
        if not secrets.compare_digest(sent.encode(), session.get("csrf", "").encode()):
            abort(403, "Your session expired. Reload the page and try again.")
    return None


@app.after_request
def after(resp):
    if request.endpoint not in (None, "static") and "t0" in g:
        METRICS.record(request.endpoint, resp.status_code, (time.perf_counter() - g.t0) * 1000)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    if request.endpoint != "static":
        resp.headers.setdefault("Cache-Control", "no-store")
    if resp.mimetype == "text/html":
        resp.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            "frame-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'")
    return resp


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return session["csrf"]


@app.context_processor
def inject():
    return {"info": cloud_info.detect(), "auth_enabled": AUTH_ENABLED, "csrf_token": csrf_token,
            "max_mb": MAX_UPLOAD_MB, "max_bytes": MAX_UPLOAD_BYTES, "quota_mb": QUOTA_MB,
            "nav_endpoint": request.endpoint, "storage_kind": storage.kind,
            "storage_label": storage.label, "db_label": db.label, "action_labels": ACTION_LABELS}


app.jinja_env.filters.update(human_size=human_size, ago=ago, until=until, utc=utc_text)


# ---- pages ------------------------------------------------------------------

@app.get("/")
def index():
    q, category, sort = read_filters()
    files = [present(r) for r in db.list_files(q, category, sort)]
    stats = db.stats()
    return render_template("files.html", files=files, stats=stats, quota=quota_view(stats),
                           q=q, category=category, sort=sort, categories=CATEGORIES, sorts=SORTS)


@app.get("/ui/files")
def ui_files():
    """HTML fragments the page swaps in while you type, filter or upload."""
    q, category, sort = read_filters()
    files = [present(r) for r in db.list_files(q, category, sort)]
    stats = db.stats()
    return jsonify(rows=render_template("_rows.html", files=files, q=q, category=category),
                   strip=render_template("_strip.html", stats=stats, quota=quota_view(stats)),
                   count=len(files), total=stats["total_files"])


@app.get("/overview")
def overview():
    stats = db.stats()
    return render_template("overview.html", stats=stats, quota=quota_view(stats),
                           recent=db.list_activity(limit=6),
                           busiest=max((d["count"] for d in stats["uploads_by_day"]), default=0))


@app.get("/activity")
def activity():
    action = request.args.get("action")
    if action not in ACTION_LABELS:
        action = None
    rows = db.list_activity(limit=200, action=action)
    exists = {}
    for r in rows:
        if r.get("file_id") and r["file_id"] not in exists:
            exists[r["file_id"]] = bool(db.get_file(r["file_id"]))
    return render_template("activity.html", rows=rows, action=action, exists=exists)


@app.get("/system")
def system():
    stats = db.stats()
    storage_info = storage.describe()
    return render_template(
        "system.html", stats=stats, quota=quota_view(stats), storage_info=storage_info,
        db_info=db.describe(), metrics=METRICS.snapshot(), uptime=uptime(),
        requests_served=REQUESTS_SERVED, cpu_count=os.cpu_count(), pid=os.getpid(),
        threads=threading.active_count(), client_ip=client_ip(),
        server=request.environ.get("SERVER_SOFTWARE", "built-in server"),
        proxied=bool(request.headers.get("X-Forwarded-For")))


@app.get("/docs")
def docs():
    return render_template("docs.html", base=request.host_url.rstrip("/"),
                           auth=AUTH_ENABLED)


# ---- upload, download, preview ----------------------------------------------

@app.post("/upload")
def upload():
    files = uploaded_files()
    if not files:
        flash("Choose a file first.", "error")
        return redirect(url_for("index"))
    stored = []
    for f in files:
        try:
            stored.append(ingest(f.filename, f.read(), f.mimetype,
                                 request.form.get("title") if len(files) == 1 else "",
                                 request.form.get("note") if len(files) == 1 else ""))
        except UploadError as err:
            flash(err.message, "error")
    if len(stored) == 1:
        flash(f"Uploaded “{stored[0]['title']}” to {storage.short_label}.", "ok")
    elif stored:
        flash(f"Uploaded {len(stored)} files to {storage.short_label}.", "ok")
    return redirect(url_for("index"))


@app.post("/api/upload")
def api_upload():
    files = uploaded_files()
    if not files:
        return jsonify(error="no_file", message="Send a multipart form field named 'file'."), 400
    results = []
    for f in files:
        try:
            record = ingest(f.filename, f.read(), f.mimetype, request.form.get("title"),
                            request.form.get("note"))
            results.append({"filename": f.filename, "ok": True, "file": present(record)})
        except UploadError as err:
            results.append({"filename": f.filename, "ok": False, "status": err.status,
                            "code": err.code, "message": err.message, **err.extra})
    good = sum(r["ok"] for r in results)
    status = 201 if good == len(results) else 207 if good else results[0]["status"]
    return jsonify(results=results), status


@app.get("/files/<file_id>")
def download(file_id):
    record = get_or_404(file_id)
    data = read_blob(record)
    db.increment_downloads(file_id, time.time())
    log("download", record, record["title"])
    return attachment(record, data)


@app.get("/files/<file_id>/preview")
def preview(file_id):
    return inline(get_or_404(file_id))


@app.post("/files/<file_id>/delete")
def delete(file_id):
    record = remove_file(file_id)
    if record:
        flash(f"Deleted “{record['title']}”.", "ok")
    return redirect(url_for("index"))


# ---- share links --------------------------------------------------------------

def active_share(token):
    record = db.get_by_share_token(token)
    if record and (record.get("share_expires_ts") or 0) > time.time():
        return record
    return None


@app.get("/s/<token>")
def shared(token):
    record = active_share(token)
    if not record:
        return render_template("share_gone.html"), 410
    return render_template("share.html", f=present(record), token=token,
                           expires=record["share_expires_ts"])


@app.get("/s/<token>/download")
def shared_download(token):
    record = active_share(token)
    if not record:
        return render_template("share_gone.html"), 410
    data = read_blob(record)
    db.increment_downloads(record["id"], time.time())
    log("shared_download", record, record["title"])
    return attachment(record, data)


@app.get("/s/<token>/preview")
def shared_preview(token):
    record = active_share(token)
    if not record:
        return render_template("share_gone.html"), 410
    return inline(record)


# ---- REST API -----------------------------------------------------------------

@app.get("/api/files")
def api_files():
    q, category, sort = read_filters()
    return jsonify([present(r) for r in db.list_files(q, category, sort)])


@app.get("/api/files/<file_id>")
def api_file(file_id):
    return jsonify(present(get_or_404(file_id)))


@app.patch("/api/files/<file_id>")
def api_edit(file_id):
    record = get_or_404(file_id)
    body = request.get_json(silent=True) or {}
    changes = {}
    if "title" in body:
        title = str(body["title"]).strip()[:120]
        if not title:
            return jsonify(error="invalid", message="The title cannot be empty."), 400
        changes["title"] = title
    if "note" in body:
        changes["note"] = str(body["note"]).strip()[:500]
    if not changes:
        return jsonify(error="invalid", message="Send a JSON body with 'title' and/or 'note'."), 400
    updated = db.update_file(file_id, **changes)
    log("edit", updated, f"was “{record['title']}”")
    return jsonify(present(updated))


@app.delete("/api/files/<file_id>")
def api_delete(file_id):
    record = remove_file(file_id)
    if not record:
        return jsonify(error="not_found", message="That file does not exist."), 404
    return jsonify(deleted=record["id"], title=record["title"])


@app.post("/api/files/<file_id>/share")
def api_share(file_id):
    get_or_404(file_id)
    body = request.get_json(silent=True) or {}
    try:
        hours = int(body.get("hours", 24))
    except (TypeError, ValueError):
        hours = 24
    hours = max(1, min(hours, 720))
    token = secrets.token_urlsafe(16)
    expires = time.time() + hours * 3600
    updated = db.update_file(file_id, share_token=token, share_expires_ts=expires)
    log("share", updated, f"link for {hours} h")
    return jsonify(present(updated)), 201


@app.delete("/api/files/<file_id>/share")
def api_unshare(file_id):
    record = get_or_404(file_id)
    updated = db.update_file(file_id, share_token=None, share_expires_ts=None)
    log("unshare", record, "link revoked")
    return jsonify(present(updated))


@app.get("/api/stats")
def api_stats():
    stats = db.stats()
    return jsonify({**stats, "quota": quota_view(stats)})


@app.get("/api/activity")
def api_activity():
    try:
        limit = max(1, min(int(request.args.get("limit", 50)), 200))
    except ValueError:
        limit = 50
    return jsonify(db.list_activity(limit=limit, action=request.args.get("action")))


@app.get("/api/info")
def api_info():
    return jsonify({
        **cloud_info.detect(),
        "storage": storage.label,
        "database": db.label,
        "uptime": uptime(),
        "requests_served": REQUESTS_SERVED,
    })


@app.post("/api/selftest")
def api_selftest():
    """Round-trip a file through storage and a record through the database, with timings."""
    checks = []

    def step(name, fn):
        started = time.perf_counter()
        try:
            detail, ok = fn() or "", True
        except Exception as err:  # report any failure instead of crashing
            detail, ok = f"{type(err).__name__}: {err}", False
        checks.append({"name": name, "ok": ok, "detail": detail,
                       "ms": round((time.perf_counter() - started) * 1000, 2)})
        return ok

    marker = uuid.uuid4().hex[:10]
    blob = os.urandom(256 * 1024)
    key = f"selftest/{marker}.bin"
    record = {"id": f"selftest-{marker}", "title": f"selftest {marker}", "note": "", "filename":
              f"{marker}.bin", "content_type": "application/octet-stream", "size": len(blob),
              "storage_key": key, "uploaded_at": "", "uploaded_ts": time.time(),
              "uploaded_via": platform_name(), "category": "Other", "sha256": marker}

    def check_read():
        if storage.read(key) != blob:
            raise ValueError("data read back does not match what was written")
        return f"{human_size(len(blob))} identical"

    def check_search():
        if not any(r["id"] == record["id"] for r in db.list_files(q=marker)):
            raise ValueError("record not found by search")

    def check_update():
        if db.update_file(record["id"], note="updated")["note"] != "updated":
            raise ValueError("update did not stick")

    try:
        step("Storage: write 256 KB", lambda: storage.save(key, io.BytesIO(blob), "x") and "")
        step("Storage: read back and compare", check_read)
        step("Database: insert record", lambda: db.add_file(record))
        step("Database: read by id", lambda: db.get_file(record["id"])["title"])
        step("Database: update record", check_update)
        step("Database: search by text", check_search)
    finally:
        step("Storage: delete", lambda: storage.delete(key))
        step("Database: delete record", lambda: db.delete_file(record["id"]))
    ok = all(c["ok"] for c in checks)
    log("selftest", None, "all checks passed" if ok else "a check failed")
    return jsonify(ok=ok, total_ms=round(sum(c["ms"] for c in checks), 2), checks=checks,
                   storage=storage.label, database=db.label), 200 if ok else 500


@app.get("/health")
def health():
    """Used by load balancers / uptime checks."""
    return "ok", 200


# ---- login --------------------------------------------------------------------

_LOGIN_FAILS = {}  # ip -> [failures, window start]


@app.route("/login", methods=["GET", "POST"])
def login():
    if not AUTH_ENABLED:
        return redirect(url_for("index"))
    error = None
    if request.method == "POST":
        ip = client_ip()
        fails = _LOGIN_FAILS.get(ip)
        if fails and time.time() - fails[1] > 300:
            _LOGIN_FAILS.pop(ip, None)
            fails = None
        if fails and fails[0] >= 5:
            error = "Too many attempts. Wait five minutes and try again."
        elif secrets.compare_digest((request.form.get("password") or "").encode(),
                                    APP_PASSWORD.encode()):
            _LOGIN_FAILS.pop(ip, None)
            session.clear()
            session.permanent = True
            session["auth"] = True
            csrf_token()
            log("login", None, f"signed in from {ip}")
            return redirect(safe_next(request.args.get("next")))
        else:
            _LOGIN_FAILS[ip] = [(fails[0] if fails else 0) + 1, fails[1] if fails else time.time()]
            error = "That password is not correct."
    return render_template("login.html", error=error), 401 if error else 200


@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ---- errors -------------------------------------------------------------------

@app.errorhandler(HTTPException)
def http_error(err):
    code = err.code or 500
    if wants_json():
        return jsonify(error=(err.name or "error").lower().replace(" ", "_"),
                       message=err.description), code
    if code == 413:
        flash("That upload is too large. Each file can be up to "
              f"{MAX_UPLOAD_MB} MB.", "error")
        return redirect(url_for("index"))
    return render_template("error.html", code=code, name=err.name,
                           message=err.description), code


@app.errorhandler(Exception)
def server_error(err):
    app.logger.exception("Unhandled error: %s", err)
    if wants_json():
        return jsonify(error="server_error", message="Something went wrong on the server."), 500
    return render_template("error.html", code=500, name="Server error",
                           message="Something went wrong on the server. Try again."), 500


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    app.run(host="0.0.0.0", port=port, debug=os.environ.get("FLASK_DEBUG") == "1")
