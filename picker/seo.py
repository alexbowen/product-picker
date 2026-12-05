"""SEO title, meta description and URL handle, kept inside Shopify's limits."""
import re

from . import config
from .util import orderin

SHORT_FORMAT = {'LP': 'LP', '12" Single': '12"', '10" Single': '10"', '7" Single': '7"', 'CD': 'CD'}


def short_format(fmt, item_count=1):
    s = SHORT_FORMAT.get(fmt, fmt or "")
    if fmt == "LP" and item_count and item_count > 1:
        return f"{item_count}LP"
    return s


def trim(text, limit):
    """Cut at a word boundary and add an ellipsis only when needed."""
    text = re.sub(r"\s+", " ", (text or "")).strip()
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    if " " in cut:
        cut = cut[: cut.rfind(" ")]
    return cut.rstrip(" ,;:-–·") + "…"


def title_tag(artist, title, fmt, item_count=1):
    """'Artist - Title (LP) | Pattern Records' (max 70).

    To fit, drops in this order: the format, the store name, then shortens the title.
    """
    suffix = f" | {config.STORE_NAME}"
    name = f"{artist} - {title}"
    fmt_part = f" ({short_format(fmt, item_count)})" if fmt else ""
    for candidate in (name + fmt_part + suffix, name + suffix, name + fmt_part, name):
        if len(candidate) <= config.SEO_TITLE_MAX:
            return candidate
    return trim(name, config.SEO_TITLE_MAX)


def meta_description(text, fallback):
    text = (text or "").strip() or fallback
    return trim(text, config.SEO_DESCRIPTION_MAX)


def fallback_description(artist, title, fmt_display, label, year):
    bits = [f"{artist} – {title}", f"{fmt_display}" if fmt_display else "", f"on {label}" if label else "", str(year or "")]
    core = ", ".join(b for b in bits[:2] if b)
    tail = " ".join(b for b in bits[2:] if b)
    return f"{core}{(' ' + tail) if tail else ''}. New vinyl, order in at {config.STORE_NAME} Lisbon."


def handle(artist, title, catno, taken=()):
    """artist-title-catno, unique against `taken` (handles already in the shop or the batch)."""
    base = orderin().slug(f"{artist} {title} {catno}")
    h, n = base, 2
    while h in taken:
        h = f"{base}-{n}"
        n += 1
    return h
