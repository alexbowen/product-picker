"""Which catalogue titles are already in the shop, from a Shopify products export (no API).

Matches on barcode, SKU (PS-<catno>), catalogue number, or artist + title. The export is parsed
with cover_finder.parse_product, the same reader the cover finder uses.
"""
import collections
import csv
import os
import re

from . import config
from .util import coverfinder, newest, norm_key, norm_text


class ShopIndex:
    def __init__(self, path=None):
        self.path = path
        self.barcodes, self.skus, self.catnos, self.names, self.handles = {}, {}, {}, {}, set()
        self.labels = collections.Counter()      # normalised label -> products (custom.label column)
        self.count = 0
        if path:
            self._load(path)

    def _load(self, path):
        with open(path, newline="", encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        first = {}
        for r in rows:
            h = (r.get("Handle") or "").strip()
            if not h:
                continue
            self.handles.add(h)
            if (r.get("Title") or "").strip() and h not in first:
                first[h] = r
            for col in ("Variant Barcodes", "Variant Barcode"):
                for b in re.split(r"[,;\s]+", r.get(col) or ""):
                    b = re.sub(r"\D", "", b)
                    if 8 <= len(b) <= 14:
                        self.barcodes[b.lstrip("0")] = h
            sku = (r.get("Variant SKU") or "").strip().upper()
            if sku:
                self.skus[sku] = h
        from .labels import norm as label_norm
        label_col = next((c for c in (rows[0].keys() if rows else []) if c and c.endswith("custom.label)")), None)
        for h, r in first.items():
            if label_col and (r.get(label_col) or "").strip():
                self.labels[label_norm(r[label_col])] += 1
            p = coverfinder().parse_product(r)
            if p.get("catno"):
                self.catnos[norm_key(p["catno"])] = h
            if p.get("artist") and p.get("release"):
                self.names[f"{norm_text(p['artist'])}|{norm_text(p['release'])}"] = h
        self.count = len(first)

    def match(self, item):
        """-> (handle, reason) or (None, None)."""
        b = (item.get("barcode") or "").lstrip("0")
        if b and b in self.barcodes:
            return self.barcodes[b], "barcode"
        catno = item.get("catno") or ""
        sku = f"{config.SKU_PREFIX}{catno}".upper()
        if catno and sku in self.skus:
            return self.skus[sku], "SKU"
        k = norm_key(catno)
        if len(k) >= 4 and k in self.catnos:
            return self.catnos[k], "cat no"
        n = f"{norm_text(item.get('artist'))}|{norm_text(item.get('title'))}"
        if n != "|" and n in self.names:
            return self.names[n], "artist + title"
        return None, None


_index = None


def export_path():
    return newest(config.PRODUCTS_EXPORT_GLOBS)


def get(refresh=False):
    global _index
    path = export_path()
    if refresh or _index is None or _index.path != path or (path and _index.mtime != os.path.getmtime(path)):
        _index = ShopIndex(path)
        _index.mtime = os.path.getmtime(path) if path else None
    return _index
