"""
Database service layer: where the file RECORDS (title, size, date...) live.

  sqlite    -> a SQLite file on the machine's disk (used on VMs and laptops)
  firestore -> Google Cloud Firestore, a managed serverless NoSQL database
"""

import os
import sqlite3
import threading

FIELDS = ["id", "title", "note", "filename", "content_type", "size",
          "storage_key", "uploaded_at", "uploaded_via"]


class SQLiteDB:
    def __init__(self):
        configured = os.environ.get("SQLITE_PATH", "data/cloudshelf.db")
        self.path = os.path.abspath(configured)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.label = f"SQLite — {configured}"
        self._lock = threading.Lock()
        with self._conn() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS files (
                    id TEXT PRIMARY KEY, title TEXT, note TEXT, filename TEXT,
                    content_type TEXT, size INTEGER, storage_key TEXT,
                    uploaded_at TEXT, uploaded_via TEXT)
            """)

    def _conn(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def add_file(self, record):
        with self._lock, self._conn() as conn:
            conn.execute(
                f"INSERT INTO files ({', '.join(FIELDS)}) VALUES ({', '.join('?' * len(FIELDS))})",
                [record.get(f) for f in FIELDS],
            )

    def list_files(self):
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM files ORDER BY uploaded_at DESC LIMIT 100").fetchall()
        return [dict(r) for r in rows]

    def get_file(self, file_id):
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()
        return dict(row) if row else None

    def delete_file(self, file_id):
        with self._lock, self._conn() as conn:
            conn.execute("DELETE FROM files WHERE id = ?", (file_id,))


class FirestoreDB:
    def __init__(self):
        from google.cloud import firestore  # imported only when used

        self._firestore = firestore
        self.client = firestore.Client()
        self.col = self.client.collection(os.environ.get("FIRESTORE_COLLECTION", "files"))
        self.label = f"Cloud Firestore — collection '{self.col.id}'"

    def add_file(self, record):
        self.col.document(record["id"]).set(record)

    def list_files(self):
        query = self.col.order_by(
            "uploaded_at", direction=self._firestore.Query.DESCENDING).limit(100)
        return [doc.to_dict() for doc in query.stream()]

    def get_file(self, file_id):
        doc = self.col.document(file_id).get()
        return doc.to_dict() if doc.exists else None

    def delete_file(self, file_id):
        self.col.document(file_id).delete()


def get_database():
    backend = os.environ.get("DB_BACKEND", "sqlite").lower()
    if backend == "firestore":
        return FirestoreDB()
    return SQLiteDB()
