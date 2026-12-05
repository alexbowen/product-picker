"""Pop Stock format strings -> category (vinyl / cd / other), the custom.format value and the item count.

The vinyl logic is orderin_lister.format_info (imported); this module adds what it doesn't cover:
CDs, a bare "EP", disc counts ("2LP" -> format LP, item count 2; "3 x 12"; "LP+7"), and bundles
("LP+CD", "BOOK+7"), where the first vinyl part decides the format.
"""
import re

from .util import orderin

CANONICAL = ('LP', '12" Single', '10" Single', '7" Single', 'CD')
TAG = {'LP': 'lp', '12" Single': '12-single', '10" Single': '10-single', '7" Single': '7-single', 'CD': 'cd'}
_SIZE = {'12': '12" Single', '10': '10" Single', '7': '7" Single'}
_SHORT = {'12" Single': '12"', '10" Single': '10"', '7" Single': '7"'}

_NOT_MUSIC_CARRIER = re.compile(r"CASSETTE|^\s*MC\b|^\s*CS\b|^\s*DVD|BLU-?RAY|MAGAZINE|ACTION FIGURE|^\s*BOOK\s*$|SPECIALTY")
_VINYL = re.compile(r"LP|EP\b|\bEP|VINYL|PICTURE|PIC\b|INDIE|RSD|\b(7|10|12)\b|(7|10|12)\s*(\"|”|’’|''|IN)|^\s*45\b|180G|\d\s*X\s*(7|10|12)")
_CD = re.compile(r"\bCDS?\b|^\s*\d*\s*CD|CDEP|CDDVD|CDBOOK|CDBOX|CDX\b|DIGIPACK")


def _normalise(raw):
    f = (raw or "").upper().strip()
    f = re.sub(r"(\d*LP|EP)(CD|DVD|BOOK)", r"\1+\2", f)   # LPCD -> LP+CD, LPBOOK -> LP+BOOK
    return f


def _parts(f):
    return [p.strip() for p in f.split("+") if p.strip()]


def category(raw):
    f = _normalise(raw)
    if not f:
        return "other"
    first = _parts(f)[0] if _parts(f) else f
    if _CD.search(first):
        return "cd"
    if any(_VINYL.search(p) and not _NOT_MUSIC_CARRIER.search(p) for p in _parts(f)):
        return "vinyl"
    return "other"


def _vinyl_part(p):
    """One vinyl part -> (format, count, guessed)."""
    m = re.search(r"(\d+)\s*X\s*(12|10|7)\b", p)            # "3 x 12", "6X10", "BOXSET 8 X 7"
    if m:
        return _SIZE[m.group(2)], int(m.group(1)), False
    if re.match(r"^(LP\s+)?EP\b|^MLP\b|^EPLP\b|^RSD 12 EP", p) and not re.search(r"\b(7|10)\b|(7|10)\"", p):
        return '12" Single', 1, p in ("EP", "LP EP")            # a bare EP is assumed to be a 12"
    if re.search(r"10\"\s*LP|LP\s+10\b|RSD 10\b|^EP 10|^10\s*EP", p):
        return '10" Single', 1, False
    if re.fullmatch(r"(7|10|12)(\s*(\"|”|’’|''))?", p):
        return _SIZE[re.match(r"\d+", p).group()], 1, False
    fmt_mf, n, _tag = orderin().format_info(p)                 # the existing lister's rules
    fmt = "LP" if fmt_mf.endswith("LP") else fmt_mf            # "2LP" -> LP (item count 2)
    guessed = fmt == "LP" and "LP" not in p                    # "PICTURE DISC", "INDIES. GOLD VINYL": assumed LP
    return fmt, n, guessed


def parse(raw):
    """-> dict(category, format, item_count, tag, guessed, display). format is one of CANONICAL (or '')."""
    f = _normalise(raw)
    cat = category(raw)
    parts = _parts(f) or [f]
    if cat == "cd":
        m = re.match(r"^\s*(\d+)\s*CD", parts[0])
        n = int(m.group(1)) if m else 1
        return {"category": cat, "format": "CD", "item_count": n, "tag": "cd", "guessed": False,
                "display": _display_bundle(f"{n}CD" if n > 1 else "CD", parts[1:])}
    if cat != "vinyl":
        return {"category": cat, "format": "", "item_count": 1, "tag": "", "guessed": True, "display": raw or ""}

    vinyl = [i for i, p in enumerate(parts) if _VINYL.search(p) and not _CD.search(p)]
    main = vinyl[0] if vinyl else 0
    fmt, n, guessed = _vinyl_part(parts[main])
    extras = [p for i, p in enumerate(parts) if i != main]
    for p in extras:                                           # LP+7" -> 2 records
        if p == "EP" or re.match(r"^(7|10|12)(\s|\"|”|’’|$)", p) or re.match(r"^\d*LP\b", p):
            m = re.match(r"^(\d+)", p)
            n += int(m.group(1)) if m and "LP" in p else 1

    m = re.match(r"^(\d+)\s*X?\s*(LP|12|10|7)", parts[main])
    base = int(m.group(1)) if m else (n if not extras else 1)
    if fmt == "LP":
        size = f"{base}LP" if base > 1 else "LP"
    else:
        size = f"{base}x{_SHORT[fmt]}" if base > 1 else _SHORT[fmt]
    variant = describe_variant(parts[main])
    head = f"{size}, {variant}" if variant else size
    return {"category": cat, "format": fmt, "item_count": n, "tag": TAG[fmt], "guessed": guessed,
            "display": _display_bundle(head, parts[main + 1:], before=parts[:main])}


def _pretty_part(p):
    p = p.strip()
    if re.fullmatch(r"\d*\s*(LP|CD|EP|DVD)", p):
        return p.replace(" ", "")
    m = re.match(r"^(7|10|12)\s*(\"|”|’’)?\s*(.*)$", p)
    if m:
        return (m.group(1) + '"' + (" " + m.group(3).lower() if m.group(3) else "")).strip()
    return p.lower()


def _display_bundle(head, extras, before=()):
    items = [_pretty_part(p) for p in before] + [head] + [_pretty_part(p) for p in extras]
    return " + ".join(items)


_NOISE = re.compile(
    r"\b(\d*\s*X?\s*(LP|EP|MLP|EPLP|12|10|7)|SINGLE|INDIES?|IND|LTD|LIMITED|LIMITADO|EDITION|EDIT|VINYL|VYNIL|VINY|VIN|"
    r"RSD|COLOU?R(ED)?|DLX|DELUXE|BOXSET|BOX SET|\d{4})\b|[\"”’'.()]|\b\d+\b"
)


def describe_variant(part):
    """'LP INDIES TRANS RED' -> 'trans red vinyl'; '2LP 180G' -> '180g vinyl'. '' when nothing is left."""
    rest = _NOISE.sub(" ", part.upper())
    rest = re.sub(r"\s+", " ", rest).strip(" -,/&")
    if len(rest) < 3:
        return ""
    rest = rest.lower()
    return rest if rest.endswith(("vinyl", "disc", "book", "multi")) else f"{rest} vinyl"
