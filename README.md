<div align="center">

# ☁️ CloudShelf: One App, Three Clouds

**MCA Sem 3 · DSCC Lab Presentation · Div A · 2026–27**

One Flask web app deployed two ways: **PaaS on Google App Engine** and **IaaS virtual machines on AWS, Azure and Google Cloud**. A live panel on every page shows which cloud served the request.

[![CI](https://github.com/trynayash/dscc-cloudshelf/actions/workflows/ci.yml/badge.svg)](https://github.com/trynayash/dscc-cloudshelf/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3-000000?logo=flask&logoColor=white)
![Google App Engine](https://img.shields.io/badge/Google%20App%20Engine-PaaS-4285F4?logo=googlecloud&logoColor=white)
![AWS EC2](https://img.shields.io/badge/AWS%20EC2-IaaS-FF9900?logo=amazonwebservices&logoColor=white)
![Azure VM](https://img.shields.io/badge/Azure%20VM-IaaS-0078D4?logo=microsoftazure&logoColor=white)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

[Quick start](#-quick-start) · [Deploy](#-deploy-to-the-cloud) · [Architecture](#-architecture) · [Presentation](docs/PRESENTATION.md) · [Viva prep](docs/VIVA.md)

<img src="docs/app-screenshot.png" alt="CloudShelf: a 'served by' panel, compute/storage/database cards, an upload form and a list of files" width="860">

</div>

---

## 📌 About

CloudShelf is a small file-sharing app. You upload a file: the **file** goes to a cloud **storage service** and its **details** (title, size, date) go to a cloud **database service**.

At the top of every page, the **"Served by" panel** asks the cloud's metadata server where the app is running. So when the *same* code is opened on App Engine, EC2 and Azure, the panel shows each platform's own instance ID, machine type, zone and IP. That makes the PaaS-vs-IaaS comparison easy to see in a live demo.

## 🎓 Syllabus coverage

| Topic | Where it appears in this project |
|---|---|
| **Compute services** | Google App Engine, AWS EC2, Azure Virtual Machine, Google Compute Engine |
| **Storage services** | Google Cloud Storage (object); EBS, Azure managed disk, GCE persistent disk (block); optional Amazon S3 |
| **Network services** | AWS security group, Azure NSG, GCP VPC firewall rule, public IPs, App Engine HTTPS URL, Nginx reverse proxy |
| **Database services** | Cloud Firestore (managed NoSQL) on App Engine; SQLite on the VMs |
| **Additional services** | IAM roles, Cloud Build, Cloud Logging, App Engine versions and traffic splitting, Cloud Shell |
| **Google App Engine (GAE)** | [`app/app.yaml`](app/app.yaml) + [`deploy/gcp/deploy_app_engine.sh`](deploy/gcp/deploy_app_engine.sh) |
| **Virtual machine implementation** | [`deploy/vm/setup_vm.sh`](deploy/vm/setup_vm.sh), run on EC2, Azure and Compute Engine |
| **Aneka** | Covered in theory in the [viva notes](docs/VIVA.md#syllabus-extras) (needs a Windows/.NET setup) |

## ✨ Features

- **Upload, list, download and delete files** (up to 10 MB)
- **Live platform detection** for App Engine, Cloud Run, Compute Engine, EC2 (IMDSv2), Azure, or your laptop
- **Pluggable backends**: storage `local` / `gcs` / `s3`, database `sqlite` / `firestore`, chosen with environment variables
- **REST API** (`/api/files`, `/api/info`) and a `/health` endpoint for load-balancer checks
- **One-command deploys** for every cloud, run from the browser-based cloud shells
- **Production-style VM setup**: Nginx → Gunicorn → Flask under systemd
- **Tested and linted in CI**: pytest, ruff and ShellCheck on every push

## 🏗 Architecture

```mermaid
flowchart LR
    U([🌐 Browser])

    subgraph PaaS["PaaS · Google App Engine"]
        direction TB
        GAE["App Engine instances<br/>auto-scaled · Gunicorn + Flask"]
        GCS[("Cloud Storage<br/>files")]
        FS[("Firestore<br/>records")]
        GAE --> GCS
        GAE --> FS
    end

    subgraph IaaS["IaaS · VM on AWS EC2 / Azure / Compute Engine"]
        direction TB
        FW{{"Firewall<br/>SG / NSG / VPC rule"}}
        NG["Nginx :80"]
        GU["Gunicorn :8000<br/>systemd service"]
        DISK[("VM disk<br/>uploads")]
        DB[("SQLite")]
        FW --> NG --> GU
        GU --> DISK
        GU --> DB
    end

    U -- "HTTPS appspot.com" --> GAE
    U -- "HTTP public IP" --> FW
```

The application code is identical on both sides. Only two environment variables change:

| Variable | Values | App Engine | VMs |
|---|---|---|---|
| `STORAGE_BACKEND` | `local` · `gcs` · `s3` | `gcs` | `local` (or `s3` on EC2) |
| `DB_BACKEND` | `sqlite` · `firestore` | `firestore` | `sqlite` |
| `GCS_BUCKET` / `S3_BUCKET` | bucket name | set by the deploy script | only with `s3` |
| `UPLOAD_DIR` / `SQLITE_PATH` | paths | not used | `/var/lib/cloudshelf/...` |

### How the app detects the cloud

| Platform | How [`cloud_info.py`](app/cloud_info.py) finds out |
|---|---|
| Google App Engine | Environment variables `GAE_APPLICATION`, `GAE_SERVICE`, `GAE_VERSION` |
| Google Compute Engine | `GET metadata.google.internal/computeMetadata/v1/...` with header `Metadata-Flavor: Google` |
| AWS EC2 | IMDSv2: `PUT 169.254.169.254/latest/api/token`, then `GET .../meta-data/...` with the token |
| Azure VM | `GET 169.254.169.254/metadata/instance?api-version=2021-02-01` with header `Metadata: true` |
| Anything else | Falls back to **Development laptop** |

## 🚀 Quick start

Run it on your laptop first. You need Python 3.10 or newer.

```bash
git clone https://github.com/trynayash/dscc-cloudshelf.git
cd dscc-cloudshelf/app
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install flask
python main.py
```

Open **http://localhost:8080**. The panel says *Development laptop*.

## ☁️ Deploy to the cloud

Run these from each provider's **browser shell** (Google Cloud Shell, AWS CloudShell, Azure Cloud Shell), so you install nothing locally. In each shell, first run `git clone https://github.com/trynayash/dscc-cloudshelf.git && cd dscc-cloudshelf`.

| Platform | Model | Command | Creates |
|---|---|---|---|
| **Google App Engine** | PaaS | `bash deploy/gcp/deploy_app_engine.sh PROJECT_ID` | App Engine app, Firestore, Cloud Storage bucket, IAM roles |
| **AWS EC2** | IaaS | `bash deploy/aws/launch_ec2.sh` | Key pair, security group, Ubuntu `t3.micro` in Mumbai |
| **Azure VM** | IaaS | `bash deploy/azure/create_vm.sh` | Resource group, Ubuntu `B1s` in Central India, NSG rule |
| **Compute Engine** | IaaS | `bash deploy/gcp/create_vm.sh PROJECT_ID` | Firewall rule, Ubuntu `e2-micro` |

📖 **[Full deployment guide](docs/DEPLOYMENT.md)**: console click-through steps, the zero-touch user-data option, traffic splitting, S3, clean-up and troubleshooting.

> ⚠️ **Delete your resources after the presentation**: `bash deploy/cleanup.sh` prints every command.

## 🔌 REST API

| Method | Path | Returns |
|---|---|---|
| `GET` | `/` | Web UI |
| `POST` | `/upload` | Multipart form: `file` (required), `title`, `note` |
| `GET` | `/files/<id>` | Downloads the file |
| `POST` | `/files/<id>/delete` | Deletes the file and its record |
| `GET` | `/api/files` | JSON list of file records |
| `GET` | `/api/info` | JSON: provider, service, model, instance details, backends, uptime |
| `GET` | `/health` | `ok`, for load balancers and uptime checks |

```bash
$ curl -s https://YOUR_APP_URL/api/info
{"provider": "Google Cloud", "service": "Google App Engine", "model": "PaaS", "storage": "Google Cloud Storage — gs://...", ...}
```

## 📁 Project structure

```
dscc-cloudshelf/
├── app/                          # the web app: identical on every cloud
│   ├── main.py                   # Flask routes and REST API
│   ├── cloud_info.py             # detects App Engine / EC2 / Azure / GCE via metadata servers
│   ├── storage.py                # file storage: local | Google Cloud Storage | Amazon S3
│   ├── database.py               # records: SQLite | Cloud Firestore
│   ├── templates/index.html
│   ├── static/style.css
│   ├── requirements.txt
│   └── app.yaml                  # App Engine config (runtime, scaling, env vars)
├── deploy/
│   ├── gcp/deploy_app_engine.sh  # PaaS: App Engine + Cloud Storage + Firestore
│   ├── gcp/create_vm.sh          # IaaS: Compute Engine VM
│   ├── aws/launch_ec2.sh         # IaaS: EC2 VM
│   ├── azure/create_vm.sh        # IaaS: Azure VM
│   ├── vm/setup_vm.sh            # runs ON any Ubuntu VM: Nginx + Gunicorn + systemd
│   ├── vm/user-data.sh           # zero-touch boot script (clones this repo)
│   └── cleanup.sh                # prints the commands to delete everything
├── tests/                        # pytest: routes, uploads, and cloud detection with fake metadata
├── docs/
│   ├── DEPLOYMENT.md             # step-by-step for every cloud + troubleshooting
│   ├── PRESENTATION.md           # 10-minute solo talk: timing, script, demo checklist
│   └── VIVA.md                   # likely viva questions with answers
└── .github/workflows/ci.yml      # pytest + ruff + ShellCheck
```

## 🧪 Testing

```bash
pip install -r requirements-dev.txt
pytest          # 17 tests: app routes plus cloud detection against fake AWS/Azure/GCP metadata servers
ruff check .    # lint
```

CI runs the same checks, plus ShellCheck on every deploy script, on Python 3.12 and 3.13.

## 🎤 Presentation

- **[docs/PRESENTATION.md](docs/PRESENTATION.md)**: slide-by-slide timing for a 10-minute solo talk, the full script and the live-demo checklist
- **[docs/VIVA.md](docs/VIVA.md)**: 17 likely viva questions with short answers

## 📄 License

[MIT](LICENSE). Made for the MCA Sem 3 DSCC Lab, Div A, 2026–27.
