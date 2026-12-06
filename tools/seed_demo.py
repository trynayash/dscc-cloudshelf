"""
Fill CloudShelf with realistic sample files so the dashboard, search and charts have
something to show. Safe to run more than once: files that already exist are skipped.

    python tools/seed_demo.py            (from the project folder, with the venv active)

It writes into the same storage and database the app uses (data/ by default), so
start the app afterwards with:  python app/main.py
"""

import os
import random
import struct
import sys
import time
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))

import main  # noqa: E402  (needs the sys.path line above)

INK, RED, GREY, PAPER = (26, 26, 26), (140, 29, 24), (190, 188, 182), (250, 250, 248)


class Canvas:
    """A tiny RGB raster so the sample images look like real charts, not flat squares."""

    def __init__(self, width, height, colour=PAPER):
        self.width, self.height = width, height
        self.rows = [bytearray(bytes(colour) * width) for _ in range(height)]

    def rect(self, x0, y0, x1, y1, colour):
        x0, x1 = max(0, x0), min(self.width, x1)
        for y in range(max(0, y0), min(self.height, y1)):
            self.rows[y][x0 * 3:x1 * 3] = bytes(colour) * max(0, x1 - x0)

    def box(self, x0, y0, x1, y1, border=INK, fill=PAPER, weight=3):
        self.rect(x0, y0, x1, y1, border)
        self.rect(x0 + weight, y0 + weight, x1 - weight, y1 - weight, fill)

    def to_png(self):
        def chunk(kind, data):
            body = kind + data
            return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))
        raw = b"".join(b"\x00" + bytes(r) for r in self.rows)
        header = struct.pack(">IIBBBBB", self.width, self.height, 8, 2, 0, 0, 0)
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
                + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def bar_chart():
    c = Canvas(800, 450)
    c.rect(70, 40, 74, 380, INK)                       # y axis
    c.rect(70, 376, 740, 380, INK)                     # x axis
    for i in range(1, 5):
        c.rect(74, 376 - i * 80, 740, 377 - i * 80, GREY)   # grid lines
    bars = [(120, GREY), (190, GREY), (260, RED), (220, GREY), (150, GREY)]
    for n, (height, colour) in enumerate(bars):
        left = 110 + n * 125
        c.rect(left, 376 - height, left + 80, 376, colour)
    return c.to_png()


def block_diagram():
    c = Canvas(640, 360)
    for x0, y0, x1, y1, border in [(30, 140, 150, 220, INK), (230, 140, 380, 220, RED),
                                   (470, 50, 610, 120, INK), (470, 240, 610, 310, INK)]:
        c.box(x0, y0, x1, y1, border=border)
    c.rect(150, 178, 230, 182, INK)                    # browser -> app
    c.rect(380, 178, 425, 182, INK)                    # app -> split
    c.rect(423, 84, 427, 276, INK)
    c.rect(423, 84, 470, 88, INK)                      # split -> storage
    c.rect(423, 272, 470, 276, INK)                    # split -> database
    return c.to_png()


def pdf(text):
    """A one-page PDF that every viewer can open."""
    stream = f"BT /F1 20 Tf 60 740 Td ({text}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
            b"/Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = b"%PDF-1.4\n", []
    for i, obj in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + obj + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    trailer = b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF"
    return out + trailer % (len(objs) + 1, xref)


CSV = (
    "service,model,provider\n"
    "App Engine,PaaS,Google Cloud\nEC2,IaaS,AWS\nVirtual Machine,IaaS,Azure\n"
    "Compute Engine,IaaS,Google Cloud\nCloud Storage,Object storage,Google Cloud\n"
    "S3,Object storage,AWS\nFirestore,NoSQL database,Google Cloud\n"
)
MARKDOWN = (
    b"# IaaS vs PaaS\n\n| | IaaS | PaaS |\n|---|---|---|\n"
    b"| You manage | OS and up | Code and data |\n"
    b"| Example | EC2, Azure VM | App Engine |\n"
)
SCRIPT = (
    b"#!/usr/bin/env bash\nset -euo pipefail\n"
    b"apt-get update -y\napt-get install -y nginx python3-venv\n"
)

PY = '''"""Round-trip a record through the database layer."""
from database import get_database

db = get_database()
print("using", db.label)
'''

SAMPLES = [
    # (file name, bytes, title, note, days ago, downloads)
    ("dscc-unit1-cloud-basics.pdf", pdf("DSCC Unit 1 - Cloud computing basics"),
     "DSCC Unit 1: cloud basics", "Service models, deployment models and characteristics.", 6, 7),
    ("iaas-vs-paas.md", MARKDOWN, "IaaS vs PaaS cheat sheet",
     "One-page comparison for revision.", 5, 4),
    ("cloud-services.csv", CSV.encode(), "Cloud services by provider",
     "Used in the comparison slide.", 4, 2),
    ("architecture.png", block_diagram(), "Architecture diagram",
     "Browser, Flask app, storage and database.", 3, 5),
    ("setup_vm.sh", SCRIPT, "VM setup script",
     "Installs Nginx and Gunicorn behind systemd.", 3, 1),
    ("database_demo.py", PY.encode(), "Database layer demo", "", 2, 0),
    ("lab-manual-draft.txt", ("DSCC lab manual draft\n" + "Experiment notes. " * 40).encode(),
     "Lab manual draft", "Needs the App Engine screenshots.", 2, 3),
    ("results.zip", zlib.compress(os.urandom(6000)) + os.urandom(2000), "Experiment results",
     "Raw logs from the three runs.", 1, 1),
    ("viva-questions.pdf", pdf("Viva questions - cloud computing"), "Viva questions",
     "Seventeen likely questions with short answers.", 1, 6),
    ("storage-comparison.png", bar_chart(), "Storage comparison chart",
     "Local disk against Cloud Storage and S3.", 0, 0),
]


def main_seed():
    random.seed(7)
    created = 0
    for name, data, title, note, days_ago, downloads in SAMPLES:
        stamp = time.time() - days_ago * 86400 - random.randint(0, 40000)
        try:
            record = main.ingest(name, data, None, title, note, uploaded_ts=stamp)
        except main.UploadError as err:
            print(f"  skip  {name}: {err.message}")
            continue
        for _ in range(downloads):
            when = min(stamp + random.randint(600, 80000), time.time())
            main.db.increment_downloads(record["id"], when)
            main.log("download", record, f"{name} · {main.human_size(len(data))}", ts=when)
        created += 1
        print(f"  added {name}")
    print(f"Done: {created} added. Storage: {main.storage.label}  Database: {main.db.label}")


if __name__ == "__main__":
    main_seed()
