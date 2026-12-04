# Presentation guide: 10 minutes, solo

**MCA Sem 3 · DSCC Lab Presentation · Div A · 2026–27**

The slide deck follows this plan, and every slide has speaker notes with the same script.

## Timing

| # | Slide | Time | Running total |
|---|---|---|---|
| 1 | One App, Three Clouds (title) | 0:30 | 0:30 |
| 2 | The brief | 0:45 | 1:15 |
| 3 | The application | 0:45 | 2:00 |
| 4 | Architecture: PaaS vs IaaS | 1:00 | 3:00 |
| 5 | Cloud services per platform | 0:45 | 3:45 |
| 6 | Implementation 1: Google App Engine | 1:00 | 4:45 |
| 7 | Implementation 2: virtual machines | 1:00 | 5:45 |
| 8 | **Live demo** | 2:45 | 8:30 |
| 9 | IaaS vs PaaS: results | 0:45 | 9:15 |
| 10 | Takeaways + questions | 0:30 | **9:45** |

That leaves about 15 seconds of slack. If you are running late, cut demo step 5 (logs).

## Script

**1 · Title (0:30)**
"Good morning. I'm [name]. For my DSCC project I built one small web application, CloudShelf, and deployed the same code on three cloud platforms: Google App Engine, an AWS EC2 virtual machine and an Azure virtual machine. That lets me compare PaaS and IaaS with a real working app."

**2 · The brief (0:45)**
"The brief was to show an implementation on the platforms in the syllabus: AWS, Azure and Google Cloud, covering compute, storage, network, database and additional services, plus Google App Engine and virtual machines. Instead of separate small labs, I deployed one application in two service models. Every topic on the right appears in the demo."

**3 · The application (0:45)**
"CloudShelf is written in Python with Flask. You upload a file, the file goes to a storage service and its details go to a database service. The panel at the top reads the cloud's metadata server at 169.254.169.254, so the page shows which cloud, machine and zone served it."

**4 · Architecture (1:00)**
"Both sides run identical code. Only two environment variables change. On the left, PaaS: Google gives me an HTTPS URL, scales the instances, and I use Cloud Storage and Firestore. On the right, IaaS: I rent a bare VM, open port 80 in the firewall, put Nginx in front of Gunicorn, and keep files and a SQLite database on the VM's disk."

**5 · Services per platform (0:45)**
Go through the table row by row: compute, storage (object vs block), network (firewall rules, public IPs), database (managed NoSQL vs SQLite), additional (IAM, Cloud Build, Logging, versions).

**6 · App Engine (1:00)**
"Everything runs from Cloud Shell. My script enables the APIs, creates the App Engine app, a Firestore database and a bucket in Mumbai, and grants the service account access through IAM. The only configuration App Engine needs is app.yaml. One command, `gcloud app deploy`, and Cloud Build packages and launches it. I never logged in to a server."

**7 · Virtual machines (1:00)**
"For IaaS I created a plain Ubuntu VM on each cloud. Networking was my job: a security group on AWS, an NSG on Azure, a firewall rule on Google Cloud. Then the same setup script installs Python and Nginx, creates a virtualenv, registers the app as a systemd service and configures Nginx on port 80. Identical steps on three providers."

**8 · Live demo (2:45)** (see the checklist below)

**9 · Results (0:45)**
"The difference was clear. On the VM I built the server myself, and scaling means a bigger VM or a load balancer. On App Engine it was one command, and Google scales the instances, even down to zero. The trade-off is control: root access on a VM versus supported runtimes only on App Engine." Add your measured times if you have them: "the VM took about __ minutes, App Engine about __."

**10 · Takeaways (0:30)**
"Three takeaways: the same code ran on every cloud, PaaS is fastest to ship, and IaaS gives full control at the cost of operations work. The code is on GitHub. Thank you, I'm happy to take questions."

## Live demo checklist

**The day before**
- [ ] Deploy App Engine, an EC2 VM and an Azure VM ([deployment guide](DEPLOYMENT.md)).
- [ ] Upload one sample file to each so the lists aren't empty.
- [ ] **Take a screenshot of every demo step.** If the college Wi-Fi fails, present from these.
- [ ] Put your App Engine screenshot on slide 3, and fill in your name, roll number and App Engine URL on slides 1 and 10.
- [ ] Rehearse once with a timer.

**Right before you present: open these tabs in order**
1. Your App Engine URL
2. Cloud Console → Cloud Storage → your bucket → `uploads/`
3. Cloud Console → Firestore → `files` collection
4. `http://<EC2 public IP>/`
5. `http://<Azure public IP>/`
6. Cloud Shell, with `curl -s https://YOUR_APP_URL/api/info` already typed

**Demo steps**
1. **App Engine tab:** point at the panel: *Google App Engine · PaaS*, region asia-south1.
2. **Upload** a small PDF, then refresh the bucket tab and the Firestore tab to show the new object and the new document.
3. **EC2 tab:** the same app, but the panel says *AWS EC2 Virtual Machine · IaaS*, with the instance ID, `t3.micro` and the availability zone, read live from AWS.
4. **Azure tab:** *Azure Virtual Machine*, `Standard_B1s`, centralindia.
5. **Cloud Shell:** run the `curl` command, then `gcloud app logs tail -s default` and refresh the page so the request appears in the logs.

**Afterwards:** delete everything ([clean up](DEPLOYMENT.md#clean-up)).
