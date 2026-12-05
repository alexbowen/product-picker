"""Cover candidates and the public-URL check for Image Src.

Candidates: the matched Discogs release's images first, then the other Discogs search hits, then
cover_finder.find_covers for MusicBrainz/Cover Art Archive, Apple and Deezer (Discogs is skipped there
because the match step already searched it).
"""
import os
import re
import urllib.error
import urllib.request

from . import config
from .util import coverfinder, read_json, write_json

UA = "PatternRecordsPopstockLister/1.0 (+https://patternrecords.pt)"
_CACHE = os.path.join(config.DATA_DIR, "cover-cache.json")


def candidates(item):
    rel = item.get("release") or {}
    out, seen = [], set()

    def add(c):
        if c.get("image") and c["image"] not in seen:
            seen.add(c["image"])
            out.append(c)

    for i, img in enumerate(rel.get("images") or []):
        add({"source": "Discogs (matched)", "image": img["uri"], "thumb": img["thumb"], "score": 100 - i,
             "link": rel.get("url", ""), "note": "primary" if img.get("type") == "primary" else img.get("type") or ""})
    for c in (item.get("match") or {}).get("candidates") or []:
        if c.get("id") != rel.get("id") and c.get("image"):
            add({**c, "source": "Discogs"})

    cache = read_json(_CACHE, {})
    prod = {"artist": item["artist"], "release": item["title"], "catno": item["catno"],
            "handle": item["key"], "full_title": f"{item['artist']} - {item['title']}"}
    key = f"{item['catno']}|{item['artist']}|{item['title']}"
    if key not in cache:
        cache[key] = coverfinder().find_covers(prod, "")     # MusicBrainz, Apple, Deezer
        write_json(_CACHE, cache)
    for c in cache[key]:
        add(c)
    return out


def check_public(url):
    """-> dict(ok, url, status, note). Follows redirects and returns the final URL (Shopify fetches it at import)."""
    if not url:
        return {"ok": False, "url": "", "status": None, "note": "no image"}
    if not re.match(r"^https?://", url):
        return {"ok": False, "url": url, "status": None, "note": "not a web address"}
    if url.startswith(("http://127.", "http://localhost", "http://0.")):
        return {"ok": False, "url": url, "status": None, "note": "local file: upload it in Admin > Content > Files and paste that URL"}
    last = None
    for method, headers in (("HEAD", {}), ("GET", {"Range": "bytes=0-1023"})):
        req = urllib.request.Request(url, method=method, headers={"User-Agent": UA, **headers})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                ctype = r.headers.get("Content-Type", "")
                final = r.geturl()
                if not ctype.startswith("image/"):
                    last = {"ok": False, "url": final, "status": r.status, "note": f"not an image ({ctype or 'no type'})"}
                    continue
                note = "redirected; using the final URL" if final != url else ""
                if not final.startswith("https://"):
                    note = (note + "; " if note else "") + "not https"
                return {"ok": True, "url": final, "status": r.status, "note": note}
        except urllib.error.HTTPError as e:
            last = {"ok": False, "url": url, "status": e.code, "note": f"HTTP {e.code}"}
        except Exception as e:  # network error
            last = {"ok": False, "url": url, "status": None, "note": f"{type(e).__name__}: {e}"}
    return last


def save_upload(batch_id, item_key, filename, data):
    ext = os.path.splitext(filename or "")[1].lower() or ".jpg"
    if ext not in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
        raise ValueError("Upload a JPG, PNG, WEBP or GIF")
    rel = os.path.join("uploads", batch_id, f"{item_key}{ext}")
    path = os.path.join(config.DATA_DIR, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return rel
