"""
CloudShelf - a tiny file-sharing web app used to demonstrate cloud services.

The SAME code runs on:
  * Google App Engine (PaaS)  -> files in Cloud Storage, metadata in Firestore
  * A virtual machine (IaaS)  -> AWS EC2 / Azure VM / Google Compute Engine,
                                 files on the VM disk (or S3), metadata in SQLite
  * Your laptop               -> local folder + SQLite

Which services are used is chosen with environment variables:
  STORAGE_BACKEND = local | gcs | s3
  DB_BACKEND      = sqlite | firestore
"""

import os
import time
import uuid
from datetime import datetime, timezone

from flask import (
    Flask,
    Response,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from werkzeug.utils import secure_filename

import cloud_info
from database import get_database
from storage import get_storage

MAX_UPLOAD_MB = 10

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024
app.secret_key = os.environ.get("SECRET_KEY", "dscc-cloudshelf-demo")

storage = get_storage()
db = get_database()
STARTED_AT = time.time()
REQUESTS_SERVED = 0


@app.before_request
def count_request():
    global REQUESTS_SERVED
    REQUESTS_SERVED += 1


def human_size(num_bytes):
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def uptime():
    seconds = int(time.time() - STARTED_AT)
    hours, rest = divmod(seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m {seconds}s"
    return f"{seconds}s"


app.jinja_env.filters["human_size"] = human_size


@app.route("/")
def index():
    info = cloud_info.detect()
    files = db.list_files()
    return render_template(
        "index.html",
        info=info,
        files=files,
        storage_label=storage.label,
        db_label=db.label,
        uptime=uptime(),
        requests_served=REQUESTS_SERVED,
        max_mb=MAX_UPLOAD_MB,
    )


@app.route("/upload", methods=["POST"])
def upload():
    uploaded = request.files.get("file")
    if not uploaded or uploaded.filename == "":
        flash("Choose a file first.", "error")
        return redirect(url_for("index"))

    filename = secure_filename(uploaded.filename) or "file"
    file_id = uuid.uuid4().hex[:12]
    storage_key = f"uploads/{file_id}-{filename}"
    content_type = uploaded.mimetype or "application/octet-stream"

    size = storage.save(storage_key, uploaded.stream, content_type)

    info = cloud_info.detect()
    record = {
        "id": file_id,
        "title": (request.form.get("title") or "").strip()[:120] or filename,
        "note": (request.form.get("note") or "").strip()[:500],
        "filename": filename,
        "content_type": content_type,
        "size": size,
        "storage_key": storage_key,
        "uploaded_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "uploaded_via": info["service"],
    }
    db.add_file(record)
    flash(f"Uploaded “{record['title']}” to {storage.short_label}.", "ok")
    return redirect(url_for("index"))


@app.route("/files/<file_id>")
def download(file_id):
    record = db.get_file(file_id)
    if not record:
        abort(404)
    data = storage.read(record["storage_key"])
    return Response(
        data,
        mimetype=record["content_type"],
        headers={"Content-Disposition": f'attachment; filename="{record["filename"]}"'},
    )


@app.route("/files/<file_id>/delete", methods=["POST"])
def delete(file_id):
    record = db.get_file(file_id)
    if record:
        storage.delete(record["storage_key"])
        db.delete_file(file_id)
        flash(f"Deleted “{record['title']}”.", "ok")
    return redirect(url_for("index"))


# ---- REST API (handy to show with curl during the demo) -------------------

@app.route("/api/files")
def api_files():
    return jsonify(db.list_files())


@app.route("/api/info")
def api_info():
    info = cloud_info.detect()
    return jsonify({
        **info,
        "storage": storage.label,
        "database": db.label,
        "uptime": uptime(),
        "requests_served": REQUESTS_SERVED,
    })


@app.route("/health")
def health():
    """Used by load balancers / uptime checks."""
    return "ok", 200


@app.errorhandler(413)
def too_large(_err):
    flash(f"File is too large. The limit is {MAX_UPLOAD_MB} MB.", "error")
    return redirect(url_for("index"))


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    app.run(host="0.0.0.0", port=port, debug=os.environ.get("FLASK_DEBUG") == "1")
