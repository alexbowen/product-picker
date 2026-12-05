"""Local web app (standard library http.server) on http://127.0.0.1:5077."""
import base64
import json
import mimetypes
import os
import re
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import catalogue, config, covers, discogs, export, formats, labels, pipeline, pricing, shopindex, store
from .genres import taxonomy

STATIC = os.path.join(os.path.dirname(__file__), "static")
EDITABLE = {"artist", "title", "label", "genres", "origin", "include_tracklist", "skip", "reviewed",
            "format", "item_count", "format_display"}


def _catalogue_payload():
    path, items = catalogue.load()
    idx = shopindex.get()
    in_batch = store.keys_in_batches()
    lab = labels.build(items, idx.labels)
    rows = []
    for i, lk in zip(items, lab.pop("keys")):
        h, why = idx.match(i)
        sell = pricing.price(i["list_price"])["sell"] if i["list_price"] is not None else None
        rows.append([i["key"], i["artist"], i["title"], i["label"], i["catno"], i["format_raw"], i["category"],
                     i["list_price"], i["barcode"], (h and why) or "", in_batch.get(i["key"], ""), i["qty"], sell, lk])
    return {"file": os.path.basename(path), "export": idx.path and os.path.basename(idx.path),
            "export_count": idx.count, "export_has_labels": bool(idx.labels),
            "columns": ["key", "artist", "title", "label", "catno", "format", "category", "list_price", "barcode",
                        "in_shop", "in_batch", "qty", "sell", "label_key"], "rows": rows, "labels": lab}


def _rows_for(keys):
    _, items = catalogue.load()
    by = {i["key"]: i for i in items}
    missing = [k for k in keys if k not in by]
    if missing:
        raise KeyError(f"Not in the catalogue: {missing[:5]}")
    return [by[k] for k in keys]


def _batch_payload(batch_id):
    b = store.get(batch_id)
    job = pipeline.JOBS.get(batch_id) or {"running": False}
    return {"batch": b, "job": {k: v for k, v in job.items() if k != "cancel"}}


def _patch_item(batch, item, data):
    """Apply edits from the review page; remember which fields were edited by hand."""
    ed = item.setdefault("edited", [])

    def mark(field):
        if field not in ed:
            ed.append(field)

    for k, v in data.items():
        if k == "origin" and v and v not in config.ORIGINS:
            raise ValueError(f"Origin {v!r} is not in the ORIGINS list in picker/config.py")
        if k == "genres":
            bad = [g for g in v if g not in taxonomy().by_handle]
            if bad:
                raise ValueError(f"Unknown genre handle(s) {bad}")
        if k in EDITABLE:
            if k == "format":
                if v not in formats.TAG:
                    raise ValueError(f"Unknown format {v!r}")
                item["format_tag"] = formats.TAG[v]
                item["format_guessed"] = False
            item[k] = v
            if k in ("artist", "title", "label", "genres", "origin"):
                mark(k)
        elif k == "description":
            d = item.get("description") or {}
            d.update({x: v[x] for x in ("first_line", "paragraphs") if x in v})
            d["warnings"] = []
            item["description"] = d
            mark("description")
        elif k == "price_override":
            item["price"] = pricing.price(item["source"]["list_price"], override=v if v not in ("", None) else None)
            if v not in ("", None):
                mark("price")
            elif "price" in ed:
                ed.remove("price")
        elif k in ("seo_title", "seo_description", "handle"):
            s = item.get("seo") or {}
            s[{"seo_title": "title", "seo_description": "description", "handle": "handle"}[k]] = v
            item["seo"] = s
            mark(k)
        elif k == "cover_url":
            item["cover"]["url"] = v
            item["cover"]["upload"] = ""
            item["cover"]["check"] = covers.check_public(v)
            mark("cover")
        else:
            raise ValueError(f"Field {k} can't be edited")
    if {"artist", "title", "format", "item_count"} & set(data):
        pipeline.stage_seo(item, False, pipeline.taken_handles(batch, item["key"]))


