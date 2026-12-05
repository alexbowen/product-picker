"""Read the Pop Stock catalogue (.xlsx, no header row) with the standard library, cached per file."""
import hashlib
import os
import re
import xml.etree.ElementTree as ET
import zipfile
from decimal import Decimal, ROUND_HALF_UP

from . import config, formats
from .util import newest, orderin, read_json, write_json

_M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_CACHE_VERSION = 3


def catalogue_path():
    return newest(config.CATALOGUE_GLOBS)


def _shared_strings(z):
    if "xl/sharedStrings.xml" not in z.namelist():
        return []
    root = ET.fromstring(z.read("xl/sharedStrings.xml"))
    return ["".join(t.text or "" for t in si.iter(_M + "t")) for si in root.findall(_M + "si")]


def _first_sheet(z):
    sheets = sorted(n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
    if not sheets:
        raise RuntimeError("No worksheet in the catalogue file")
    return sheets[0]


def _rows(path):
    with zipfile.ZipFile(path) as z:
        ss = _shared_strings(z)
        with z.open(_first_sheet(z)) as f:
            for _, el in ET.iterparse(f):
                if el.tag != _M + "row":
                    continue
                row = {}
                for c in el.findall(_M + "c"):
                    col = re.match(r"[A-Z]+", c.get("r", "")).group()
                    t = c.get("t")
                    if t == "inlineStr":
                        v = "".join(x.text or "" for x in c.iter(_M + "t"))
                    else:
                        ve = c.find(_M + "v")
                        v = "" if ve is None else (ss[int(ve.text)] if t == "s" else (ve.text or ""))
                    row[col] = v
                yield int(el.get("r", "0")), row
                el.clear()


def _money(s):
    try:
        return float(Decimal(str(float(s))).quantize(Decimal("0.01"), ROUND_HALF_UP))  # "4.3899999999999997" -> 4.39
    except (TypeError, ValueError):
        return None


def fix_name(s):
    """Pop Stock truncates names at 30 characters and puts 'THE' last: 'LYMAN WOODARD ORGANIZATION, TH'."""
    s = (s or "").strip()
    m = re.match(r"^(.*?),\s*(THE|TH|T)$", s, flags=re.I)
    if m:
        s = f"THE {m.group(1)}"
    return s


def display_artist(raw):
    a = orderin().smart_title(fix_name(raw))
    if a.lower() in ("varios", "various artists", "v/a", "va", "various"):
        a = "Various"
    return a


def _key(catno, barcode, rownum):
    base = f"{(catno or '').strip().upper()}|{re.sub(r'[^0-9]', '', barcode or '')}"
    return hashlib.sha1(base.encode()).hexdigest()[:12] if base != "|" else f"row{rownum}"


def parse(path):
    cols = config.CATALOGUE_COLUMNS
    items, seen = [], {}
    for rownum, row in _rows(path):
        r = {field: (row.get(col) or "").strip() for col, field in cols.items()}
        if not (r["artist"] or r["title"]):
            continue
        if rownum == 1 and not re.search(r"\d", r.get("list_price", "")):
            continue  # a header row, if Pop Stock ever adds one
        fmt = formats.parse(r["format"])
        key = _key(r["catno"], r["barcode"], rownum)
        if key in seen:                       # the same release listed twice: keep both, distinct keys
            seen[key] += 1
            key = f"{key}-{seen[key]}"
        else:
            seen[key] = 1
        items.append({
            "key": key,
            "row": rownum,
            "artist_raw": r["artist"],
            "title_raw": r["title"],
            "artist": display_artist(r["artist"]),
            "title": orderin().smart_title(r["title"]),
            "catno": r["catno"],
            "label": orderin().smart_title(r["label"]),
            "barcode": re.sub(r"[^0-9]", "", r["barcode"]),
            "format_raw": r["format"],
            "category": fmt["category"],
            "format": fmt["format"],
            "list_price": _money(r["list_price"]),
            "price_code": r["price_code"],
            "qty": r["qty"],
        })
    return items


def load():
    """-> (path, items). Parsed once per file version and cached as JSON."""
    path = catalogue_path()
    if not path:
        raise RuntimeError("No Pop Stock catalogue found. Set CATALOGUE_GLOBS in picker/config.py.")
    st = os.stat(path)
    cache_file = os.path.join(config.DATA_DIR, "catalogue-cache.json")
    sig = [os.path.basename(path), st.st_size, int(st.st_mtime), _CACHE_VERSION]
    cached = read_json(cache_file)
    if cached and cached.get("sig") == sig:
        return path, cached["items"]
    items = parse(path)
    write_json(cache_file, {"sig": sig, "items": items})
    return path, items
