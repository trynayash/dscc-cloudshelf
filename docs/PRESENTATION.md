# Presentation guide: 10 minutes, solo

**MCA Sem 3 · DSCC Lab · Div A · 2026–27**

The deck (`CloudShelf-DSCC-Presentation.pptx`) follows this plan, and every slide has speaker notes with the same script. The demo runs on your own laptop, so it does not depend on Wi-Fi or on any cloud account.

## Timing

| # | Slide | Time | Running total |
|---|---|---|---|
| 1 | Title | 0:25 | 0:25 |
| 2 | The brief, and where each topic appears | 0:35 | 1:00 |
| 3 | The application | 0:40 | 1:40 |
| 4 | One application, swappable services | 0:50 | 2:30 |
| 5 | The five categories on each cloud | 0:45 | 3:15 |
| 6 | Storage and database services | 0:50 | 4:05 |
| 7 | Network and security | 0:40 | 4:45 |
| 8 | Additional services | 0:35 | 5:20 |
| 9 | **Live demo** | 2:15 | 7:35 |
| 10 | Deploying the same code | 0:50 | 8:25 |
| 11 | IaaS and PaaS: what changes | 0:35 | 9:00 |
| 12 | Takeaways and questions | 0:30 | **9:30** |

That leaves 30 seconds of slack. If you are running late, shorten slide 6 and skip demo step 3.

## Script

**1 · Title (0:25)**
"Good morning. I'm Yash Suthar. For my DSCC lab I built CloudShelf, a file shelf. Each of the syllabus's cloud service categories is a working part of it: compute, storage, network, database and additional services. It runs here on my laptop, and the same code can run on AWS, Azure or Google Cloud by changing environment variables."

**2 · The brief (0:35)**
"The brief was to show cloud services on AWS, Azure and Google Cloud, plus Google App Engine and virtual machines. Instead of separate small labs, I built one application and mapped every topic onto a part of it." Go down the table quickly.

**3 · The application (0:40)**
"You drop files in, with progress for each one. A file I already have is recognised by its checksum and not stored twice. You can search as you type, filter by type and sort. You can create a link that expires. Along the top are the dashboard, the audit log and a System page showing the services behind it."

**4 · Architecture (0:50)**
"The browser, or curl, talks to one Flask application. The application never touches a disk or a database directly. It calls a storage interface and a database interface. `STORAGE_BACKEND` picks local disk, Google Cloud Storage or Amazon S3. `DB_BACKEND` picks SQLite or Firestore. Here the defaults are the local disk and SQLite. On App Engine the same code would use Cloud Storage and Firestore."

**5 · Services per cloud (0:45)**
"This table answers the brief for each cloud. The second column is what CloudShelf does for each category. The other three are the equivalent managed service on AWS, Azure and Google Cloud." Read one row aloud, for example storage: object storage is S3 or Cloud Storage, block storage is EBS, a managed disk or a persistent disk. Say that the code uses S3, Cloud Storage and Firestore directly and the rest are for comparison.

**6 · Storage and database (0:50)**
"Both layers are small interfaces with several implementations. On the storage side every upload gets a SHA-256 checksum, so a duplicate is refused. The file limit and the quota are checked before anything is written. On the database side SQLite runs in WAL mode with indexes, and an old database file is upgraded in place. Download counters are one atomic statement, so two workers cannot lose a count. There is a Firestore version with identical methods, and the same tests run against both. 112 tests in all."

**7 · Network and security (0:40)**
"Every page is also an API. A share link is a random 128-bit token with an expiry, so someone without an account can open a file until the time runs out, and I can revoke it. The app can be locked with a password: forms carry a CSRF token, scripts use a bearer token, and five wrong passwords in five minutes blocks the login for a while. Uploaded text is served as plain text inside a sandbox."

