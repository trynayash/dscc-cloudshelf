"""
Storage service layer: where the uploaded FILES live.

  local -> a folder on the machine's disk (VM block storage: EBS / Managed Disk / PD)
  gcs   -> Google Cloud Storage bucket (object storage)
  s3    -> Amazon S3 bucket (object storage)
"""

import os


class LocalStorage:
    def __init__(self):
        configured = os.environ.get("UPLOAD_DIR", "data/uploads")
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
        with open(path, "wb") as fh:
            data = stream.read()
            fh.write(data)
        return len(data)

    def read(self, key):
        with open(self._path(key), "rb") as fh:
            return fh.read()

    def delete(self, key):
        try:
            os.remove(self._path(key))
        except FileNotFoundError:
            pass


class GCSStorage:
    def __init__(self):
        from google.cloud import storage  # imported only when used

        bucket_name = os.environ["GCS_BUCKET"]
        self.bucket = storage.Client().bucket(bucket_name)
        self.label = f"Google Cloud Storage — gs://{bucket_name}"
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


class S3Storage:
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


def get_storage():
    backend = os.environ.get("STORAGE_BACKEND", "local").lower()
    if backend == "gcs":
        return GCSStorage()
    if backend == "s3":
        return S3Storage()
    return LocalStorage()
