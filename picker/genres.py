"""Discogs genres/styles -> Pattern genres (genres.json) and an origin suggestion.

Lookup order per Discogs value: config.DISCOGS_GENRE_MAP, then genres.json labels, handles and mapping keys
(exact, then ignoring case/punctuation/spaces with "&" read as nothing or "and", like the genre migration).
A child genre always brings its parent. DROP is ignored, ORIGIN becomes an origin suggestion.
"""
import re

from . import config
from .util import read_json

SPECIAL = {"DROP", "ORIGIN", "UNDECIDED"}


def _forms(s):
    s = (s or "").lower().strip()
    base = re.sub(r"[^a-z0-9&]", "", s)
    return {s, base, base.replace("&", "and"), base.replace("&", "")}


class Taxonomy:
    def __init__(self, path=config.GENRES_JSON):
        data = read_json(path)
        if not data:
            raise RuntimeError(f"{path} not found")
        self.genres = data.get("genres", [])
        self.by_handle = {g["handle"]: g for g in self.genres}
        labels = {}
        for g in self.genres:
            labels.setdefault(g["label"].strip().lower(), []).append(g["handle"])
        dupes = {k: v for k, v in labels.items() if len(v) > 1}
        if dupes:
            raise RuntimeError(f"genres.json labels must be unique: {dupes}")
        self.lookup = {}
        for g in self.genres:
            for k in _forms(g["label"]) | _forms(g["handle"]):
                self.lookup.setdefault(k, g["handle"])
        for label, target in (data.get("mapping") or {}).items():
            for k in _forms(label):
                self.lookup.setdefault(k, target if (target in SPECIAL or target in self.by_handle) else None)
        self.cfg = {k.lower(): v for k, v in config.DISCOGS_GENRE_MAP.items()}
        bad = [h for v in self.cfg.values() for h in v if h not in self.by_handle]
        if bad:
            raise RuntimeError(f"DISCOGS_GENRE_MAP in picker/config.py has unknown handles: {sorted(set(bad))}")

    def label(self, handle):
        g = self.by_handle.get(handle)
        return g["label"] if g else handle

    def parent(self, handle):
        g = self.by_handle.get(handle)
        return g.get("parent") if g else None

    def options(self):
        return [{"handle": g["handle"], "label": g["label"], "parent": g.get("parent")} for g in self.genres]

    def resolve(self, value):
        """-> list of handles, 'ORIGIN', or None (unmapped)."""
        v = (value or "").strip()
        if v.lower() in self.cfg:
            return list(self.cfg[v.lower()])
        for k in _forms(v):
            if k in self.lookup:
                t = self.lookup[k]
                if t == "DROP":
                    return []
                if t in ("ORIGIN", "UNDECIDED"):
                    return t
                return [t] if t else None
        return None

    def with_parents(self, handles):
        out = []
        for h in handles:
            p = self.parent(h)
            for x in ([p] if p else []) + [h]:
                if x not in out:
                    out.append(x)
        return out

    def suggest(self, genres, styles):
        """-> dict(genres=[handles], origin=str|'', unmapped=[...], undecided=[...])."""
        picked, unmapped, undecided, origin_words = [], [], [], []
        for v in list(styles or []) + list(genres or []):
            r = self.resolve(v)
            if r == "ORIGIN":
                origin_words.append(v)
            elif r == "UNDECIDED":
                undecided.append(v)
            elif r is None:
                unmapped.append(v)
            else:
                picked += [h for h in r if h not in picked]
        full = self.with_parents(picked)
        if len(full) > config.MAX_GENRES:            # keep the first children (styles first) and their parents
            kept = []
            for h in picked:
                trial = self.with_parents(kept + [h])
                if len(trial) <= config.MAX_GENRES:
                    kept.append(h)
            full = self.with_parents(kept)
        return {"genres": full, "origin": suggest_origin(list(styles or []) + list(genres or []) + origin_words),
                "unmapped": unmapped, "undecided": undecided}


def suggest_origin(values):
    hints = {k.lower(): v for k, v in config.ORIGIN_HINTS.items()}
    allowed = set(config.ORIGINS)
    for v in values:
        o = hints.get((v or "").lower())
        if o in allowed:
            return o
        if v in allowed:
            return v
    return ""



_tax = None


def taxonomy():
    global _tax
    if _tax is None:
        _tax = Taxonomy()
    return _tax
