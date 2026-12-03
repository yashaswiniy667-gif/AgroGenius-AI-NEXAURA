"""Protected storage for uploaded farmer documents.

* Files are stored under a random id, never under the user's file name, outside the web-served folder.
* Access needs the per-report secret token (only its SHA-256 hash is stored).
* Original bytes are preserved untouched; SHA-256 recorded for traceability.
* Default backend: local filesystem (zero setup). Set MONGODB_URI to use MongoDB + GridFS instead.
* Reports older than SOIL_RETENTION_DAYS (default 30) are purged at start-up; farmers can delete any time.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from ..config import DATA_DIR

MIME = {"pdf": "application/pdf", "jpeg": "image/jpeg", "png": "image/png"}


def safe_name(name):
    base = os.path.basename((name or "report").replace("\\", "/"))
    base = re.sub(r"[^A-Za-z0-9._ \-]", "_", base)[:80]
    return base or "report"


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class FSStore:
    def __init__(self, root=None):
        self.root = Path(root or (DATA_DIR / "soil_reports"))
        self.root.mkdir(parents=True, exist_ok=True)

    def _dir(self, rid):
        if not re.fullmatch(r"[0-9a-f]{32}", rid or ""):
            return None
        return self.root / rid

    def create(self, filename, data, kind):
        rid, token = uuid.uuid4().hex, secrets.token_urlsafe(24)
        d = self.root / rid
        d.mkdir(parents=True)
        if data is not None:
            (d / "original.bin").write_bytes(data)
        rec = dict(id=rid, token_hash=_hash(token), created=_now(), filename=safe_name(filename) if data is not None else None,
                   kind=kind, mime=MIME.get(kind), size=len(data) if data is not None else 0,
                   sha256=hashlib.sha256(data).hexdigest() if data is not None else None)
        self.save(rid, rec)
        return rec, token

    def get(self, rid):
        d = self._dir(rid)
        if not d or not (d / "record.json").exists():
            return None
        return json.loads((d / "record.json").read_text("utf-8"))

    def save(self, rid, rec):
        d = self._dir(rid)
        tmp = d / "record.tmp"
        tmp.write_text(json.dumps(rec), "utf-8")
        os.replace(tmp, d / "record.json")

    def original(self, rid):
        d = self._dir(rid)
        p = d / "original.bin" if d else None
        return p.read_bytes() if p and p.exists() else None

    def delete(self, rid):
        d = self._dir(rid)
        if d and d.exists():
            shutil.rmtree(d)
            return True
        return False

    def purge_older_than(self, days):
        cutoff, n = time.time() - days * 86400, 0
        for d in self.root.iterdir():
            if d.is_dir() and d.stat().st_mtime < cutoff:
                shutil.rmtree(d, ignore_errors=True); n += 1
        return n


class MongoStore:
    """MongoDB + GridFS backend (set MONGODB_URI). NOTE: not exercised in the authoring sandbox (no MongoDB there)."""

    def __init__(self, uri):
        import gridfs
        from pymongo import MongoClient
        db = MongoClient(uri)[os.environ.get("MONGODB_DB", "agrogenius")]
        self.col, self.fs = db["soil_reports"], gridfs.GridFS(db)

    def create(self, filename, data, kind):
        rid, token = uuid.uuid4().hex, secrets.token_urlsafe(24)
        fid = self.fs.put(data, filename=safe_name(filename)) if data is not None else None
        rec = dict(_id=rid, id=rid, token_hash=_hash(token), created=_now(), filename=safe_name(filename) if data is not None else None,
                   kind=kind, mime=MIME.get(kind), size=len(data) if data is not None else 0,
                   sha256=hashlib.sha256(data).hexdigest() if data is not None else None, file_id=fid)
        self.col.insert_one(rec)
        return {k: v for k, v in rec.items() if k not in ("_id", "file_id")}, token

    def get(self, rid):
        r = self.col.find_one({"_id": rid})
        if r:
            r.pop("_id", None); r.pop("file_id", None)
        return r

    def save(self, rid, rec):
        rec = {k: v for k, v in rec.items() if k not in ("_id", "file_id")}
        self.col.update_one({"_id": rid}, {"$set": rec})

    def original(self, rid):
        r = self.col.find_one({"_id": rid})
        return self.fs.get(r["file_id"]).read() if r and r.get("file_id") else None

    def delete(self, rid):
        r = self.col.find_one({"_id": rid})
        if not r:
            return False
        if r.get("file_id"):
            self.fs.delete(r["file_id"])
        self.col.delete_one({"_id": rid})
        return True

    def purge_older_than(self, days):
        return 0   # use a MongoDB TTL index on 'created' in production


_STORE = None


def get_store():
    global _STORE
    if _STORE is None:
        uri = os.environ.get("MONGODB_URI")
        _STORE = MongoStore(uri) if uri else FSStore()
    return _STORE


def check_token(rec, token):
    return bool(rec and token and hmac.compare_digest(rec["token_hash"], _hash(token)))
