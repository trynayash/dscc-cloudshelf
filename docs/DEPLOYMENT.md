# Deployment guide

> **Optional.** CloudShelf runs fully on a laptop (see the [README](../README.md#run-it)), and nothing here is needed for the lab demo. The scripts below are written from each provider's documentation and checked with ShellCheck in CI, but they have **not been run on live cloud accounts** for this project. Expect to fix small things the first time you use one.

Step-by-step instructions for every platform. Each one should take about 5 minutes.

- [Before you start](#before-you-start)
- [1. Google App Engine (PaaS)](#1-google-app-engine-paas)
- [2. AWS EC2 virtual machine (IaaS)](#2-aws-ec2-virtual-machine-iaas)
- [3. Azure virtual machine (IaaS)](#3-azure-virtual-machine-iaas)
- [4. Google Compute Engine virtual machine (IaaS)](#4-google-compute-engine-virtual-machine-iaas)
- [What setup_vm.sh does](#what-setup_vmsh-does)
- [Optional extras](#optional-extras)
- [Clean up](#clean-up)
- [Troubleshooting](#troubleshooting)

---

## Before you start

| Cloud | Account you need | Browser shell to use |
|---|---|---|
| Google Cloud | A project with **billing enabled** (free-trial credits are enough; App Engine needs billing even for the free F1 instance) | **Cloud Shell**: the `>_` icon at the top of the console |
| AWS | Any AWS account (free tier) | **AWS CloudShell**: the `>_` icon in the top bar |
| Azure | **Azure for Students** gives credit without a card | **Azure Cloud Shell**: the `>_` icon, then choose **Bash** |

You install nothing on your laptop. In whichever cloud shell you are using, get the code with:

```bash
git clone https://github.com/trynayash/dscc-cloudshelf.git
cd dscc-cloudshelf
```

---

## 1. Google App Engine (PaaS)

In **Google Cloud Shell**:

```bash
bash deploy/gcp/deploy_app_engine.sh YOUR_PROJECT_ID
```

The script runs these steps:

| Step | What happens | Syllabus area |
|---|---|---|
| 1 | Enables the App Engine, Firestore, Cloud Storage and Cloud Build APIs | Additional services |
| 2 | Creates the App Engine app in `asia-south1` (Mumbai). **The region can't be changed later.** | Compute |
| 3 | Creates a Firestore database in Native mode | Database |
| 4 | Creates the bucket `gs://YOUR_PROJECT_ID-cloudshelf` | Storage |
| 5 | Grants the App Engine service account `storage.objectAdmin` on the bucket and `datastore.user` on the project | Additional (IAM) |
| 6 | Writes the bucket name into `app.yaml` and runs `gcloud app deploy --version v1` | Compute + Network (HTTPS URL) |

When it finishes it prints a URL like `https://YOUR_PROJECT_ID.<region-code>.r.appspot.com`. Open it: the panel should say **Google App Engine · PaaS**.

Commands that are useful during the demo:

```bash
gcloud app logs tail -s default                     # live request logs (Cloud Logging)
gcloud app versions list                            # every deployed version
gcloud storage ls gs://YOUR_PROJECT_ID-cloudshelf/uploads
curl -s https://YOUR_APP_URL/api/info | python3 -m json.tool
```

Another region: `bash deploy/gcp/deploy_app_engine.sh YOUR_PROJECT_ID us-central1`

---

## 2. AWS EC2 virtual machine (IaaS)

### Option A: one script, in AWS CloudShell

```bash
bash deploy/aws/launch_ec2.sh                       # Mumbai (ap-south-1) by default
AWS_REGION=us-east-1 bash deploy/aws/launch_ec2.sh  # another region
```

The script:
1. creates the key pair `cloudshelf-key`, saved as `~/cloudshelf-key.pem`
2. creates the security group `cloudshelf-sg`, which allows TCP 22 (SSH) and TCP 80 (HTTP)
3. launches an Ubuntu 24.04 `t3.micro` with IMDSv2 required
4. copies the app over SSH and runs `setup_vm.sh`

It then prints `http://<public-ip>/`.

### Option B: click through the AWS Console (good for screenshots)

1. **EC2 → Launch instance**. Name: `cloudshelf-vm`.
2. **AMI:** Ubuntu Server 24.04 LTS. **Instance type:** `t3.micro` (or `t2.micro`).
3. **Key pair:** *Create new key pair* and download the `.pem` file.
4. **Network settings:** tick *Allow SSH traffic* and *Allow HTTP traffic from the internet*.
5. **Advanced details → User data:** paste the contents of [`deploy/vm/user-data.sh`](../deploy/vm/user-data.sh).
6. **Launch instance**. Wait about 3 minutes, then open `http://<Public IPv4 address>/`.

The panel shows **AWS EC2 Virtual Machine**, with the instance ID, instance type and availability zone.

To check the VM, connect with **EC2 Instance Connect** (the *Connect* button) and run `sudo tail -f /var/log/cloudshelf-setup.log`.

---

## 3. Azure virtual machine (IaaS)

### Option A: one script, in Azure Cloud Shell (Bash)

```bash
bash deploy/azure/create_vm.sh                      # Central India by default
LOCATION=southindia bash deploy/azure/create_vm.sh  # if your subscription blocks centralindia
```

The script creates the resource group `cloudshelf-rg` and an Ubuntu 24.04 `Standard_B1s` VM, opens port 80 in the network security group, and installs the app.

### Option B: Azure Portal

1. **Virtual machines → Create → Azure virtual machine**.
2. Resource group: new `cloudshelf-rg`. Image: **Ubuntu Server 24.04 LTS**. Size: **B1s**.
3. Authentication: SSH public key. **Inbound ports:** SSH (22) and HTTP (80).
4. **Advanced → Custom data:** paste [`deploy/vm/user-data.sh`](../deploy/vm/user-data.sh).
5. **Review + create**. After about 3 minutes, open `http://<public IP>/`.

The panel shows **Azure Virtual Machine**, with the VM size, region and resource group.

---

## 4. Google Compute Engine virtual machine (IaaS)

In **Google Cloud Shell**:

```bash
bash deploy/gcp/create_vm.sh YOUR_PROJECT_ID          # us-central1-a (e2-micro is free-tier there)
bash deploy/gcp/create_vm.sh YOUR_PROJECT_ID asia-south1-a
```

The script creates the firewall rule `allow-http-cloudshelf` (tcp:80, target tag `http-server`) and an e2-micro Ubuntu VM, then installs the app.

---

## What setup_vm.sh does

[`deploy/vm/setup_vm.sh`](../deploy/vm/setup_vm.sh) turns any fresh Ubuntu or Debian VM into a production-style web server:

```
Browser ──HTTP :80──▶ Nginx (reverse proxy) ──▶ Gunicorn :8000 (2 workers, systemd) ──▶ Flask app
                                                                │
                                     /var/lib/cloudshelf/uploads  +  cloudshelf.db (SQLite)
```

1. `apt install python3 python3-venv nginx`
2. Creates the system user `cloudshelf` and copies the app to `/opt/cloudshelf`
3. Creates a virtualenv and installs `requirements.txt`
4. Writes `/etc/cloudshelf.env`, which chooses the backends and generates a random `SECRET_KEY`
5. Registers `cloudshelf.service` in systemd, so the app starts on boot and restarts if it crashes
6. Points Nginx at Gunicorn (`client_max_body_size 12M` so 10 MB uploads work)
7. Checks `http://127.0.0.1/health` and prints the public URL

Handy commands on the VM:

```bash
sudo systemctl status cloudshelf nginx
sudo journalctl -u cloudshelf -f          # live app logs
curl -s localhost/api/info                # what the app reports about this machine
```

---

## Optional extras

### App Engine traffic splitting (versions)

Deploy a second version without sending any traffic to it, then split traffic 50/50. Refresh the page a few times and the **Version** field switches between `v1` and `v2`:

```bash
gcloud app deploy app/app.yaml --version v2 --no-promote --quiet
gcloud app services set-traffic default --splits v1=0.5,v2=0.5 --split-by random
# roll back:
gcloud app services set-traffic default --splits v1=1
```

### Amazon S3 for uploads on EC2

1. Create an S3 bucket in the same region.
2. Create an IAM role for EC2 with S3 access to that bucket, then attach it: *Instance → Actions → Security → Modify IAM role*.
3. On the VM:
   ```bash
   sudo sed -i 's/^STORAGE_BACKEND=.*/STORAGE_BACKEND=s3/' /etc/cloudshelf.env
   echo -e "S3_BUCKET=your-bucket-name\nAWS_REGION=ap-south-1" | sudo tee -a /etc/cloudshelf.env
   sudo systemctl restart cloudshelf
   ```
The **Storage** card now shows `Amazon S3 — s3://your-bucket-name`.

---

## Clean up

**Do this right after your presentation** so nothing keeps billing. `bash deploy/cleanup.sh` prints every command:

```bash
# Google Cloud
gcloud compute instances delete cloudshelf-vm --zone=us-central1-a --quiet
gcloud compute firewall-rules delete allow-http-cloudshelf --quiet
gcloud storage rm -r gs://YOUR_PROJECT_ID-cloudshelf
# App Engine apps can only be disabled: Console → App Engine → Settings → Disable application

# AWS
aws ec2 terminate-instances --instance-ids i-XXXXXXXX
aws ec2 delete-security-group --group-name cloudshelf-sg      # after the instance is gone
aws ec2 delete-key-pair --key-name cloudshelf-key

# Azure
az group delete --name cloudshelf-rg --yes --no-wait
```

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `gcloud app deploy` fails with a Cloud Build or permission error | Check that billing is enabled. In IAM, give the Cloud Build service account (`PROJECT_NUMBER@cloudbuild.gserviceaccount.com`) or the default compute service account the *Editor* role, then retry. |
| App Engine shows **500 Server Error** | Run `gcloud app logs tail -s default`. The usual cause is a wrong bucket name in `app.yaml` or missing IAM roles. Rerun the deploy script. |
| Firestore error: database not found | `gcloud firestore databases create --location=asia-south1 --type=firestore-native` |
| VM page doesn't load | Check that port 80 is open (security group / NSG / firewall rule), then on the VM run `sudo systemctl status cloudshelf nginx`. |
| User-data VM never comes up | Connect to the VM and read `/var/log/cloudshelf-setup.log`. The repo must be public. |
| Azure `SkuNotAvailable` or quota error | Try another region: `LOCATION=southindia` or `LOCATION=eastus`. |
| `bash\r: No such file or directory` | The scripts got Windows line endings: `sed -i 's/\r$//' deploy/*/*.sh`. The repo's `.gitattributes` prevents this for normal clones. |
| SSH from Windows: *permissions are too open* on the `.pem` file | Run the AWS script in CloudShell instead, or use the user-data option. |
