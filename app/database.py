"""
Database service layer: where the file RECORDS and the activity log live.

  sqlite    -> a SQLite file on the machine's disk (laptops and VMs)
  firestore -> Google Cloud Firestore, a managed serverless NoSQL database

Both backends offer exactly the same methods, so main.py never knows which one it uses.
"""

import os
import sqlite3
import time
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from util import CATEGORIES, categorize

FIELDS = ["id", "title", "note", "filename", "content_type", "size", "storage_key",
          "uploaded_at", "uploaded_ts", "uploaded_via", "category", "sha256", "downloads",
          "last_downloaded_ts", "share_token", "share_expires_ts"]
UPDATABLE = {"title", "note", "share_token", "share_expires_ts"}
LIST_LIMIT = 500
ACTIVITY_KEEP = 1000

SORT_SQL = {
    "newest": "COALESCE(uploaded_ts, 0) DESC, id",
    "oldest": "COALESCE(uploaded_ts, 0) ASC, id",
    "name": "PYLOWER(title) ASC, id",
    "size": "COALESCE(size, 0) DESC, id",
    "downloads": "downloads DESC, COALESCE(uploaded_ts, 0) DESC, id",
}


# ---- helpers shared by both backends ---------------------------------------

def _matches(record, q, category):
    if category and record.get("category") != category:
        return False
    if q:
        needle = q.lower()
        haystack = " ".join(str(record.get(k) or "") for k in ("title", "filename", "note"))
        return needle in haystack.lower()
    return True


def _sort_key(sort):
    ts = lambda r: r.get("uploaded_ts") or 0  # noqa: E731
    return {
        "newest": lambda r: (-ts(r), r["id"]),
        "oldest": lambda r: (ts(r), r["id"]),
        "name": lambda r: ((r.get("title") or "").lower(), r["id"]),
        "size": lambda r: (-(r.get("size") or 0), r["id"]),
        "downloads": lambda r: (-(r.get("downloads") or 0), -ts(r), r["id"]),
    }.get(sort) or _sort_key("newest")


def compute_stats(rows, now=None):
    """Numbers for the dashboard. Both backends use this, so they always agree."""
    now = now or time.time()
    today = datetime.fromtimestamp(now, timezone.utc).date()
    days = [today - timedelta(days=i) for i in range(6, -1, -1)]
    per_day = Counter(
        datetime.fromtimestamp(r["uploaded_ts"], timezone.utc).date()
        for r in rows if r.get("uploaded_ts"))

    by_category = {}
    for r in rows:
        entry = by_category.setdefault(r.get("category") or "Other", {"count": 0, "bytes": 0})
        entry["count"] += 1
        entry["bytes"] += r.get("size") or 0
    categories = sorted(
        ({"category": c, **v} for c, v in by_category.items()),
        key=lambda e: (-e["bytes"], -e["count"], e["category"]))

    downloaded = sorted((r for r in rows if (r.get("downloads") or 0) > 0),
                        key=lambda r: (-r["downloads"], r["id"]))[:5]
    return {
        "total_files": len(rows),
        "total_bytes": sum(r.get("size") or 0 for r in rows),
        "total_downloads": sum(r.get("downloads") or 0 for r in rows),
        "active_shares": sum(1 for r in rows
                             if r.get("share_token") and (r.get("share_expires_ts") or 0) > now),
        "by_category": categories,
        "uploads_by_day": [{"date": d.isoformat(), "label": d.strftime("%a"),
                            "count": per_day.get(d, 0)} for d in days],
        "top_downloaded": [{"id": r["id"], "title": r["title"], "downloads": r["downloads"]}
                           for r in downloaded],
    }


def _check_updates(fields):
    unknown = set(fields) - UPDATABLE
    if unknown:
        raise ValueError(f"cannot update: {', '.join(sorted(unknown))}")


def _clean(record):
    row = {f: record.get(f) for f in FIELDS}
    row["downloads"] = row["downloads"] or 0
    return row


# ---- SQLite ----------------------------------------------------------------

