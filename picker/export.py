"""Dry-run summary, validation and the Shopify CSV export (same conventions as the other supplier scripts)."""
import collections
import csv
import os
import re

from . import config, describe, shopindex, store
from .genres import taxonomy

GENRE_HEADER = "Pattern genre (product.metafields.custom.pattern_genre)"
COLUMNS = [
    "Handle", "Title", "Body (HTML)", "Vendor", "Product Category", "Type", "Tags", "Published",
    "Option1 Name", "Option1 Value", "Variant SKU", "Variant Grams", "Variant Inventory Tracker",
    "Variant Inventory Qty", "Variant Inventory Policy", "Variant Fulfillment Service", "Variant Price",
    "Variant Requires Shipping", "Variant Taxable", "Variant Barcodes", "Image Src", "Image Position",
    "Image Alt Text", "Cost per item", "SEO Title", "SEO Description",
    "Condition (product.metafields.custom.condition)",
    "Format (product.metafields.custom.format)",
    "Item Count (product.metafields.custom.item_count)",
    "Label (product.metafields.custom.label)",
    "Origin (product.metafields.custom.origin)",
    "Availability (product.metafields.custom.pattern_availability)",
    GENRE_HEADER,      # list.metaobject_reference: genre handles joined by "; " (tested with genre-test)
    "Status",
]
FORMATS = ('LP', '12" Single', '10" Single', '7" Single', 'CD')


def paths(batch_id):
    return {
        "csv": os.path.join(config.OUT_DIR, f"{batch_id}-shopify.csv"),
        "checklist": os.path.join(config.OUT_DIR, f"{batch_id}-checklist.md"),
    }


def active(batch):
    return [i for i in batch["items"] if not i.get("skip")]


def validate_item(item, handles_seen):
    errors, warnings = [], []
    p = item.get("price") or {}
    s = item.get("seo") or {}
    c = item.get("cover") or {}
    for stage in store.STAGES:
        st = item["stages"].get(stage)
        if not st:
            errors.append(f"{stage} not run")
        elif st["status"] == "error":
            errors.append(f"{stage} failed: {st['error']}")
    if not item.get("artist") or not item.get("title"):
        errors.append("artist or title missing")
    if item.get("format") not in FORMATS:
        errors.append(f"unknown format {item.get('format_display')!r}")
    if not p.get("sell"):
        errors.append("no sell price")
    elif p["sell"] <= p.get("cost", 0):
        errors.append(f"sell {p['sell']:.2f} is not above cost {p.get('cost', 0):.2f}")
    if not s.get("handle"):
        errors.append("no URL handle")
    elif s["handle"] in handles_seen:
        errors.append(f"handle {s['handle']} used twice")
    if s.get("title") and len(s["title"]) > config.SEO_TITLE_MAX:
        errors.append(f"SEO title over {config.SEO_TITLE_MAX} characters")
    if s.get("description") and len(s["description"]) > config.SEO_DESCRIPTION_MAX:
        errors.append(f"SEO description over {config.SEO_DESCRIPTION_MAX} characters")
    if item.get("origin") and item["origin"] not in config.ORIGINS:
        errors.append(f"origin {item['origin']!r} is not in the ORIGINS list")
    unknown = [g for g in item.get("genres") or [] if g not in taxonomy().by_handle]
    if unknown:
        errors.append(f"unknown genre handles {unknown}")
    if not (item.get("description") or {}).get("paragraphs"):
        errors.append("no description")
    shop_handle, why = shopindex.get().match({"barcode": item.get("barcode"), "catno": item.get("catno"),
                                              "artist": item.get("artist"), "title": item.get("title")})
    if shop_handle:
        msg = f"already in the shop as {shop_handle} ({why})"
        (warnings if why == "artist + title" else errors).append(msg + ("; skip or remove it" if why != "artist + title" else ""))
    if not c.get("url"):
        warnings.append("no cover")
    elif not (c.get("check") or {}).get("ok"):
        errors.append(f"cover is not publicly reachable ({(c.get('check') or {}).get('note', 'not checked')})")
    if not (item.get("match") or {}).get("high") and not item.get("reviewed"):
        warnings.append("low-confidence Discogs match, not marked reviewed")
    if item.get("format_guessed") and not item.get("reviewed"):
        warnings.append(f"format guessed from {item['source']['format_raw']!r}")
    if not item.get("genres"):
        warnings.append("no genre")
    if not re.fullmatch(r"\d{8,14}", item.get("barcode") or ""):
        warnings.append("no valid barcode")
    warnings += [f"description {w}" for w in (item.get("description") or {}).get("warnings") or []]
    return errors, warnings


