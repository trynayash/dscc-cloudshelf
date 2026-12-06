import sqlite3
import time

import pytest

import fake_firestore
from database import FirestoreDB, SQLiteDB, compute_stats

NOW = 1_800_000_000.0     # a fixed moment, so day buckets are predictable
DAY = 86400


def record(n, **over):
    base = {
        "id": f"id{n:03d}", "title": f"Title {n}", "note": "", "filename": f"file{n}.txt",
        "content_type": "text/plain", "size": n * 100, "storage_key": f"uploads/id{n:03d}",
        "uploaded_at": "", "uploaded_ts": NOW - n * 3600, "uploaded_via": "test",
        "category": "Documents", "sha256": f"hash{n}", "downloads": 0,
    }
    return {**base, **over}


@pytest.fixture(params=["sqlite", "firestore"])
def database(request, tmp_path, monkeypatch):
    """Every test here runs against SQLite AND the (fake) Firestore, so they must agree."""
    if request.param == "sqlite":
        monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "db.sqlite"))
        return SQLiteDB()
    fake_firestore.install(monkeypatch)
    return FirestoreDB()


def test_add_get_delete(database):
    database.add_file(record(1))
    assert database.get_file("id001")["title"] == "Title 1"
    assert database.get_file("id001")["downloads"] == 0
    database.delete_file("id001")
    assert database.get_file("id001") is None


def test_list_search_filter_and_sort_agree(database):
    database.add_file(record(1, title="Zebra", note="striped animal", size=300))
    database.add_file(record(2, title="apple", category="Images", filename="apple.png", size=900))
    database.add_file(record(3, title="Mango", note="100%_sweet", size=100))
    titles = lambda **kw: [r["title"] for r in database.list_files(**kw)]  # noqa: E731
    assert titles(sort="newest") == ["Zebra", "apple", "Mango"]
    assert titles(sort="oldest") == ["Mango", "apple", "Zebra"]
    assert titles(sort="name") == ["apple", "Mango", "Zebra"]
    assert titles(sort="size") == ["apple", "Zebra", "Mango"]
    assert titles(q="ANIMAL") == ["Zebra"]
    assert titles(q="apple.PNG") == ["apple"]
    assert titles(q="100%_sweet") == ["Mango"]
    assert titles(q="%") == ["Mango"] and titles(q="_") == ["Mango"]
    assert titles(category="Images") == ["apple"]
    assert titles(q="a", category="Documents") == ["Zebra", "Mango"]


def test_non_ascii_search_is_case_insensitive(database):
    database.add_file(record(1, title="Éclair Müller"))
    assert [r["title"] for r in database.list_files(q="éCLAIR")] == ["Éclair Müller"]
    assert [r["title"] for r in database.list_files(q="MÜLLER")] == ["Éclair Müller"]


def test_downloads_increment_and_sort(database):
    database.add_file(record(1))
    database.add_file(record(2))
    for _ in range(3):
        database.increment_downloads("id002", NOW)
    database.increment_downloads("id001", NOW)
    assert database.get_file("id002")["downloads"] == 3
    assert database.get_file("id002")["last_downloaded_ts"] == NOW
    assert [r["id"] for r in database.list_files(sort="downloads")] == ["id002", "id001"]


def test_checksum_and_share_token_lookup(database):
    database.add_file(record(1))
    assert database.find_by_checksum("hash1")["id"] == "id001"
    assert database.find_by_checksum("missing") is None
    updated = database.update_file("id001", share_token="tok", share_expires_ts=NOW + 99)
    assert updated["share_token"] == "tok"
    assert database.get_by_share_token("tok")["id"] == "id001"
    assert database.get_by_share_token("other") is None
    assert database.get_by_share_token("") is None
    database.update_file("id001", share_token=None, share_expires_ts=None)
    assert database.get_by_share_token("tok") is None


def test_update_rejects_unknown_fields_and_missing_ids(database):
    database.add_file(record(1))
    with pytest.raises(ValueError):
        database.update_file("id001", size=5)
    assert database.update_file("ghost", title="x") is None


