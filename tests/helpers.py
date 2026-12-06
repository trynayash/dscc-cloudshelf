import io


def upload(client, data=b"hello DSCC", name="notes.txt", title="My notes", note="Unit 1",
           path="/upload", **kwargs):
    return client.post(
        path,
        data={"file": (io.BytesIO(data), name), "title": title, "note": note},
        content_type="multipart/form-data",
        **kwargs,
    )


def api_upload(client, data=b"hello DSCC", name="notes.txt", title="My notes", note="Unit 1",
               **kwargs):
    return upload(client, data, name, title, note, path="/api/upload", **kwargs)


def first_file(client):
    return client.get("/api/files").get_json()[0]
