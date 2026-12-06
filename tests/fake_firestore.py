"""A tiny in-memory stand-in for google.cloud.firestore, so FirestoreDB can be tested offline."""

import sys
import types


class Increment:
    def __init__(self, amount):
        self.amount = amount


class _Snapshot:
    def __init__(self, data):
        self._data = data

    @property
    def exists(self):
        return self._data is not None

    def to_dict(self):
        return dict(self._data) if self._data is not None else None


class _Document:
    def __init__(self, store, doc_id):
        self.store, self.id = store, doc_id

    def set(self, data):
        self.store[self.id] = dict(data)

    def get(self):
        return _Snapshot(self.store.get(self.id))

    def update(self, fields):
        doc = self.store[self.id]
        for key, value in fields.items():
            doc[key] = doc.get(key, 0) + value.amount if isinstance(value, Increment) else value

    def delete(self):
        self.store.pop(self.id, None)


class _Query:
    def __init__(self, rows):
        self.rows = list(rows)

    def order_by(self, field, direction="ASCENDING"):
        return _Query(sorted(self.rows, key=lambda r: r.get(field, 0),
                             reverse=direction == "DESCENDING"))

    def limit(self, count):
        return _Query(self.rows[:count])

    def stream(self):
        return (_Snapshot(r) for r in self.rows)


class _Collection(_Query):
    def __init__(self, name):
        self.id, self.store, self._auto = name, {}, 0
        super().__init__([])

    @property
    def rows(self):
        return list(self.store.values())

    @rows.setter
    def rows(self, _value):
        pass

    def document(self, doc_id):
        return _Document(self.store, doc_id)

    def add(self, data):
        self._auto += 1
        self.store[f"auto-{self._auto:06d}"] = dict(data)
        return None, None


class Client:
    def __init__(self):
        self._collections = {}

    def collection(self, name):
        return self._collections.setdefault(name, _Collection(name))


class Query:
    DESCENDING = "DESCENDING"
    ASCENDING = "ASCENDING"


def install(monkeypatch):
    import google.cloud

    module = types.ModuleType("google.cloud.firestore")
    module.Client, module.Query, module.Increment = Client, Query, Increment
    monkeypatch.setitem(sys.modules, "google.cloud.firestore", module)
    monkeypatch.setattr(google.cloud, "firestore", module, raising=False)