def test_activity_log_orders_newest_first_and_filters(database):
    database.log_activity("upload", "a", "first", "laptop", ts=100)
    database.log_activity("download", "a", "second", "laptop", ts=200)
    database.log_activity("upload", "b", "third", "laptop", ts=300)
    assert [r["detail"] for r in database.list_activity()] == ["third", "second", "first"]
    assert [r["detail"] for r in database.list_activity(action="upload")] == ["third", "first"]
    assert len(database.list_activity(limit=1)) == 1


def test_stats_match_between_backends(database):
    database.add_file(record(1, size=1000, category="Documents", downloads=2))
    database.add_file(record(2, size=5000, category="Images", uploaded_ts=NOW - 2 * DAY))
    database.add_file(record(3, size=10, category="Documents", share_token="t",
                             share_expires_ts=NOW + 1000, uploaded_ts=NOW - 9 * DAY))
    stats = database.stats(now=NOW)
    assert stats["total_files"] == 3 and stats["total_bytes"] == 6010
    assert stats["total_downloads"] == 2 and stats["active_shares"] == 1
    assert [c["category"] for c in stats["by_category"]] == ["Images", "Documents"]
    assert stats["by_category"][1] == {"category": "Documents", "count": 2, "bytes": 1010}
    assert [d["count"] for d in stats["uploads_by_day"]] == [0, 0, 0, 0, 1, 0, 1]
    assert stats["top_downloaded"] == [{"id": "id001", "title": "Title 1", "downloads": 2}]


def test_describe(database):
    database.add_file(record(1))
    info = database.describe()
    assert info["tables"]["files"] == 1 and "engine" in info and info["columns"]


# ---- SQLite specifics ----------------------------------------------------------------

def test_expired_shares_are_not_counted():
    rows = [record(1, share_token="t", share_expires_ts=NOW - 1)]
    assert compute_stats(rows, NOW)["active_shares"] == 0


def test_old_database_is_upgraded_without_losing_data(tmp_path, monkeypatch):
    """A database made by the first version (nine columns) must open and keep its rows."""
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute("""CREATE TABLE files (id TEXT PRIMARY KEY, title TEXT, note TEXT, filename TEXT,
        content_type TEXT, size INTEGER, storage_key TEXT, uploaded_at TEXT, uploaded_via TEXT)""")
    conn.execute(
        "INSERT INTO files VALUES ('old1','Old file','keep me','report.pdf','application/pdf',"
        "1234,'uploads/old1-report.pdf','2026-03-01 10:30:00 UTC','App Engine')")
    conn.commit()
    conn.close()

    monkeypatch.setenv("SQLITE_PATH", str(path))
    database = SQLiteDB()
    old = database.get_file("old1")
    assert old["title"] == "Old file" and old["note"] == "keep me" and old["size"] == 1234
    assert old["category"] == "Documents"
    assert old["downloads"] == 0 and old["sha256"] is None
    assert old["uploaded_ts"] == pytest.approx(1772361000.0)       # 2026-03-01 10:30 UTC
    database.add_file(record(1))
    assert len(database.list_files()) == 2
    assert SQLiteDB().get_file("old1")["title"] == "Old file"        # opening twice is safe


def test_sqlite_uses_wal_and_indexes(tmp_path, monkeypatch):
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "w.db"))
    info = SQLiteDB().describe()
    assert info["journal"] == "wal"
    assert {"idx_files_ts", "idx_files_sha", "idx_files_share"} <= set(info["indexes"])


def test_activity_log_is_pruned(tmp_path, monkeypatch):
    monkeypatch.setattr("database.ACTIVITY_KEEP", 5)
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "p.db"))
    database = SQLiteDB()
    for i in range(12):
        database.log_activity("upload", None, f"event {i}", "t", ts=i)
    details = [r["detail"] for r in database.list_activity()]
    assert details == [f"event {i}" for i in range(11, 6, -1)]


def test_concurrent_writers_do_not_lose_updates(tmp_path, monkeypatch):
    import threading
    monkeypatch.setenv("SQLITE_PATH", str(tmp_path / "c.db"))
    database = SQLiteDB()
    database.add_file(record(1))

    def hammer():
        for _ in range(25):
            database.increment_downloads("id001", time.time())

    threads = [threading.Thread(target=hammer) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert database.get_file("id001")["downloads"] == 100
