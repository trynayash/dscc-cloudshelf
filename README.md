# CloudShelf

A file shelf built around the five cloud service categories: compute, storage, network, database and additional services. It is a Flask web app that runs on a laptop with nothing to install except Python, and the same code can run on AWS, Azure, Google Cloud or App Engine by changing environment variables.

MCA Sem 3 · DSCC Lab · Div A · 2026–27

[![CI](https://github.com/trynayash/dscc-cloudshelf/actions/workflows/ci.yml/badge.svg)](https://github.com/trynayash/dscc-cloudshelf/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

![The Files page: usage figures, a drop zone, search and filters, and the file list](docs/screenshots/files.png)

## What it does

- **Store files.** Drag and drop several at once, with live progress. Files are checked against a SHA-256 checksum, so the same file is never stored twice. There is a per-file limit (10 MB) and a storage quota (100 MB).
- **Find them again.** Search by title, file name or note as you type, filter by type (Documents, Images, Code, Archives, Media, Other) and sort by date, name, size or downloads.
- **Look inside.** Preview images, PDFs and text files without downloading them.
- **Share them.** Create a link that works without logging in and expires after a time you choose (1 hour to 30 days). Revoke it at any time.
- **See what is happening.** The Overview page shows uploads per day, storage by type and the most downloaded files. The Activity page is an audit log of every upload, download, share and delete.
- **See the cloud services.** The System page shows the compute, storage, network, database and extra services behind the page, and a button runs a live check of the storage and database layers.
- **Use it from scripts.** Everything the web page does is also a JSON API, documented on the API page.
- **Lock it.** Set `APP_PASSWORD` and the app asks for a password. Share links, `/health` and static files stay public.

<table>
<tr>
<td width="50%"><img src="docs/screenshots/overview.png" alt="Overview page with a bar chart of uploads per day"></td>
<td width="50%"><img src="docs/screenshots/system.png" alt="System page with compute, storage, network, database and service check panels"></td>
</tr>
</table>

## How it maps to the syllabus

| Topic | In this project | Where to look |
|---|---|---|
| Compute | The Flask process (Gunicorn behind Nginx on a VM, or App Engine) and the page that reports the machine serving it | [`app/cloud_info.py`](app/cloud_info.py), System page |
| Storage | Local disk, Google Cloud Storage or Amazon S3, behind one interface | [`app/storage.py`](app/storage.py) |
| Network | HTTP routes, a REST API, public share URLs, security headers, firewall rules and Nginx in the deploy scripts | [`app/main.py`](app/main.py), [`deploy/`](deploy) |
| Database | SQLite (WAL mode, indexes, migrations) or Cloud Firestore, behind one interface | [`app/database.py`](app/database.py) |
| Additional services | Audit log, usage dashboard, authentication, request metrics, live service check | Activity, Overview and System pages |
| Google App Engine | `app.yaml` and a deploy script | [`app/app.yaml`](app/app.yaml), [`deploy/gcp/deploy_app_engine.sh`](deploy/gcp/deploy_app_engine.sh) |
| Virtual machines | Setup script for Ubuntu: Nginx, Gunicorn and systemd | [`deploy/vm/setup_vm.sh`](deploy/vm/setup_vm.sh) |

Nothing here needs a cloud account to demonstrate. The cloud deployments are optional extras, described in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Run it

You need Python 3.12 or newer (tested on 3.12, 3.13 and 3.14). In PowerShell:

```powershell
git clone https://github.com/trynayash/dscc-cloudshelf.git
cd dscc-cloudshelf
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install flask
python tools/seed_demo.py     # optional: ten sample files and some history
python app/main.py
```

On macOS or Linux, activate with `source .venv/bin/activate` instead. Flask is the only package the laptop version needs. The Google, AWS and Gunicorn packages in `app/requirements.txt` are only used when you switch on a cloud backend or deploy to a VM. Then open **http://localhost:8080**. If Windows reports that port 8080 is blocked, run `$env:PORT = "5055"` first and open that port.

Data is kept in a `data/` folder next to where you start the app (an SQLite file and an `uploads/` folder). Delete the folder to start again.

### Settings

Everything is an environment variable. All have defaults, so none is required.

| Variable | Default | Meaning |
|---|---|---|
| `PORT` | `8080` | Port to listen on |
| `STORAGE_BACKEND` | `local` | `local`, `gcs` or `s3` |
| `DB_BACKEND` | `sqlite` | `sqlite` or `firestore` |
| `UPLOAD_DIR` | `data/uploads` | Folder for the `local` backend |
| `SQLITE_PATH` | `data/cloudshelf.db` | Database file for the `sqlite` backend |
| `GCS_BUCKET`, `S3_BUCKET` | none | Bucket name for `gcs` or `s3` |
| `MAX_UPLOAD_MB` | `10` | Largest single file |
| `QUOTA_MB` | `100` | Total storage allowed |
| `APP_PASSWORD` | empty | Turns on the login page when set |
| `SECRET_KEY` | demo value | Signs session cookies. Set your own when `APP_PASSWORD` is on |
| `TRUST_PROXY` | off | Set to `1` behind Nginx or a load balancer so addresses and `https` are read from its headers |
| `CLOUDSHELF_FORCE_LOCAL` | off | Set to `1` to skip the cloud metadata lookups (faster start on a laptop) |

## Architecture

```mermaid
flowchart LR
    B([Browser or curl]) -- HTTP --> F[Flask app]
    F --> S{{Storage interface}}
    F --> D{{Database interface}}
    S --> L[(Local disk)]
    S -.-> G[(Cloud Storage)]
    S -.-> A[(Amazon S3)]
    D --> Q[(SQLite)]
    D -.-> R[(Firestore)]
```

Solid lines are the defaults. Dotted lines are chosen with `STORAGE_BACKEND` and `DB_BACKEND`. The two interfaces have the same methods in every implementation, so the routes never know which one is behind them. `tests/test_database.py` runs every database test against both SQLite and a fake Firestore, to prove they behave the same.

Behind the System page, `cloud_info.detect()` asks the platform where it is running:

| Platform | How it is detected |
|---|---|
| Google App Engine | Environment variables `GAE_APPLICATION`, `GAE_SERVICE`, `GAE_VERSION` |
| Cloud Run | `K_SERVICE`, `K_REVISION` |
| Google Compute Engine | `metadata.google.internal` with header `Metadata-Flavor: Google` |
| AWS EC2 | IMDSv2: `PUT 169.254.169.254/latest/api/token`, then `GET` with the token |
| Azure VM | `169.254.169.254/metadata/instance` with header `Metadata: true` |
| Anything else | Shown as "Development laptop" |

## API

All paths return JSON unless noted. When `APP_PASSWORD` is set, send `Authorization: Bearer <password>` from scripts.

| Method | Path | What it does |
|---|---|---|
| `GET` | `/api/files` | List files. Query: `q`, `type`, `sort` |
| `POST` | `/api/upload` | Upload one or more files (multipart: `file`, optional `title`, `note`). The reply has one result per file, with status `409` for a duplicate, `413` if too large, `507` if the quota is full |
| `GET` | `/api/files/<id>` | One file's record |
| `PATCH` | `/api/files/<id>` | Change `title` or `note` |
| `DELETE` | `/api/files/<id>` | Delete the file and its record |
| `POST` | `/api/files/<id>/share` | Create a share link (`hours`, 1 to 720) |
| `DELETE` | `/api/files/<id>/share` | Revoke the link |
| `GET` | `/api/stats` | Totals, uploads per day, storage by type, top downloads |
| `GET` | `/api/activity` | The audit log. Query: `action`, `limit` |
| `GET` | `/api/info` | Platform, services and uptime |
| `POST` | `/api/selftest` | Run the live storage and database check |
| `GET` | `/health` | Plain `ok`, for load balancers |

```powershell
curl.exe -s -F "file=@notes.txt" -F "title=Lab notes" http://localhost:8080/api/upload
curl.exe -s "http://localhost:8080/api/files?q=lab&sort=size"
```

## Security

- Passwords are compared in constant time, with a throttle of five failed logins per five minutes.
- Session requests need a CSRF token. Bearer-token requests do not, because a browser cannot add that header on its own.
- Pages send `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN` and a Content-Security-Policy. Files are previewed only when the server picks the type; text is served as `text/plain` inside a sandbox, and SVG is never previewed inline.
- Uploaded names are cleaned with `secure_filename`, and storage keys include a random id, so one upload cannot overwrite another.
- Share tokens are 128 bits of randomness and expire. Expired or revoked links return a "gone" page.

## Tests

```powershell
pip install -r requirements-dev.txt
pytest
ruff check .
```

The 112 tests cover the routes, uploads and validation, the database layer on both backends (including migrating an old database file and concurrent writers), share links, login and CSRF, the helpers, and the cloud detection against fake AWS, Azure and Google metadata servers. CI runs them, plus ShellCheck on every script, on Python 3.12 and 3.13.

## Project layout

```
app/
  main.py            routes, upload rules, auth, metrics, API
  database.py        SQLite and Firestore behind one interface
  storage.py         local disk, Cloud Storage and S3 behind one interface
  cloud_info.py      detects which platform is serving the page
  util.py            file types, sizes, dates
  templates/         pages (Files, Overview, Activity, System, API, share, login)
  static/            style.css and app.js (no libraries, no web fonts)
  app.yaml           App Engine configuration
tools/seed_demo.py   fills the app with sample files for a demo
tests/               pytest suite
deploy/              optional scripts for App Engine, EC2, Azure and Compute Engine
docs/                deployment guide, presentation plan, viva questions, screenshots
```

## More

- [Presentation plan](docs/PRESENTATION.md): the 10-minute talk and the demo steps
- [Viva questions](docs/VIVA.md)
- [Deployment guide](docs/DEPLOYMENT.md): optional, for putting it on a cloud

[MIT licence](LICENSE).
