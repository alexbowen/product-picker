"""Product descriptions with the Anthropic API (official SDK).

First line is built here, not by the model: "label · cat no · format · year". The model writes the
factual paragraphs and the meta description from the Discogs data only. A tracklist is appended
only when the release's checkbox is ticked.
"""
import html
import json

from . import config

SYSTEM = (
    "You write short product descriptions for Pattern Records, an independent record shop in Lisbon. "
    "Write in plain British English, in your own words: never copy sentences from the source notes. "
    "Use only facts present in the data you are given; if something isn't there, leave it out rather than guess. "
    "No hype, no superlatives, no calls to action, no emoji."
)

INSTRUCTIONS = """Write the description for this release.

Rules:
- 1 to 3 short paragraphs, 25-90 words in total. Facts only: what it is (album, compilation, reissue, live recording...), when and where it was recorded or first released, who plays on it and on what (from the credits), and anything notable in the notes.
- Do NOT start with or repeat "{artist} - {title}" or "{artist} – {title}". You may name the artist once in a sentence.
- Do not list the tracks. Do not mention the price, stock, shipping or the shop.
- If the data is thin, one sentence is fine.
- seo_description: one sentence, 120-150 characters, natural language, mentioning the artist, the title and the format.

Data (JSON):
{data}"""

SCHEMA = {
    "type": "object",
    "properties": {
        "paragraphs": {"type": "array", "items": {"type": "string"}},
        "seo_description": {"type": "string"},
    },
    "required": ["paragraphs", "seo_description"],
    "additionalProperties": False,
}

_client = None


def client():
    global _client
    if _client is None:
        try:
            import anthropic
        except ImportError as e:
            raise RuntimeError("The anthropic package is not installed. Run: npm run setup") from e
        _client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY (or an `ant auth login` profile)
    return _client


def year_text(rel):
    y, my = (rel or {}).get("year"), (rel or {}).get("master_year")
    if y and my and my < y:
        return f"{y} reissue (originally {my})"
    return str(y or my or "")


def first_line(item):
    rel = item.get("release") or {}
    parts = [item.get("label"), item.get("catno"), item.get("format_display"), year_text(rel)]
    return " · ".join(p for p in parts if p)


def facts(item):
    rel = item.get("release") or {}
    return {
        "artist": item["artist"], "title": item["title"], "label": item.get("label"), "catno": item.get("catno"),
        "format": item.get("format_display"), "year": rel.get("year"), "first_released": rel.get("master_year"),
        "country_of_this_pressing": rel.get("country"), "discogs_genres": rel.get("genres"),
        "discogs_styles": rel.get("styles"),
        "discogs_formats": [f"{f.get('qty') or ''}x{f.get('name')} {', '.join(f.get('descriptions') or [])} {f.get('text') or ''}".strip()
                            for f in rel.get("formats") or []],
        "credits": [f"{c['role']}: {c['name']}" for c in rel.get("credits") or []],
        "notes": rel.get("notes") or "",
        "track_titles_for_context_only": [t["title"] for t in rel.get("tracklist") or []][:30],
    }


def generate(item):
    """-> dict(first_line, paragraphs, seo_description, model, warnings)."""
    import anthropic

    prompt = INSTRUCTIONS.format(artist=item["artist"], title=item["title"],
                                 data=json.dumps(facts(item), ensure_ascii=False, indent=1))
    try:
        resp = client().beta.messages.create(
            model=config.DESCRIPTION_MODEL,
            max_tokens=16000,
            system=SYSTEM,
            messages=[{"role": "user", "content": prompt}],
            output_config={"effort": config.DESCRIPTION_EFFORT, "format": {"type": "json_schema", "schema": SCHEMA}},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",  # on a policy decline the API retries on a fallback model in the same call
        )
    except anthropic.AuthenticationError as e:
        raise RuntimeError("Anthropic API key rejected: set ANTHROPIC_API_KEY in product-picker/.env") from e
    except anthropic.RateLimitError as e:
        raise RuntimeError("Anthropic rate limit: wait a minute and run the description stage again") from e
    except anthropic.APIStatusError as e:
        raise RuntimeError(f"Anthropic API error {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise RuntimeError("Could not reach the Anthropic API (network)") from e

    if resp.stop_reason == "refusal":
        raise RuntimeError("The model declined to write this description; write it by hand in review")
    if resp.stop_reason == "max_tokens":
        raise RuntimeError("Description was cut off (max_tokens); regenerate it")
    text = next((b.text for b in resp.content if b.type == "text"), "")
    out = json.loads(text)
    paragraphs = [p.strip() for p in out.get("paragraphs") or [] if p.strip()]
    warnings = []
    joined = " ".join(paragraphs).lower()
    for sep in (" - ", " – "):
        if f"{item['artist']}{sep}{item['title']}".lower() in joined:
            warnings.append('repeats "Artist - Title"')
    if not paragraphs:
        warnings.append("empty description")
    return {"first_line": first_line(item), "paragraphs": paragraphs,
            "seo_description": (out.get("seo_description") or "").strip(),
            "model": resp.model, "warnings": warnings}


def body_html(item):
    d = item.get("description") or {}
    e = html.escape
    parts = [f"<p>{e(d.get('first_line') or first_line(item))}</p>"]
    parts += [f"<p>{e(p)}</p>" for p in d.get("paragraphs") or []]
    if item.get("include_tracklist"):
        tracks = (item.get("release") or {}).get("tracklist") or []
        if tracks:
            lines = "<br>".join(e(f"{t['position']} {t['title']}".strip()) for t in tracks)
            parts.append(f"<p><strong>Tracklist</strong><br>{lines}</p>")
    return "".join(parts)