def summary(batch):
    items = active(batch)
    seen, per_item = set(), {}
    for i in items:
        e, w = validate_item(i, seen)
        if (i.get("seo") or {}).get("handle"):
            seen.add(i["seo"]["handle"])
        per_item[i["key"]] = {"errors": e, "warnings": w, "name": f"{i['artist']} - {i['title']}"}
    tax = taxonomy()
    by_genre = collections.Counter()
    for i in items:
        top = [g for g in i.get("genres") or [] if not tax.parent(g)] or ["(none)"]
        for g in top:
            by_genre[tax.label(g) if g != "(none)" else g] += 1
    sells = sorted(i["price"]["sell"] for i in items if i.get("price"))
    return {
        "items": len(items),
        "skipped": len(batch["items"]) - len(items),
        "by_genre": dict(by_genre.most_common()),
        "by_format": dict(collections.Counter(i.get("format") or "?" for i in items)),
        "by_origin": dict(collections.Counter(i.get("origin") or "(none)" for i in items)),
        "price": {"min": sells[0] if sells else None, "max": sells[-1] if sells else None,
                  "median": sells[len(sells) // 2] if sells else None,
                  "total_sell": round(sum(sells), 2),
                  "total_cost": round(sum(i["price"]["cost"] for i in items if i.get("price")), 2)},
        "missing_covers": [per_item[k]["name"] for k, v in per_item.items() if "no cover" in v["warnings"]],
        "not_public_covers": [v["name"] for v in per_item.values() if any(e.startswith("cover is not") for e in v["errors"])],
        "low_match": [v["name"] for v in per_item.values() if any(w.startswith("low-confidence") for w in v["warnings"])],
        "errors": {k: v for k, v in per_item.items() if v["errors"]},
        "warnings": {k: v for k, v in per_item.items() if v["warnings"]},
        "ok_to_export": not any(v["errors"] for v in per_item.values()) and bool(items),
    }


def row(item):
    p, s, c = item["price"], item["seo"], item["cover"]
    tags = [t.format(format_tag=item.get("format_tag") or "") for t in (config.TAGS_CD if item["format"] == "CD" else config.TAGS)]
    name = f"{item['artist']} - {item['title']}"
    r = {
        "Handle": s["handle"], "Title": name, "Body (HTML)": describe.body_html(item), "Vendor": config.VENDOR,
        "Product Category": config.PRODUCT_CATEGORY, "Type": "", "Tags": ", ".join(t for t in tags if t),
        "Published": config.PUBLISHED, "Option1 Name": "Title", "Option1 Value": "Default Title",
        "Variant SKU": f"{config.SKU_PREFIX}{item['catno']}".upper(), "Variant Grams": "0",
        "Variant Inventory Tracker": "shopify", "Variant Inventory Qty": "0", "Variant Inventory Policy": "continue",
        "Variant Fulfillment Service": "manual", "Variant Price": f"{p['sell']:.2f}",
        "Variant Requires Shipping": "true", "Variant Taxable": "true", "Variant Barcodes": item.get("barcode") or "",
        "Image Src": c.get("url") or "", "Image Position": "1" if c.get("url") else "",
        "Image Alt Text": f"{name} cover" if c.get("url") else "",
        "Cost per item": f"{p['cost']:.2f}", "SEO Title": s["title"], "SEO Description": s["description"],
        "Condition (product.metafields.custom.condition)": config.CONDITION,
        "Format (product.metafields.custom.format)": item["format"],
        "Item Count (product.metafields.custom.item_count)": str(item.get("item_count") or 1),
        "Label (product.metafields.custom.label)": item.get("label") or "",
        "Origin (product.metafields.custom.origin)": item.get("origin") or "",
        "Availability (product.metafields.custom.pattern_availability)": config.AVAILABILITY,
        GENRE_HEADER: "; ".join(item.get("genres") or []),
        "Status": config.STATUS,
    }
    return r


def write_csv(path, rows):
    cols = COLUMNS
    os.makedirs(os.path.dirname(path), exist_ok=True)
    # utf-8-sig: BOM so Excel opens it, like the other supplier scripts. csv quotes "12""" and newlines.
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols, quoting=csv.QUOTE_MINIMAL, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


# ----------------------------------------------------------------------------- GENRE TEST (one throwaway draft)
# Shopify's CSV docs: list.metaobject_reference takes GIDs or metaobject handles, separated by "; ".
GENRE_TEST_HANDLE = "zz-popstock-genre-test"
GENRE_TEST_GENRES = ["jazz", "jazz-spiritual", "jazz-modern"]


def genre_test():
    """Write out/genre-test-shopify.csv: ONE draft product with custom.pattern_genre set by handle."""
    tax = taxonomy()
    bad = [g for g in GENRE_TEST_GENRES if g not in tax.by_handle]
    if bad:
        raise ValueError(f"Genre test handles not in genres.json: {bad}")
    r = {c: "" for c in COLUMNS}
    r.update({
        "Handle": GENRE_TEST_HANDLE, "Title": "ZZ TEST - genre import (delete me)",
        "Body (HTML)": "<p>Test product for the CSV genre import. Safe to delete.</p>",
        "Vendor": config.VENDOR, "Product Category": config.PRODUCT_CATEGORY, "Tags": "genre-test",
        "Published": "false", "Option1 Name": "Title", "Option1 Value": "Default Title",
        "Variant SKU": "ZZ-GENRE-TEST", "Variant Grams": "0", "Variant Inventory Tracker": "shopify",
        "Variant Inventory Qty": "0", "Variant Inventory Policy": "deny", "Variant Fulfillment Service": "manual",
        "Variant Price": "99.00", "Variant Requires Shipping": "true", "Variant Taxable": "true",
        "Format (product.metafields.custom.format)": "LP", "Item Count (product.metafields.custom.item_count)": "1",
        "Status": "draft",
        GENRE_HEADER: "; ".join(GENRE_TEST_GENRES),
    })
    path = os.path.join(config.OUT_DIR, "genre-test-shopify.csv")
    os.makedirs(config.OUT_DIR, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, quoting=csv.QUOTE_MINIMAL, lineterminator="\n")
        w.writeheader()
        w.writerow(r)
    return {"csv": path, "handle": GENRE_TEST_HANDLE, "genres": [tax.label(g) for g in GENRE_TEST_GENRES],
            "value": r[GENRE_HEADER]}


CHECKLIST = """# After importing {batch} ({n} products)

1. **Import** `out/{csv}` in Products → Import. Leave **"Overwrite products with matching handles" unticked**:
   this batch is new listings only, and nothing existing should change. Check the import email for skipped rows.
2. **Spot-check 2–3 products**: price {price_range}, barcode, cover, availability = order_in, Pattern genre filled in,
   inventory tracked, quantity 0, "Continue selling when out of stock" on.
3. **Sales channels**: select the new products (filter Vendor = {vendor}, Status = Draft) → More actions →
   **Include in sales channels → Online Store**. Do **not** add the **Shop** channel; if it was added automatically,
   use **Exclude from sales channels → Shop**.
4. **Shipping**: order-in items must not be sold to addresses outside **Portugal and Spain** until the order-in
   shipping profile exists. Keep these products in **draft** until then. When it exists, Settings → Shipping and delivery →
   the order-in profile → Add products → these {n} products, with rates for PT/ES only.
5. **Activate**: once 3–5 are done, set the products to Active.
{extra}"""


def export(batch_id, dry_run=False):
    batch = store.get(batch_id)
    s = summary(batch)
    if dry_run:
        return {"summary": s, "written": []}
    if not s["ok_to_export"]:
        raise RuntimeError(f"Fix {len(s['errors'])} product(s) with errors before exporting (see the dry-run summary)")
    p = paths(batch_id)
    items = active(batch)
    write_csv(p["csv"], [row(i) for i in items])
    extra = []
    if s["warnings"]:
        extra.append(f"\nWarnings at export ({len(s['warnings'])} products): " + "; ".join(
            f"{v['name']}: {', '.join(v['warnings'])}" for v in list(s["warnings"].values())[:15]))
    pr = s["price"]
    with open(p["checklist"], "w", encoding="utf-8") as f:
        f.write(CHECKLIST.format(batch=batch_id, n=len(items), csv=os.path.basename(p["csv"]),
                                 vendor=config.VENDOR,
                                 price_range=f"{pr['min']:.2f}–{pr['max']:.2f}" if pr["min"] is not None else "",
                                 extra="".join(extra)))
    with store.LOCK:
        batch.setdefault("exported", []).append({"at": store.now(), "csv": p["csv"], "count": len(items)})
        store.save(batch)
    return {"summary": s, "written": [p["csv"], p["checklist"]]}
