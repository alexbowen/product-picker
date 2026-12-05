"""Discogs match: barcode first, then cover_finder's cat no / artist + title search; then the full release.

Reuses cover_finder.get_json (rate limiting + retries), cover_finder.discogs (search) and cover_finder.score.
"""
import os
import re
import urllib.parse

from . import config
from .util import coverfinder

API = "https://api.discogs.com"


def token():
    return os.environ.get(config.DISCOGS_TOKEN_ENV, "")


def _headers():
    return {"Authorization": f"Discogs token={token()}"}


def _get(path, params=None):
    url = API + path + (("?" + urllib.parse.urlencode(params)) if params else "")
    return coverfinder().get_json(url, "discogs", _headers())


def clean_name(s):
    """'Sphere (19)' -> 'Sphere', 'DJ Muro*' -> 'DJ Muro'."""
    return re.sub(r"\s*\(\d+\)$", "", re.sub(r"\*+$", "", (s or "").strip())).strip()


def prod_for(item):
    """The product dict cover_finder's functions expect."""
    return {"artist": item["source"]["artist"], "release": item["source"]["title"], "catno": item["source"]["catno"],
            "handle": item["key"], "full_title": f"{item['source']['artist']} - {item['source']['title']}"}


def _hit(r):
    a, _, t = (r.get("title") or "").partition(" - ")
    img = r.get("cover_image") or ""
    return {"source": "Discogs", "artist": a, "title": t, "catno": r.get("catno", ""), "year": r.get("year", ""),
            "label": ", ".join((r.get("label") or [])[:1]), "format": ", ".join((r.get("format") or [])[:3]),
            "image": "" if "spacer.gif" in img else img, "thumb": r.get("thumb") or img,
            "link": "https://www.discogs.com" + (r.get("uri") or ""), "id": r.get("id")}


def search(item):
    """-> candidates sorted best first, each with score (0-100), cat_hit, barcode_hit, id."""
    if not token():
        raise RuntimeError(f"{config.DISCOGS_TOKEN_ENV} is not set (add it to product-picker/.env).")
    cf = coverfinder()
    prod = prod_for(item)
    cands, seen = [], set()
    bc = item["source"].get("barcode") or ""
    if len(bc) >= 8:
        for r in (_get("/database/search", {"barcode": bc, "type": "release", "per_page": 8}) or {}).get("results", []):
            if r.get("id") not in seen:
                seen.add(r.get("id"))
                c = _hit(r)
                c["barcode_hit"] = True
                cands.append(c)
    for c in cf.discogs(prod, token()):          # cat no search, then artist + title
        m = re.search(r"/release/(\d+)", c.get("link", ""))
        c["id"] = int(m.group(1)) if m else None
        if c["id"] and c["id"] not in seen:
            seen.add(c["id"])
            c["barcode_hit"] = False
            cands.append(c)
    for c in cands:
        c["score"], c["cat_hit"] = cf.score(prod, c)
        if c.get("barcode_hit"):
            c["score"] = max(c["score"], 95)
    cands = [c for c in cands if c["score"] >= config.MIN_CANDIDATE_SCORE or c.get("barcode_hit")]
    cands.sort(key=lambda c: (-int(bool(c.get("barcode_hit"))), -c["score"]))
    return cands


def confident(c):
    return bool(c) and (c.get("barcode_hit") or (c.get("cat_hit") and c["score"] >= config.DISCOGS_HIGH_CONFIDENCE))


def parse_url(url):
    """Discogs release or master URL (or a bare number) -> ('release'|'master', id)."""
    url = (url or "").strip()
    m = re.search(r"/(release|master)s?/(\d+)", url) or re.fullmatch(r"(r?)(\d+)", url)
    if not m:
        raise ValueError(f"Not a Discogs release URL: {url}")
    kind = "master" if m.group(1) == "master" else "release"
    return kind, int(m.group(2))


def join_artists(artists):
    """Discogs artist credits -> 'A & B', 'A, B', 'A Feat. B'."""
    out = ""
    for a in artists:
        out += clean_name(a.get("anv") or a.get("name"))
        j = (a.get("join") or "").strip()
        if j:
            out += ", " if j == "," else f" {j} "
    return out.strip(" ,")


def _strip_markup(s):
    s = re.sub(r"\[(a|l|m|r)=?([^\]]*)\]", r"\2", s or "")      # [a=Artist], [l=Label]
    s = re.sub(r"\[url=[^\]]*\]([^\[]*)\[/url\]", r"\1", s)
    s = re.sub(r"\[/?[biu]\]", "", s)
    return re.sub(r"\s+\n", "\n", s).strip()


def release(release_id):
    """Full release details, trimmed to what the listing uses."""
    d = _get(f"/releases/{release_id}")
    if not d:
        raise RuntimeError(f"Discogs release {release_id} not found")
    master_year = None
    if d.get("master_id"):
        m = _get(f"/masters/{d['master_id']}") or {}
        master_year = m.get("year") or None
    labels = d.get("labels") or []
    images = d.get("images") or []
    images.sort(key=lambda i: i.get("type") != "primary")
    return {
        "id": d.get("id"),
        "url": d.get("uri") or f"https://www.discogs.com/release/{release_id}",
        "artist": join_artists(d.get("artists") or []),
        "title": d.get("title") or "",
        "label": clean_name(labels[0].get("name")) if labels else "",
        "labels": [clean_name(l.get("name")) for l in labels],
        "catno": labels[0].get("catno") if labels else "",
        "year": d.get("year") or None,
        "master_year": master_year,
        "country": d.get("country") or "",
        "genres": d.get("genres") or [],
        "styles": d.get("styles") or [],
        "formats": [{"name": f.get("name"), "qty": f.get("qty"), "descriptions": f.get("descriptions") or [],
                     "text": f.get("text") or ""} for f in d.get("formats") or []],
        "tracklist": [{"position": t.get("position") or "", "title": t.get("title") or "", "duration": t.get("duration") or ""}
                      for t in d.get("tracklist") or [] if (t.get("type_") or "track") == "track"],
        "credits": [{"name": clean_name(c.get("anv") or c.get("name")), "role": c.get("role") or ""}
                    for c in d.get("extraartists") or []][:30],
        "notes": _strip_markup(d.get("notes"))[:2000],
        "images": [{"uri": i.get("uri") or "", "thumb": i.get("uri150") or i.get("uri") or "", "type": i.get("type")}
                   for i in images if i.get("uri")],
    }


def resolve_override(url):
    kind, rid = parse_url(url)
    if kind == "master":
        m = _get(f"/masters/{rid}")
        if not m or not m.get("main_release"):
            raise RuntimeError(f"Discogs master {rid} has no main release")
        rid = m["main_release"]
    return rid
