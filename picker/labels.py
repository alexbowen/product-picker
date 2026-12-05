"""Label picker data: normalised label keys, starred labels, merges and suspected duplicates.

Starred labels and merges live in data/starred-labels.json (gitignored), saved on every change.
On first start it is seeded with the 65 labels starred in the old "Pop Stock picker" claude.ai page.
"""
import collections
import re
import threading
import unicodedata

from . import config
from .util import read_json, write_json

# Names starred in the old Pop Stock picker (claude.ai artifact, its built-in starred list; nothing
# was ever saved over it). Used once, to seed starred-labels.json.
OLD_PICKER_STARRED = [
    "NUMERO GROUP", "ACE", "COLEMINE", "BIG CROWN", "BBE MUSIC", "GHOSTLY INTL", "STRUT", "INTERNATIONAL ANTHEM",
    "WARP / MUSIC AS USUAL", "!K7", "RVNG", "IDEOLOGIC ORGAN", "LUAKA BOP", "TIMMION RECORDS", "WE WANT SOUNDS", "AGOGO",
    "GONDWANA", "NYEGE NYEGE TAPES", "JAZZ IS DEAD", "PAN", "SMALLTOWN SUPERSOUND", "WE JAZZ", "DFA RECORDS",
    "ON THE CORNER", "SOUL BANK MUSIC", "PLANET MU", "MISSISSIPPI RECORDS", "BLANK FORMS EDITIONS", "SONAR KOLLEKTIV",
    "ZZK RECORDS", "UNSEEN WORLDS", "RECORD KICKS", "AWESOME TAPES", "STONES THROW", "AD 93", "SHELTER PRESS", "KALITA",
    "R&S", "UBIQUITY RECORDS", "RUNE GRAMMOFON", "TIGERSUSHI", "BONGO JOE", "HUBRO", "WORLD OF ECHO", "TOUCHING BASS",
    "AKUPHONE", "CTI INTERNATIONAL", "SAHEL SOUNDS", "INNOVATIVE LEISURE", "ACID JAZZ", "TIGER´S MILK", "TRI ANGLE",
    "TARTELET / K7", "KARTEL / MUSIC AS USUAL", "LATENCY", "INCUNABULUM", "MODULOR", "LUSITANIAN", "NAYA BEAT", "TUNTUM",
    "FRIENDS OF FRIENDS", "X-RAY PRODUCTIONS", "37D03D", "ENCHUFADA", "ROCKET RECORDS",
]

_SUFFIX = re.compile(r"(\s+(records?|recordings?|recs?|rec))+$")
# Looser key, for suspected duplicates only (never merged automatically).
_LOOSE_SUFFIX = re.compile(r"(\s+(music|musique|sounds?|productions?|label|labels|ltd|limited|inc|intl|international|"
                           r"editions?|group|company|co|records?|recordings?|recs?|rec|uk|us|usa|eu))+$")


def _base(name):
    s = unicodedata.normalize("NFKD", name or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = s.replace("&", " and ").replace("´", "'").replace("’", "'").replace("'", "")
    s = re.sub(r"[^a-z0-9/]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def norm(name):
    """Grouping key: case, accents, punctuation and a trailing Records/Recordings ignored."""
    s = _base(name).replace("/", " ")
    s = re.sub(r"^the\s+", "", s)
    t = _SUFFIX.sub("", s).strip()
    return (t or s).replace(" ", "")


def loose(name):
    """Suspected-duplicate key: also drops a distributor after '/', and Music/Sounds/Productions/Intl… suffixes."""
    s = _base(name).split("/")[0].strip()
    s = re.sub(r"^the\s+", "", s)
    t = _LOOSE_SUFFIX.sub("", s).strip()
    return (t or s).replace(" ", "")


class Store:
    """starred-labels.json: {"starred": [display names], "merges": {key: into_key}, "seeded_from": ...}."""

    def __init__(self, path=None):
        self.path = path or config.STARRED_LABELS_FILE
        self.lock = threading.Lock()
        d = read_json(self.path, None)
        if d is None:
            d = {"starred": list(OLD_PICKER_STARRED), "merges": {},
                 "seeded_from": "old Pop Stock picker (claude.ai artifact), 65 starred labels"}
            write_json(self.path, d)
        d.setdefault("starred", [])
        d.setdefault("merges", {})
        self.data = d

    def resolve(self, key):
        seen = set()
        while key in self.data["merges"] and key not in seen:
            seen.add(key)
            key = self.data["merges"][key]
        return key

    def key(self, name):
        return self.resolve(norm(name))

    def starred_keys(self):
        return {self.key(n) for n in self.data["starred"]}

    def set_star(self, name, on):
        with self.lock:
            k = self.key(name)
            keep = [n for n in self.data["starred"] if self.key(n) != k]
            self.data["starred"] = keep + ([name] if on else [])
            write_json(self.path, self.data)

    def merge(self, keys, into):
        with self.lock:
            into = self.resolve(into)
            for k in keys:
                k = self.resolve(k)
                if k != into:
                    self.data["merges"][k] = into
            write_json(self.path, self.data)

    def unmerge(self, key):
        with self.lock:
            self.data["merges"].pop(key, None)
            write_json(self.path, self.data)


_store = None


def store():
    global _store
    if _store is None or _store.path != config.STARRED_LABELS_FILE:
        _store = Store()
    return _store


def build(items, shop_labels=None):
    """Label groups for the picker.

    items: catalogue items. shop_labels: Counter of normalised label -> products in the shop export.
    -> {"keys": [key per item], "labels": [...], "duplicates": [...], "merges": [...]}
    """
    st = store()
    keys = [st.key(i["label"]) for i in items]
    names = collections.defaultdict(collections.Counter)
    for i, k in zip(items, keys):
        names[k][i["label"]] += 1
    starred = st.starred_keys()
    shop = collections.Counter()
    for k, n in (shop_labels or {}).items():
        shop[st.resolve(k)] += n
    labels = []
    for k, c in names.items():
        labels.append({"key": k, "name": c.most_common(1)[0][0], "variants": sorted(c), "titles": sum(c.values()),
                       "starred": k in starred, "shop_products": shop.get(k, 0)})
    labels.sort(key=lambda x: x["name"].lower())

    # Suspected duplicates: different keys with the same loose key. Already-merged keys are gone from `names`.
    by_loose = collections.defaultdict(list)
    for lab in labels:
        by_loose[loose(lab["name"])].append(lab)
    dups = []
    for lk, group in by_loose.items():
        if len(group) > 1 and lk:
            group = sorted(group, key=lambda x: -x["titles"])
            dups.append({"keys": [g["key"] for g in group], "names": [g["name"] for g in group],
                         "titles": [g["titles"] for g in group]})
    dups.sort(key=lambda d: d["names"][0].lower())
    # Names grouped automatically by the normaliser (shown so you can see what was folded together).
    auto = [{"key": l["key"], "name": l["name"], "variants": l["variants"]} for l in labels if len(l["variants"]) > 1]
    merges = [{"key": k, "into": st.resolve(k)} for k in st.data["merges"]]
    return {"keys": keys, "labels": labels, "duplicates": dups, "auto_grouped": auto, "merges": merges,
            "file": st.path}