class SQLiteDB:
    engine = "SQLite"

    def __init__(self):
        configured = os.environ.get("SQLITE_PATH", "data/cloudshelf.db")
        self.configured = configured
        self.path = os.path.abspath(configured)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.label = f"SQLite — {configured}"
        self._init_schema()

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.create_function("PYLOWER", 1, lambda v: str(v or "").lower(), deterministic=True)
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self):
        with self._conn() as conn:
            conn.execute("PRAGMA journal_mode=WAL")  # readers never block the writer
            conn.execute("""
                CREATE TABLE IF NOT EXISTS files (
                    id TEXT PRIMARY KEY, title TEXT, note TEXT, filename TEXT,
                    content_type TEXT, size INTEGER, storage_key TEXT,
                    uploaded_at TEXT, uploaded_ts REAL, uploaded_via TEXT, category TEXT,
                    sha256 TEXT, downloads INTEGER NOT NULL DEFAULT 0,
                    last_downloaded_ts REAL, share_token TEXT, share_expires_ts REAL)
            """)
            self._migrate(conn)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS activity (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, action TEXT NOT NULL,
                    file_id TEXT, detail TEXT, platform TEXT)
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_files_ts ON files(uploaded_ts)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_files_sha ON files(sha256)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_files_share ON files(share_token)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_activity_ts ON activity(ts)")

    def _migrate(self, conn):
        """Upgrade a database created by an older version of the app, keeping its data."""
        have = {row["name"] for row in conn.execute("PRAGMA table_info(files)")}
        added = {"uploaded_ts": "REAL", "category": "TEXT", "sha256": "TEXT",
                 "downloads": "INTEGER NOT NULL DEFAULT 0", "last_downloaded_ts": "REAL",
                 "share_token": "TEXT", "share_expires_ts": "REAL"}
        for name, ddl in added.items():
            if name not in have:
                conn.execute(f"ALTER TABLE files ADD COLUMN {name} {ddl}")
        for row in conn.execute(
                "SELECT id, uploaded_at, filename, content_type FROM files "
                "WHERE uploaded_ts IS NULL OR category IS NULL").fetchall():
            try:
                stamp = datetime.strptime(
                    (row["uploaded_at"] or "").replace(" UTC", ""), "%Y-%m-%d %H:%M:%S"
                ).replace(tzinfo=timezone.utc).timestamp()
            except ValueError:
                stamp = time.time()
            conn.execute(
                "UPDATE files SET uploaded_ts = COALESCE(uploaded_ts, ?), "
                "category = COALESCE(category, ?) WHERE id = ?",
                (stamp, categorize(row["filename"], row["content_type"]), row["id"]))

    # -- files --

    def add_file(self, record):
        row = _clean(record)
        with self._conn() as conn:
            conn.execute(
                f"INSERT INTO files ({', '.join(FIELDS)}) VALUES ({', '.join('?' * len(FIELDS))})",
                [row[f] for f in FIELDS])

    def list_files(self, q=None, category=None, sort="newest"):
        where, args = [], []
        if q:
            escaped = q.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            like = f"%{escaped}%"
            where.append("(PYLOWER(title) LIKE ? ESCAPE '\\' OR PYLOWER(filename) LIKE ? "
                         "ESCAPE '\\' OR PYLOWER(note) LIKE ? ESCAPE '\\')")
            args += [like, like, like]
        if category:
            where.append("category = ?")
            args.append(category)
        sql = "SELECT * FROM files"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += f" ORDER BY {SORT_SQL.get(sort, SORT_SQL['newest'])} LIMIT {LIST_LIMIT}"
        with self._conn() as conn:
            return [dict(r) for r in conn.execute(sql, args).fetchall()]

    def all_files(self):
        with self._conn() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM files").fetchall()]

    def get_file(self, file_id):
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()
        return dict(row) if row else None

    def find_by_checksum(self, sha256):
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM files WHERE sha256 = ? LIMIT 1",
                               (sha256,)).fetchone()
        return dict(row) if row else None

    def get_by_share_token(self, token):
        if not token:
            return None
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM files WHERE share_token = ? LIMIT 1",
                               (token,)).fetchone()
        return dict(row) if row else None

    def update_file(self, file_id, **fields):
        _check_updates(fields)
        if fields:
            sets = ", ".join(f"{k} = ?" for k in fields)
            with self._conn() as conn:
                conn.execute(f"UPDATE files SET {sets} WHERE id = ?",
                             [*fields.values(), file_id])
        return self.get_file(file_id)

    def increment_downloads(self, file_id, ts):
        with self._conn() as conn:  # one atomic statement: safe with several workers
            conn.execute("UPDATE files SET downloads = downloads + 1, last_downloaded_ts = ? "
                         "WHERE id = ?", (ts, file_id))

    def delete_file(self, file_id):
        with self._conn() as conn:
            conn.execute("DELETE FROM files WHERE id = ?", (file_id,))

    def stats(self, now=None):
        return compute_stats(self.all_files(), now)

    # -- activity log --

    def log_activity(self, action, file_id=None, detail="", platform="", ts=None):
        with self._conn() as conn:
            cur = conn.execute(
                "INSERT INTO activity (ts, action, file_id, detail, platform) VALUES (?,?,?,?,?)",
                (ts or time.time(), action, file_id, detail, platform))
            conn.execute("DELETE FROM activity WHERE id <= ?", (cur.lastrowid - ACTIVITY_KEEP,))

    def list_activity(self, limit=100, action=None):
        sql, args = "SELECT * FROM activity", []
        if action:
            sql += " WHERE action = ?"
            args.append(action)
        sql += " ORDER BY ts DESC, id DESC LIMIT ?"
        args.append(int(limit))
        with self._conn() as conn:
            return [dict(r) for r in conn.execute(sql, args).fetchall()]

    # -- introspection (System page) --

    def describe(self):
        with self._conn() as conn:
            tables = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                      for t in ("files", "activity")}
            columns = [f"{r['name']} {r['type']}"
                       for r in conn.execute("PRAGMA table_info(files)")]
            indexes = [r["name"] for r in conn.execute("PRAGMA index_list(files)")
                       if not r["name"].startswith("sqlite_")]
            journal = conn.execute("PRAGMA journal_mode").fetchone()[0]
        return {"engine": f"SQLite {sqlite3.sqlite_version}", "location": self.configured,
                "size_bytes": os.path.getsize(self.path), "tables": tables,
                "columns": columns, "indexes": indexes, "journal": journal}


