"""A checked copy of the databases after every session.

Copies go to BACKUP_DIR from settings.env, one folder per session. Use a
folder that leaves this computer, such as iCloud Drive: a copy on the
same disk does not survive the disk. A copy is taken with SQLite's own
backup, so it is whole even while SubMOA writes, and it is read back
before it counts. Settings are not copied: they hold the ntfy topic.

The signal ledger and the paper trades must copy or there is no copy.
The module ledger rides along when it exists: a fault in it is written
into the manifest and never costs the copy of the other two.

On a Google Cloud machine BACKUP_BUCKET also sends each copy to Cloud
Storage. The machine needs permission to add files there and nothing more,
so a fault on it cannot delete or change an earlier copy.
"""
import base64
import contextlib
import hashlib
import json
import os
import re
import shutil
import sqlite3
import urllib.parse
import urllib.request
from datetime import datetime

FILES = ("ledger.db", "paper.db")
EXTRA = ("modules.db", "insider.db")  # copied when there, never required
KEEP = 30                       # newest copies, plus the first of a month
DAY = re.compile(r"\d{4}-\d\d-\d\d")
TOKEN = ("http://metadata.google.internal/computeMetadata/v1/instance/"
         "service-accounts/default/token")
UPLOAD = "https://storage.googleapis.com/upload/storage/v1/b/{}/o?{}"


def bucket():
    return os.environ.get("BACKUP_BUCKET", "").strip()


def folder(home):
    chosen = os.environ.get("BACKUP_DIR", "").strip()
    return os.path.expanduser(chosen) if chosen \
        else os.path.join(home, "backups")


def _counts(path):
    """{table: rows} of a healthy database. Raises if it is damaged."""
    conn = sqlite3.connect(f"file:{urllib.parse.quote(path)}?mode=ro",
                           uri=True, timeout=30)
    try:
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError(f"{os.path.basename(path)} is damaged")
        return {name: conn.execute(
            f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
            for (name,) in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()}
    finally:
        conn.close()


def _hash(path):
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _copy(source, target):
    """One consistent copy, in one file and without a write-ahead log."""
    old = sqlite3.connect(f"file:{urllib.parse.quote(source)}?mode=ro",
                          uri=True, timeout=30)
    new = sqlite3.connect(target)
    try:
        old.backup(new)
        new.execute("PRAGMA journal_mode=DELETE")
    finally:
        old.close()
        new.close()


def save(home, now, version):
    """Copy, read back, then replace an earlier copy of the same day."""
    root, day = folder(home), now.date()
    part, done = (os.path.join(root, name)
                  for name in (f".{day.isoformat()}.part", day.isoformat()))
    shutil.rmtree(part, ignore_errors=True)
    os.makedirs(part)
    told = {"version": version, "at": now.isoformat(), "files": {}}
    for name in FILES:
        _copy(os.path.join(home, name), os.path.join(part, name))
        told["files"][name] = {
            "rows": _counts(os.path.join(part, name)),
            "sha256": _hash(os.path.join(part, name))}
    for name in EXTRA:
        if not os.path.exists(os.path.join(home, name)):
            continue
        try:
            _copy(os.path.join(home, name), os.path.join(part, name))
            told["files"][name] = {
                "rows": _counts(os.path.join(part, name)),
                "sha256": _hash(os.path.join(part, name))}
        except Exception as exc:
            with contextlib.suppress(OSError):
                os.remove(os.path.join(part, name))
            told.setdefault("left_out", {})[name] = \
                f"{type(exc).__name__}: {exc}"
    with open(os.path.join(part, "manifest.json"), "w") as handle:
        json.dump(told, handle, indent=1)
    verify(part)
    shutil.rmtree(done, ignore_errors=True)
    os.replace(part, done)
    prune(root)
    if bucket():
        send(done, now)
    return done


def send(path, now):
    """Add a finished copy to the bucket, its manifest last."""
    ask = urllib.request.Request(TOKEN, headers={"Metadata-Flavor": "Google"})
    with urllib.request.urlopen(ask, timeout=10) as response:
        token = json.load(response)["access_token"]
    for name in (*listed(path), "manifest.json"):
        with open(os.path.join(path, name), "rb") as handle:
            data = handle.read()
        query = urllib.parse.urlencode({
            "uploadType": "media", "ifGenerationMatch": 0,   # never replace
            "name": f"{now:%Y-%m-%dT%H%M%S}/{name}"})
        put = urllib.request.Request(
            UPLOAD.format(urllib.parse.quote(bucket(), safe=""), query), data,
            {"Authorization": f"Bearer {token}",
             "Content-Type": "application/octet-stream"})
        with urllib.request.urlopen(put, timeout=60) as response:
            stored = json.load(response)["md5Hash"]
        if base64.b64decode(stored) != hashlib.md5(data).digest():
            raise ValueError(f"{name} arrived damaged in {bucket()}")


def listed(path):
    """The files of a copy: the two every copy has, then any extra."""
    with open(os.path.join(path, "manifest.json")) as handle:
        files = json.load(handle)["files"]
    return (*FILES, *(name for name in EXTRA if name in files))


def verify(path):
    """The copy's manifest, after checking the files against it."""
    with open(os.path.join(path, "manifest.json")) as handle:
        told = json.load(handle)
    for name in listed(path):
        own, entry = os.path.join(path, name), told["files"][name]
        if _hash(own) != entry["sha256"] or _counts(own) != entry["rows"]:
            raise ValueError(f"{name} does not match its manifest")
    return told


def days(root):
    """Finished copies, oldest first."""
    try:
        return sorted(name for name in os.listdir(root)
                      if DAY.fullmatch(name) and os.path.exists(
                          os.path.join(root, name, "manifest.json")))
    except FileNotFoundError:
        return []


def prune(root):
    """Keep the newest KEEP copies and the first of every month."""
    every, months = days(root), {}
    for name in every:
        months.setdefault(name[:7], name)
    for name in every[:-KEEP]:
        if name != months[name[:7]]:
            shutil.rmtree(os.path.join(root, name))


def newest(home):
    """When the newest copy was made, or None."""
    root = folder(home)
    every = days(root)
    if not every:
        return None
    with open(os.path.join(root, every[-1], "manifest.json")) as handle:
        return datetime.fromisoformat(json.load(handle)["at"])


def restore(path, home):
    """Put a checked copy into a home that has no databases yet."""
    told = verify(path)
    os.makedirs(home, exist_ok=True)
    taken = [name for name in listed(path)
             if os.path.exists(os.path.join(home, name))]
    if taken:
        raise FileExistsError(
            f"{home} already has {' and '.join(taken)}. Move them away "
            "first; a ledger is never overwritten")
    for name in listed(path):
        shutil.copyfile(os.path.join(path, name), os.path.join(home, name))
    return told
