"""
Storage service layer: where the uploaded FILES live.

  local -> a folder on the machine's disk (VM block storage: EBS / Managed Disk / PD)
  gcs   -> Google Cloud Storage bucket (object storage)
  s3    -> Amazon S3 bucket (object storage)

Every backend has the same four methods: save, read, delete and describe.
"""

import os
import shutil


class LocalStorage:
    kind = "Local disk"

    def __init__(self):
        configured = os.environ.get("UPLOAD_DIR", "data/uploads")
        self.configured = configured
        self.root = os.path.abspath(configured)
        os.makedirs(self.root, exist_ok=True)
        self.label = f"Local disk — {configured}"
        self.short_label = "the server's disk"

    def _path(self, key):
        path = os.path.abspath(os.path.join(self.root, key))
        if not path.startswith(self.root + os.sep):
            raise ValueError("bad key")
        return path

    def save(self, key, stream, content_type):
        path = self._path(key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        size = 0
        with open(path, "wb") as fh:
            while chunk := stream.read(1024 * 1024):
                fh.write(chunk)
                size += len(chunk)
        return size

    def read(self, key):
        with open(self._path(key), "rb") as fh:
            return fh.read()

    def delete(self, key):
        try:
            os.remove(self._path(key))
        except FileNotFoundError:
            pass

    def describe(self):
        usage = shutil.disk_usage(self.root)
        return {"engine": "Local disk (block storage)", "location": self.configured,
                "disk_total": usage.total, "disk_free": usage.free}


class GCSStorage:
    kind = "Google Cloud Storage"

    def __init__(self):
        from google.cloud import storage  # imported only when used

        self.bucket_name = os.environ["GCS_BUCKET"]
        self.bucket = storage.Client().bucket(self.bucket_name)
        self.label = f"Google Cloud Storage — gs://{self.bucket_name}"
        self.short_label = "Google Cloud Storage"

    def save(self, key, stream, content_type):
        data = stream.read()
        self.bucket.blob(key).upload_from_string(data, content_type=content_type)
        return len(data)

    def read(self, key):
        return self.bucket.blob(key).download_as_bytes()

    def delete(self, key):
        blob = self.bucket.blob(key)
        if blob.exists():
            blob.delete()

    def describe(self):
        return {"engine": "Google Cloud Storage (object storage)",
                "location": f"gs://{self.bucket_name}"}


class S3Storage:
    kind = "Amazon S3"

    def __init__(self):
        import boto3  # imported only when used

        self.bucket = os.environ["S3_BUCKET"]
        self.s3 = boto3.client("s3", region_name=os.environ.get("AWS_REGION"))
        self.label = f"Amazon S3 — s3://{self.bucket}"
        self.short_label = "Amazon S3"

    def save(self, key, stream, content_type):
        data = stream.read()
        self.s3.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)
        return len(data)

    def read(self, key):
        return self.s3.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def delete(self, key):
        self.s3.delete_object(Bucket=self.bucket, Key=key)

    def describe(self):
        return {"engine": "Amazon S3 (object storage)", "location": f"s3://{self.bucket}"}


def get_storage():
    backend = os.environ.get("STORAGE_BACKEND", "local").lower()
    if backend == "gcs":
        return GCSStorage()
    if backend == "s3":
        return S3Storage()
    return LocalStorage()
