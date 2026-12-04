# Viva preparation: likely questions with short answers

### Cloud basics

**1. What is the difference between IaaS, PaaS and SaaS?**
IaaS rents raw infrastructure (VMs, disks, networks), and you manage the OS and everything above it, as with the EC2 and Azure VMs in this project. PaaS gives you a managed runtime: you upload code and the provider runs, scales and patches it, as App Engine does. SaaS is a finished application you just use, such as Gmail or Google Docs.

**2. What are the main cloud service categories you demonstrated?**
Compute (App Engine, EC2, Azure VM, Compute Engine), storage (Cloud Storage as object storage; EBS, managed disk and persistent disk as block storage), network (firewall rules, security groups, NSGs, public IPs, HTTPS URL), database (Firestore, SQLite), and additional services (IAM, Cloud Build, Cloud Logging, App Engine versions).

**3. Object storage vs block storage?**
Block storage (EBS, persistent disk, managed disk) is a virtual hard disk attached to one VM, with a filesystem on it. Object storage (S3, Cloud Storage) keeps whole files as objects in buckets, reached over HTTP. It scales almost without limit and many servers can share it.

### The project

**4. How does the app know which cloud it is running on?**
Every cloud VM can reach a link-local *metadata server* at `169.254.169.254` (GCP also answers at `metadata.google.internal`). It returns the instance ID, type, zone and IPs. AWS uses IMDSv2: first a `PUT` for a session token, then `GET`s with that token. Azure needs the header `Metadata: true`, Google needs `Metadata-Flavor: Google`. App Engine sets environment variables such as `GAE_SERVICE` and `GAE_VERSION`. See [`app/cloud_info.py`](../app/cloud_info.py).

**5. How does the same code use different storage and databases?**
Through two small interfaces, `storage.py` and `database.py`. Environment variables (`STORAGE_BACKEND`, `DB_BACKEND`) pick the implementation at start-up: Cloud Storage and Firestore on App Engine, local disk and SQLite on the VMs.

**6. Why Firestore and Cloud Storage on App Engine, instead of SQLite and local files?**
App Engine instances are temporary and there can be several running at once. Their filesystem is read-only except `/tmp`, which is lost when the instance stops. Data must live in a shared, managed service so every instance sees the same files and records.

**7. Why put Nginx in front of Gunicorn on the VMs?**
Gunicorn runs the Python code. Nginx listens on port 80, buffers slow clients and large uploads, and can serve static files, terminate HTTPS and load-balance. This is the standard production setup; the Flask development server is not meant for production.

**8. What happens if the VM reboots or the app crashes?**
systemd starts `cloudshelf.service` on boot (`systemctl enable`) and restarts it after a crash (`Restart=always`). Nginx is also enabled at boot.

### Networking and security

**9. What is a security group / NSG / firewall rule? Which ports did you open?**
A virtual firewall that allows or blocks traffic to the VM. I opened TCP 22 (SSH, for setup) and TCP 80 (HTTP, for users). Everything else is blocked.

**10. Why did you need IAM roles?**
Least privilege. The App Engine service account gets only `storage.objectAdmin` on one bucket and `datastore.user` for Firestore. There are no passwords or keys in the code: the platform gives the app short-lived credentials automatically.

**11. Is it safe to expose port 22 to 0.0.0.0/0?**
For a short demo it's acceptable. In production you would restrict SSH to your own IP, use a bastion host, or use AWS Systems Manager / IAP tunnels with no open SSH port at all.

### Scaling and availability

**12. How does App Engine scale?**
Through `automatic_scaling` in `app.yaml`. App Engine adds instances as CPU or request load rises, up to `max_instances: 2` in this config, and scales down to `min_instances: 0` when idle. `instance_class: F1` is the smallest instance size.

**13. How would you make the VM version highly available?**
Run several identical VMs in an AWS Auto Scaling group, an Azure VM Scale Set or a GCP managed instance group, behind a load balancer. Move files to S3 or Cloud Storage and records to a managed database (RDS, Cloud SQL or Firestore), so no data lives on a single VM.

**14. What is Cloud Build, and where did you use it?**
When you run `gcloud app deploy`, the code is uploaded and Cloud Build packages it into a container image that App Engine runs. You never see this step, which is part of what PaaS does for you.

### Syllabus extras

**15. What is Aneka?**
Aneka (by Manjrasoft) is a .NET-based cloud application platform, a PaaS for building and running distributed applications on a mix of private machines and public cloud VMs. It offers the Task, Thread and MapReduce programming models, and a master node schedules work onto worker nodes. App Engine runs on Google's servers; Aneka can be installed on your own machines.

**16. What is virtualization, and how does it relate to your VMs?**
A hypervisor (Nitro on AWS, Hyper-V on Azure, KVM on Google Cloud) splits one physical server into many isolated virtual machines, each with its own OS. That is what lets the cloud rent you a `t3.micro` or `B1s` on demand.

**17. Which region did you choose and why?**
Mumbai (`asia-south1` / `ap-south-1`) and Central India for Azure: lowest latency for users in India. The GCE VM uses `us-central1` because the e2-micro free tier exists only in some US regions.
