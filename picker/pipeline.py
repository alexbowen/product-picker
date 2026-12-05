"""The enrichment stages. Each one runs per item, records its status, and saves the batch after every item,
so a batch can be resumed after any failure. Fields you edited by hand are never overwritten unless forced.

  match     Discogs: barcode, then cat no / artist + title; full release (label, cat no, year, credits, ...)
  covers    candidates + the public-URL check for the chosen one
  genre     genres.json suggestion from Discogs genres/styles, and an origin suggestion
  describe  Anthropic API description + meta description
  price     cost / sell / margin
  seo       title tag, meta description, URL handle
"""
import re
import threading
import traceback

from . import covers, describe, discogs, pricing, seo, shopindex, store
from .genres import taxonomy

JOBS = {}


def _done(item, stage, status="done", error=""):
    item["stages"][stage] = {"status": status, "error": error, "at": store.now()}


def edited(item, field):
    return field in (item.get("edited") or [])


def merge_case(sheet, discogs_names):
    """'Bbe Music' + ['BBE'] -> 'BBE Music': take each word's casing from Discogs when it matches."""
    words = {w.lower(): w for n in discogs_names for w in re.findall(r"[\w'’!&.-]+", n or "")}
    return re.sub(r"[\w'’!&.-]+", lambda m: words.get(m.group().lower(), m.group()), sheet or "")


# ----------------------------------------------------------------------------- stages

def stage_match(item, force=False):
    m = item.get("match") or {}
    if m.get("override_url"):
        rid = discogs.resolve_override(m["override_url"])
        item["release"] = discogs.release(rid)
        item["match"] = {**m, "candidates": m.get("candidates") or [], "release_id": rid, "score": 100,
                         "high": True, "how": "pasted URL", "needs_review": False}
    else:
        cands = discogs.search(item)
        best = cands[0] if cands else None
        high = discogs.confident(best)
        item["match"] = {"candidates": cands[:8], "release_id": best and best["id"], "score": best and best["score"],
                         "high": high, "how": ("barcode" if best and best.get("barcode_hit") else "cat no" if best and best.get("cat_hit") else "artist + title") if best else "",
                         "needs_review": not high}
        item["release"] = discogs.release(best["id"]) if best and (high or best["score"] >= 60) else None
    rel = item["release"]
    if rel and item["match"]["high"]:
        # Discogs spelling for confident matches (fixes Pop Stock typos/truncation); never over a hand edit.
        if not edited(item, "artist") and rel.get("artist"):
            item["artist"] = rel["artist"]
        if not edited(item, "title") and rel.get("title"):
            item["title"] = rel["title"]
        if not edited(item, "label"):
            item["label"] = merge_case(item["label"], rel.get("labels") or []) if item["label"] else rel.get("label", "")


def stage_covers(item, force=False):
    c = item["cover"]
    c["candidates"] = covers.candidates(item)
    if edited(item, "cover") and not force:
        c["check"] = covers.check_public(c["url"])
        return
    for cand in c["candidates"][:5]:            # best first; skip any that isn't publicly reachable
        check = covers.check_public(cand["image"])
        if check["ok"]:
            c["url"], c["check"] = check["url"], check
            return
    c["url"] = c["candidates"][0]["image"] if c["candidates"] else ""
    c["check"] = covers.check_public(c["url"]) if c["url"] else {"ok": False, "url": "", "status": None, "note": "no cover found"}


def stage_genre(item, force=False):
    rel = item.get("release") or {}
    sug = taxonomy().suggest(rel.get("genres"), rel.get("styles")) if rel else {"genres": [], "origin": "", "unmapped": [], "undecided": []}
    item["genre_suggestion"] = sug
    if force or not edited(item, "genres"):
        item["genres"] = sug["genres"]
    item["origin_suggested"] = sug["origin"]
    if force or not edited(item, "origin"):
        item["origin"] = sug["origin"]


def stage_describe(item, force=False):
    if edited(item, "description") and not force:
        return
    item["description"] = describe.generate(item)
    if force and "description" in item["edited"]:
        item["edited"].remove("description")


def stage_price(item, force=False):
    override = (item.get("price") or {}).get("override")
    item["price"] = pricing.price(item["source"]["list_price"], override=override)


def stage_seo(item, force=False, taken=()):
    s = item.get("seo") or {}
    d = item.get("description") or {}
    fallback = seo.fallback_description(item["artist"], item["title"], item.get("format_display"), item.get("label"),
                                        describe.year_text(item.get("release")))
    out = {
        "title": s.get("title") if edited(item, "seo_title") and not force else seo.title_tag(item["artist"], item["title"], item["format"], item.get("item_count")),
        "description": s.get("description") if edited(item, "seo_description") and not force else seo.meta_description(d.get("seo_description"), fallback),
        "handle": s.get("handle") if edited(item, "handle") and not force else seo.handle(item["artist"], item["title"], item["catno"], taken),
    }
    item["seo"] = out


STAGE_FUNCS = {"match": stage_match, "covers": stage_covers, "genre": stage_genre,
               "describe": stage_describe, "price": stage_price, "seo": stage_seo}


def taken_handles(batch, except_key=None):
    taken = set(shopindex.get().handles)
    for i in batch["items"]:
        if i["key"] != except_key and i.get("seo") and i["seo"].get("handle"):
            taken.add(i["seo"]["handle"])
    return taken


def run_item_stage(batch, item, stage, force=False):
    try:
        if stage == "seo":
            stage_seo(item, force, taken_handles(batch, item["key"]))
        else:
            STAGE_FUNCS[stage](item, force)
        _done(item, stage)
    except Exception as e:  # recorded on the item; the stage carries on with the next one
        _done(item, stage, "error", str(e) or type(e).__name__)
        if not isinstance(e, (RuntimeError, ValueError, KeyError)):
            traceback.print_exc()
    with store.LOCK:
        store.save(batch)


def needs(item, stage, force):
    if item.get("skip"):
        return False
    st = item["stages"].get(stage)
    return force or not st or st["status"] != "done"


def run(batch_id, stages=None, keys=None, force=False, progress=None):
    """Run stages in order over the batch (or the given item keys). Done items are skipped unless forced."""
    batch = store.get(batch_id)
    stages = [s for s in store.STAGES if s in (stages or store.STAGES)]
    for stage in stages:
        todo = [i for i in batch["items"] if (keys is None or i["key"] in keys) and needs(i, stage, force)]
        for n, item in enumerate(todo, 1):
            job = JOBS.get(batch_id)
            if job and job.get("cancel"):
                return
            if progress:
                progress(stage, n, len(todo), item)
            run_item_stage(batch, item, stage, force)


def start(batch_id, stages=None, keys=None, force=False):
    """Run in a background thread (one job per batch)."""
    job = JOBS.get(batch_id)
    if job and job.get("running"):
        raise RuntimeError("A run is already in progress for this batch")
    job = JOBS[batch_id] = {"running": True, "stage": "", "n": 0, "total": 0, "current": "", "error": "", "cancel": False}

    def progress(stage, n, total, item):
        job.update(stage=stage, n=n, total=total, current=f"{item['artist']} - {item['title']}")

    def work():
        try:
            run(batch_id, stages, keys, force, progress)
        except Exception as e:
            job["error"] = str(e)
            traceback.print_exc()
        finally:
            job["running"] = False

    threading.Thread(target=work, daemon=True).start()
    return job
