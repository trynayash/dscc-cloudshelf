# Viva preparation: likely questions with short answers

### Cloud basics

**1. What is the difference between IaaS, PaaS and SaaS?**
IaaS rents raw infrastructure (VMs, disks, networks), and you manage the OS and everything above it, as on EC2 or an Azure VM. PaaS gives you a managed runtime: you upload code and the provider runs, scales and patches it, as App Engine does. SaaS is a finished application you just use, such as Gmail or Google Docs.

**2. Which cloud service categories does your project cover?**
Compute (the Flask app, on a VM or App Engine), storage (local disk, Cloud Storage or S3 behind one interface), network (HTTP routes, a REST API, share links, firewall rules and Nginx in the deploy scripts), database (SQLite or Firestore behind one interface) and additional services (login, audit log, usage dashboard, request metrics and a live service check).

**3. Object storage vs block storage?**
Block storage (EBS, persistent disk, managed disk) is a virtual hard disk attached to one VM, with a filesystem on it. Object storage (S3, Cloud Storage) keeps whole files as objects in buckets, reached over HTTP. It scales almost without limit and many servers can share it.

**4. What is virtualization, and how does it relate to a cloud VM?**
A hypervisor (Nitro on AWS, Hyper-V on Azure, KVM on Google Cloud) splits one physical server into many isolated virtual machines, each with its own OS. That is what lets a cloud rent you a small VM on demand.

### The project

**5. How does the same code use different storage and databases?**
Through two small interfaces, `storage.py` and `database.py`. Environment variables (`STORAGE_BACKEND`, `DB_BACKEND`) pick the implementation at start-up. The routes only call the shared methods, so they never know which one is behind them. The database tests run against both SQLite and a fake Firestore, to prove they behave the same.

**6. How does the app know which cloud it is running on?**
Every cloud VM can reach a link-local *metadata server* at `169.254.169.254` (Google also answers at `metadata.google.internal`). It returns the instance ID, type, zone and IPs. AWS uses IMDSv2: a `PUT` for a session token, then `GET`s with that token. Azure needs the header `Metadata: true`, Google needs `Metadata-Flavor: Google`. App Engine sets environment variables such as `GAE_SERVICE`. On a laptop nothing answers, so it shows "Development laptop". See [`app/cloud_info.py`](../app/cloud_info.py).

**7. Why would App Engine use Firestore and Cloud Storage instead of SQLite and local files?**
App Engine instances are temporary and several can run at once. Their filesystem is read-only except `/tmp`, which is lost when the instance stops. Data must live in a shared, managed service so every instance sees the same files and records.

**8. How do you stop the same file being stored twice?**
Every upload gets a SHA-256 checksum. Before saving, the app looks for an existing file with the same checksum. If one exists, it refuses the upload with HTTP 409 and says which file it duplicates. A checksum is used instead of the file name, because two different names can hold identical content.

**9. What is WAL mode and why does the database use it?**
Write-ahead logging: SQLite appends changes to a log file first, so readers are not blocked while a write happens. That matters because Gunicorn runs several worker processes against one database file. Download counters are also updated in a single statement (`downloads = downloads + 1`), so two workers cannot overwrite each other's count. A test with four threads checks this.

**10. How do share links work, and why are they reasonably safe?**
Creating a link stores a random 128-bit token and an expiry time on the file's record. Anyone with `/s/<token>` can view and download that one file until the time runs out, without logging in. The token cannot be guessed, it grants access to only that file, it expires on its own, and it can be revoked at any time. Expired or revoked links show a "gone" page.

**11. How does the login work, and what is CSRF?**
Set `APP_PASSWORD` and the app asks for it, then keeps you logged in with a signed session cookie. Failed attempts are throttled: five in five minutes. CSRF (cross-site request forgery) is when another website makes your browser send a request to this one while you are logged in. To stop it, every form and upload carries a secret token that only pages from this app know. Scripts use an `Authorization: Bearer` header instead, which a browser would not add on its own, so those requests do not need the token.

**12. What does the "service check" on the System page prove?**
It writes a 256 KB file to storage, reads it back and compares it byte for byte, then inserts, updates, searches and deletes a database record, timing each step, and removes everything it created. It is a deeper check than `/health`, which only says the process is alive. If a bucket or database were misconfigured on a cloud, this is the page that would show it.

