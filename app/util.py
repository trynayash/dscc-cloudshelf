"""Small helpers shared by the app: file categories, previews, sizes and times."""

import mimetypes
import os
import time
from datetime import datetime, timezone

CATEGORIES = ["Documents", "Images", "Code", "Archives", "Media", "Other"]

_EXTENSIONS = {
    "Images": {"png", "jpg", "jpeg", "gif", "webp", "bmp", "svg", "ico"},
    "Documents": {"pdf", "doc", "docx", "ppt", "pptx", "xls", "xlsx", "odt", "ods", "odp",
                  "txt", "md", "rtf", "csv", "tsv", "log"},
    "Code": {"py", "js", "ts", "jsx", "tsx", "java", "c", "h", "cpp", "cs", "go", "rs", "php",
             "rb", "html", "css", "json", "yml", "yaml", "toml", "sh", "bat", "ps1", "sql",
             "xml", "ipynb", "ini", "cfg"},
    "Archives": {"zip", "tar", "gz", "tgz", "bz2", "7z", "rar", "xz"},
    "Media": {"mp3", "wav", "ogg", "flac", "m4a", "mp4", "mkv", "mov", "avi", "webm"},
}
_EXT_TO_CATEGORY = {ext: cat for cat, exts in _EXTENSIONS.items() for ext in exts}

# Only these can be shown inline. Everything is served with a type WE choose, never the
# one the uploader claimed, so an uploaded .html file can never run as a web page.
IMAGE_TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
               "gif": "image/gif", "webp": "image/webp", "bmp": "image/bmp"}
TEXT_PREVIEW = {"txt", "md", "csv", "tsv", "log", "json", "py", "js", "ts", "html", "css",
                "yml", "yaml", "toml", "sh", "sql", "xml", "ini", "cfg", "c", "h", "cpp",
                "java", "go", "rs", "bat", "ps1"}
TEXT_PREVIEW_BYTES = 256 * 1024


def extension(filename):
    return os.path.splitext(filename or "")[1].lstrip(".").lower()


def categorize(filename, content_type=None):
    category = _EXT_TO_CATEGORY.get(extension(filename))
    if category:
        return category
    major = (content_type or "").split("/")[0]
    return {"image": "Images", "audio": "Media", "video": "Media",
            "text": "Documents"}.get(major, "Other")


def guess_content_type(filename, provided=None):
    if provided and provided != "application/octet-stream":
        return provided
    return mimetypes.guess_type(filename or "")[0] or "application/octet-stream"


def preview_kind(filename):
    ext = extension(filename)
    if ext in IMAGE_TYPES:
        return "image"
    if ext == "pdf":
        return "pdf"
    if ext in TEXT_PREVIEW:
        return "text"
    return None


def human_size(num_bytes):
    size = float(num_bytes or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{int(size)} B" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def utc_text(ts, fmt="%d %b %Y, %H:%M UTC"):
    if not ts:
        return "—"
    return datetime.fromtimestamp(ts, timezone.utc).strftime(fmt)


def ago(ts, now=None):
    if not ts:
        return "—"
    seconds = int((now or time.time()) - ts)
    if seconds < 45:
        return "just now"
    if seconds < 3600:
        return f"{max(1, round(seconds / 60))} min ago"
    if seconds < 86400:
        return f"{round(seconds / 3600)} h ago"
    if seconds < 7 * 86400:
        return f"{round(seconds / 86400)} d ago"
    return utc_text(ts, "%d %b %Y")


def until(ts, now=None):
    """How long until a timestamp, e.g. 'in 3 h'. Used for share-link expiry."""
    seconds = int(ts - (now or time.time()))
    if seconds <= 0:
        return "expired"
    if seconds < 3600:
        return f"in {max(1, round(seconds / 60))} min"
    if seconds < 86400:
        return f"in {round(seconds / 3600)} h"
    return f"in {round(seconds / 86400)} d"