class Handler(BaseHTTPRequestHandler):
    server_version = "product-picker"

    def log_message(self, fmt, *args):
        if not re.match(r'"GET /api/batches/[^ ]+ HTTP', args[0] if args else ""):
            super().log_message(fmt, *args)

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _json(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n else {}

    def _file(self, path):
        if not os.path.isfile(path):
            return self._send(404, {"error": "not found"})
        with open(path, "rb") as fh:
            self._send(200, fh.read(), mimetypes.guess_type(path)[0] or "application/octet-stream")

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def _route(self, method):
        # Only accept requests from this machine's own pages.
        origin = self.headers.get("Origin")
        if method == "POST" and origin and urllib.parse.urlparse(origin).hostname not in ("127.0.0.1", "localhost"):
            return self._send(403, {"error": "forbidden"})
        path = urllib.parse.urlparse(self.path).path
        try:
            if method == "GET" and path in ("/", "/index.html"):
                return self._file(os.path.join(STATIC, "index.html"))
            if method == "GET" and path.startswith("/uploads/"):
                safe = os.path.normpath(path.lstrip("/"))
                if safe.startswith(".."):
                    return self._send(404, {"error": "not found"})
                return self._file(os.path.join(config.DATA_DIR, safe))
            if path.startswith("/api/"):
                return self._send(200, self._api(method, path[5:].strip("/").split("/")))
            return self._send(404, {"error": "not found"})
        except KeyError as e:
            return self._send(404, {"error": str(e).strip("'\"")})
        except (ValueError, RuntimeError) as e:
            return self._send(400, {"error": str(e)})
        except Exception as e:
            traceback.print_exc()
            return self._send(500, {"error": f"{type(e).__name__}: {e}"})

    def _api(self, method, parts):
        if parts == ["status"]:
            try:
                import anthropic  # noqa: F401
                has_sdk = True
            except ImportError:
                has_sdk = False
            idx = shopindex.get()
            return {"catalogue": catalogue.catalogue_path(), "export": idx.path, "export_count": idx.count,
                    "discogs_token": bool(discogs.token()), "anthropic_key": bool(os.environ.get(config.ANTHROPIC_API_KEY_ENV)),
                    "anthropic_sdk": has_sdk, "soft_limit": config.BATCH_SOFT_LIMIT,
                    "origins": config.ORIGINS, "genres": taxonomy().options(), "stages": store.STAGES,
                    "seo_title_max": config.SEO_TITLE_MAX, "seo_description_max": config.SEO_DESCRIPTION_MAX}
        if parts == ["catalogue"]:
            return _catalogue_payload()
        if parts[:1] == ["labels"] and method == "POST":
            d, st = self._json(), labels.store()
            if parts == ["labels", "star"]:
                st.set_star(str(d["name"]), bool(d.get("on")))
            elif parts == ["labels", "merge"]:
                if not d.get("keys") or not d.get("into"):
                    raise ValueError("merge needs keys and into")
                st.merge([str(k) for k in d["keys"]], str(d["into"]))
            elif parts == ["labels", "unmerge"]:
                st.unmerge(str(d["key"]))
            else:
                raise KeyError(f"No API route POST /{'/'.join(parts)}")
            return {"starred": st.data["starred"], "merges": st.data["merges"]}
        if parts == ["shop", "refresh"] and method == "POST":
            idx = shopindex.get(refresh=True)
            return {"export": idx.path, "count": idx.count}
        if parts == ["batches"]:
            if method == "POST":
                d = self._json()
                b = store.create(d.get("name") or "", _rows_for(d.get("keys") or []))
                return {"id": b["id"]}
            return store.list_batches()
        if len(parts) >= 2 and parts[0] == "batches":
            batch_id = parts[1]
            b = store.get(batch_id)
            rest = parts[2:]
            if not rest:
                return _batch_payload(batch_id)
            if rest == ["add"] and method == "POST":
                return {"added": store.add_rows(b, _rows_for(self._json().get("keys") or []))}
            if rest == ["run"] and method == "POST":
                d = self._json()
                pipeline.start(batch_id, d.get("stages"), d.get("keys"), bool(d.get("force")))
                return _batch_payload(batch_id)
            if rest == ["cancel"] and method == "POST":
                if batch_id in pipeline.JOBS:
                    pipeline.JOBS[batch_id]["cancel"] = True
                return {"ok": True}
            if rest == ["summary"]:
                return export.summary(b)
            if rest == ["export"] and method == "POST":
                return export.export(batch_id)
            if len(rest) >= 2 and rest[0] == "items" and method == "POST":
                item = store.item(b, rest[1])
                action = rest[2] if len(rest) > 2 else "patch"
                d = self._json()
                with store.LOCK:
                    if action == "patch":
                        _patch_item(b, item, d)
                    elif action == "remove":
                        b["items"] = [i for i in b["items"] if i["key"] != item["key"]]
                    elif action == "rematch":
                        discogs.parse_url(d.get("url") or "")
                        item["match"] = {**(item.get("match") or {}), "override_url": d["url"]}
                        item["reviewed"] = False
                    elif action == "upload":
                        data = base64.b64decode(d["data"].split(",", 1)[-1])
                        rel = covers.save_upload(batch_id, item["key"], d.get("filename", ""), data)
                        item["cover"]["upload"] = rel
                        item["cover"]["url"] = f"http://{config.HOST}:{config.PORT}/{rel}"
                        item["cover"]["check"] = covers.check_public(item["cover"]["url"])
                        if "cover" not in item["edited"]:
                            item["edited"].append("cover")
                    store.save(b)
                if action == "rematch":
                    pipeline.start(batch_id, ["match", "covers", "genre", "describe", "seo"], [item["key"]], force=True)
                elif action == "regenerate":
                    pipeline.start(batch_id, d.get("stages") or ["describe", "seo"], [item["key"]], force=True)
                return _batch_payload(batch_id)
        raise KeyError(f"No API route {method} /{'/'.join(parts)}")


def serve():
    os.makedirs(config.DATA_DIR, exist_ok=True)
    httpd = ThreadingHTTPServer((config.HOST, config.PORT), Handler)
    print(f"product-picker on http://{config.HOST}:{config.PORT}  (Ctrl-C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