# ---- Cloud Firestore -------------------------------------------------------

class FirestoreDB:
    engine = "Cloud Firestore"

    def __init__(self):
        from google.cloud import firestore  # imported only when used

        self._firestore = firestore
        self.client = firestore.Client()
        self.col = self.client.collection(os.environ.get("FIRESTORE_COLLECTION", "files"))
        self.activity = self.client.collection(
            os.environ.get("FIRESTORE_ACTIVITY_COLLECTION", "activity"))
        self.label = f"Cloud Firestore — collection '{self.col.id}'"

    def add_file(self, record):
        row = _clean(record)
        self.col.document(row["id"]).set(row)

    def all_files(self):
        return [doc.to_dict() for doc in self.col.stream()]

    def list_files(self, q=None, category=None, sort="newest"):
        # The collection is small, so filtering here keeps results identical to SQLite.
        rows = [r for r in self.all_files() if _matches(r, q, category)]
        return sorted(rows, key=_sort_key(sort))[:LIST_LIMIT]

    def get_file(self, file_id):
        doc = self.col.document(file_id).get()
        return doc.to_dict() if doc.exists else None

    def find_by_checksum(self, sha256):
        return next((r for r in self.all_files() if r.get("sha256") == sha256), None)

    def get_by_share_token(self, token):
        if not token:
            return None
        return next((r for r in self.all_files() if r.get("share_token") == token), None)

    def update_file(self, file_id, **fields):
        _check_updates(fields)
        if fields and self.get_file(file_id):
            self.col.document(file_id).update(fields)
        return self.get_file(file_id)

    def increment_downloads(self, file_id, ts):
        self.col.document(file_id).update(
            {"downloads": self._firestore.Increment(1), "last_downloaded_ts": ts})

    def delete_file(self, file_id):
        self.col.document(file_id).delete()

    def stats(self, now=None):
        return compute_stats(self.all_files(), now)

    def log_activity(self, action, file_id=None, detail="", platform="", ts=None):
        self.activity.add({"ts": ts or time.time(), "action": action, "file_id": file_id,
                           "detail": detail, "platform": platform})

    def list_activity(self, limit=100, action=None):
        query = self.activity.order_by(
            "ts", direction=self._firestore.Query.DESCENDING).limit(ACTIVITY_KEEP)
        rows = [doc.to_dict() for doc in query.stream()]
        if action:
            rows = [r for r in rows if r.get("action") == action]
        return rows[:int(limit)]

    def describe(self):
        return {"engine": "Cloud Firestore", "location": f"collection '{self.col.id}'",
                "size_bytes": None,
                "tables": {"files": len(self.all_files()),
                           "activity": len(list(self.activity.stream()))},
                "columns": FIELDS, "indexes": ["automatic single-field indexes"],
                "journal": "managed by Google"}


def get_database():
    backend = os.environ.get("DB_BACKEND", "sqlite").lower()
    if backend == "firestore":
        return FirestoreDB()
    return SQLiteDB()


__all__ = ["CATEGORIES", "FirestoreDB", "SQLiteDB", "compute_stats", "get_database"]
