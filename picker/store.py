"""Batches on disk: out/data/batches/<id>.json, saved after every change so any stage can resume."""
import datetime
import os
import re
import threading

from . import config, formats
from .util import read_json, write_json

LOCK = threading.RLock()
STAGES = ["match", "covers", "genre", "describe", "price", "seo"]
_DIR = os.path.join(config.DATA_DIR, "batches")
_open = {}


def now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def _path(batch_id):
    if not re.fullmatch(r"[a-z0-9-]+", batch_id or ""):
        raise ValueError("bad batch id")
    return os.path.join(_DIR, f"{batch_id}.json")


def new_item(row):
    fmt = formats.parse(row["format_raw"])
    return {
        "key": row["key"],
        "source": {k: row[k] for k in ("artist", "title", "catno", "label", "barcode", "format_raw", "list_price", "row", "artist_raw", "title_raw")},
        "artist": row["artist"], "title": row["title"], "label": row["label"], "catno": row["catno"],
        "barcode": row["barcode"],
        "format": fmt["format"], "item_count": fmt["item_count"], "format_tag": fmt["tag"],
        "format_display": fmt["display"], "format_guessed": fmt["guessed"],
        "include_tracklist": config.INCLUDE_TRACKLIST_DEFAULT,
        "skip": False, "reviewed": False,
        "match": None, "release": None,
        "cover": {"candidates": [], "url": "", "check": None, "upload": ""},
        "genres": [], "genre_suggestion": None, "origin": "", "origin_suggested": "",
        "description": None, "price": None, "seo": None,
        "stages": {},
        "edited": [],          # fields changed by hand; stages never overwrite them unless forced
    }


def list_batches():
    os.makedirs(_DIR, exist_ok=True)
    out = []
    for f in sorted(os.listdir(_DIR)):
        if f.endswith(".json"):
            b = get(f[:-5])
            out.append({"id": b["id"], "name": b["name"], "created": b["created"], "updated": b["updated"],
                        "count": len(b["items"]), "exported": b.get("exported") or []})
    return sorted(out, key=lambda b: b["updated"], reverse=True)


def get(batch_id):
    with LOCK:
        if batch_id not in _open:
            b = read_json(_path(batch_id))
            if b is None:
                raise KeyError(f"No batch {batch_id}")
            _open[batch_id] = b
        return _open[batch_id]


def save(batch):
    with LOCK:
        batch["updated"] = now()
        write_json(_path(batch["id"]), batch)


def create(name, rows):
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "batch").lower()).strip("-") or "batch"
    batch_id = f"{datetime.date.today().isoformat()}-{slug}"[:60].strip("-")
    n = 2
    while os.path.exists(_path(batch_id)):
        batch_id = f"{datetime.date.today().isoformat()}-{slug}-{n}"[:60]
        n += 1
    b = {"id": batch_id, "name": name or batch_id, "created": now(), "updated": now(),
         "items": [new_item(r) for r in rows], "exported": []}
    with LOCK:
        _open[batch_id] = b
        save(b)
    return b


def add_rows(batch, rows):
    with LOCK:
        have = {i["key"] for i in batch["items"]}
        added = [new_item(r) for r in rows if r["key"] not in have]
        batch["items"] += added
        save(batch)
        return len(added)


def item(batch, key):
    for i in batch["items"]:
        if i["key"] == key:
            return i
    raise KeyError(f"No item {key} in batch {batch['id']}")


def keys_in_batches():
    """catalogue key -> batch id, for 'already in a batch' hints in the picker."""
    out = {}
    for b in list_batches():
        for i in get(b["id"])["items"]:
            out.setdefault(i["key"], b["id"])
    return out