**13. How did you test the cloud parts without a cloud account?**
Fakes. The detection tests start small local servers that imitate the AWS, Azure and Google metadata servers, and check the app identifies each one correctly. The Firestore backend is tested against a fake client that behaves like the real one. 112 tests in all, run locally and by GitHub Actions on every push, together with ruff and ShellCheck.

**14. What is the audit log for?**
Accountability: it records every upload, download, share, edit, delete and login with a time and the machine that served it, in the same database as the files. Old entries are pruned automatically so it cannot grow without limit.

**15. What limits did you put on uploads, and why?**
10 MB per file and a 100 MB total quota, both adjustable with `MAX_UPLOAD_MB` and `QUOTA_MB`. They are checked before anything is written, so a huge file cannot fill the disk. The replies are HTTP 413 (too large) and 507 (storage full).

### Networking and security

**16. What is a security group / NSG / firewall rule? Which ports would you open?**
A virtual firewall that allows or blocks traffic to a VM. For this app: TCP 22 (SSH, for setup) and TCP 80 (HTTP, for users). Everything else stays blocked.

**17. Which IAM permissions would the app need on Google Cloud?**
Least privilege. The App Engine service account needs `storage.objectAdmin` on one bucket and `datastore.user` for Firestore, nothing more. There are no passwords or keys in the code: the platform gives the app short-lived credentials automatically.

**18. Is it safe to expose port 22 to the whole internet?**
For a short demo it is acceptable. In production you would restrict SSH to your own IP, use a bastion host, or use AWS Systems Manager or Google IAP tunnels with no open SSH port at all.

**19. What does `TRUST_PROXY=1` do?**
Behind Nginx or a load balancer, every request appears to come from the proxy. Setting `TRUST_PROXY=1` makes the app read the real client address and whether the request used HTTPS from the `X-Forwarded-*` headers. It must only be set when a proxy really sits in front, because otherwise a client could fake those headers.

### Scaling, deployment and availability

**20. How does App Engine scale?**
Through `automatic_scaling` in `app.yaml`. It adds instances as CPU or request load rises, up to `max_instances: 2` here, and scales down to `min_instances: 0` when idle. `instance_class: F1` is the smallest size.

**21. Why put Nginx in front of Gunicorn on a VM?**
Gunicorn runs the Python code. Nginx listens on port 80, buffers slow clients and large uploads, and can serve static files, terminate HTTPS and load-balance. This is the standard production setup; the Flask development server is not meant for production.

**22. What happens if the VM reboots or the app crashes?**
systemd starts `cloudshelf.service` on boot and restarts it after a crash (`Restart=always`). Nginx is also enabled at boot.

**23. How would you make the VM version highly available?**
Run several identical VMs in an AWS Auto Scaling group, an Azure VM Scale Set or a GCP managed instance group, behind a load balancer. Move files to S3 or Cloud Storage and records to a managed database, so no data lives on a single VM. The storage and database interfaces already allow that change with two environment variables.

**24. What is Cloud Build, and where does it appear?**
When you run `gcloud app deploy`, the code is uploaded and Cloud Build packages it into a container image that App Engine runs. You never see this step, which is part of what PaaS does for you.

**25. Did you deploy it to a cloud?**
No. The app runs locally and is tested. The scripts for App Engine, EC2, Azure and Compute Engine are in the repository and pass ShellCheck, but I did not run them on live accounts for this lab. The cloud-specific code paths (S3, Cloud Storage, Firestore, the metadata servers) are covered by tests that use fakes.

### Syllabus extras

**26. What is Aneka?**
Aneka (by Manjrasoft) is a .NET-based cloud application platform, a PaaS for building and running distributed applications on a mix of private machines and public cloud VMs. It offers the Task, Thread and MapReduce programming models, and a master node schedules work onto worker nodes. App Engine runs on Google's servers; Aneka can be installed on your own machines.

**27. Where would you deploy it, and why?**
Mumbai (`asia-south1` on Google Cloud, `ap-south-1` on AWS) or Central India on Azure: the lowest latency for users in India.
