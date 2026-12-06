import pytest

from util import ago, categorize, guess_content_type, human_size, preview_kind, until


@pytest.mark.parametrize("name,ctype,expected", [
    ("report.PDF", None, "Documents"), ("notes.md", None, "Documents"),
    ("photo.jpeg", None, "Images"), ("main.py", None, "Code"), ("a.tar", None, "Archives"),
    ("song.mp3", None, "Media"), ("noext", "image/png", "Images"),
    ("noext", "text/plain", "Documents"), ("noext", None, "Other"), ("x.weird", "", "Other"),
])
def test_categorize(name, ctype, expected):
    assert categorize(name, ctype) == expected


@pytest.mark.parametrize("name,expected", [
    ("a.png", "image"), ("a.JPG", "image"), ("a.pdf", "pdf"), ("a.txt", "text"),
    ("a.py", "text"), ("a.html", "text"), ("a.svg", None), ("a.zip", None), ("a", None),
])
def test_preview_kind(name, expected):
    assert preview_kind(name) == expected


def test_human_size():
    assert human_size(0) == "0 B"
    assert human_size(1023) == "1023 B"
    assert human_size(1536) == "1.5 KB"
    assert human_size(10 * 1024 * 1024) == "10.0 MB"
    assert human_size(None) == "0 B"


def test_guess_content_type_prefers_a_specific_declared_type():
    guessed = guess_content_type("a.csv", "application/octet-stream")
    assert guessed in ("text/csv", "application/vnd.ms-excel")
    assert guess_content_type("a.bin", None) == "application/octet-stream"
    assert guess_content_type("a.txt", "text/x-custom") == "text/x-custom"


def test_relative_times():
    now = 1_000_000
    assert ago(now - 10, now) == "just now"
    assert ago(now - 300, now) == "5 min ago"
    assert ago(now - 7200, now) == "2 h ago"
    assert ago(now - 3 * 86400, now) == "3 d ago"
    assert ago(None) == "—"
    assert until(now + 90, now) == "in 2 min"
    assert until(now + 7200, now) == "in 2 h"
    assert until(now + 3 * 86400, now) == "in 3 d"
    assert until(now - 1, now) == "expired"