**8 · Additional services (0:35)**
"The Overview page is built from the database: uploads per day, storage by type, most downloaded files. The Activity page is an audit log of every upload, download, share and delete. On the System page the service check writes a file, reads it back and compares it, then inserts, updates, searches and deletes a record, and cleans up after itself."

**9 · Demo (2:15)** (see the checklist below)

**10 · Deploying (0:50)**
"To put this on a cloud there are two routes. PaaS: App Engine needs one config file, `app.yaml`, and one command. IaaS: on any Ubuntu VM, `setup_vm.sh` installs the packages, builds a virtualenv, registers a systemd service and puts Nginx in front. I want to be clear that these scripts are written and checked by ShellCheck in CI, but I did not run them on live accounts for this demo."

**11 · IaaS vs PaaS (0:35)**
"On a VM I build the server myself: firewall, web server, process manager and patching. Scaling means a bigger VM or a load balancer. On App Engine it is one config file and one command, and Google scales the instances, even down to zero. The trade-off is control: root access and any software on a VM, against supported runtimes only on App Engine."

**12 · Takeaways (0:30)**
"One codebase can run on many clouds. Every service category is working software I can show and test without a cloud account. PaaS ships fastest, and IaaS gives control at the cost of operations work. The code is on GitHub. Thank you, I'm happy to take questions."

## Live demo checklist

**The day before**
- [ ] Push the latest commit to GitHub (`git push`), so the link on the last slide shows this version. Use a phone hotspot if the college or home Wi-Fi blocks the push.
- [ ] Run the whole demo once on the laptop you will present from.
- [ ] Rehearse once with a timer.
- [ ] Check the screenshots in `docs/screenshots/` open. They are your fallback if the app will not start.

**Ten minutes before: start the app**

```powershell
cd dscc-cloudshelf
.venv\Scripts\Activate.ps1
python tools/seed_demo.py
$env:PORT = "5055"
python app/main.py
```

The seed script adds ten sample files and some history. It is safe to run twice. Leave this window open. If you want an empty shelf, delete the `data` folder first.

In a second PowerShell window, in the project folder, create two identical files to drop in step 2:

```powershell
"Week 3 lab notes: deployed, checked logs." | Set-Content notes.txt
Copy-Item notes.txt notes-copy.txt
```

Open these in order: `http://localhost:5055/`, a second PowerShell window in the project folder, and a private browser window ready for step 4.

**Demo steps**
1. **Files page.** Point at the usage figures, the drop zone, the search box and the type filters. "Stored in Local disk, recorded in SQLite" under the title says which backends are active.
2. **Duplicates.** Drop `notes.txt` and `notes-copy.txt` together. The first is stored; the second is refused as a duplicate of the first.
3. **Find and open.** Type `viva` in the search box, clear it, click Images, preview the chart, edit a title.
4. **Share.** Click Share on any file, create a link, copy it and open it in the private window. Close the dialog and show the "Shared in 24 h" tag on the row.
5. **Overview and Activity.** The chart and the audit log now show what you just did.
6. **System.** Run the service check and read out two or three lines.
7. **API and tests.** In the second window:

```powershell
curl.exe -s -F "file=@notes.txt" http://localhost:5055/api/upload
pytest -q
```

   The first command answers with a duplicate (HTTP 409) because step 2 already stored that file. `pytest -q` ends with `112 passed`.

**If something goes wrong**
- Port blocked: pick another with `$env:PORT = "5056"` and restart.
- The page will not load: switch to the screenshots in `docs/screenshots/` and say so.
- A step fails: move on. The Activity page and the tests tell the same story.

## If they ask "did you deploy it?"

No. Say so plainly: "The app runs locally and is tested. The deploy scripts for App Engine, EC2, Azure and Compute Engine are in the repository and pass ShellCheck, but I did not run them on live accounts, because Google App Engine needs a billing prepayment and I chose to spend the time on the application instead." Then offer to walk through `app.yaml` or `setup_vm.sh`.
