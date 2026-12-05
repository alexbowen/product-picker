"""product-picker configuration: the one place to change paths, prices, origins and mappings.

API keys are never stored here: they are read from environment variables (or product-picker/.env).
"""
import os

HOME = os.path.expanduser("~")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # product-picker/

# ----------------------------------------------------------------------------- paths
# The Pop Stock catalogue: the newest file matching any of these patterns is used.
# A fresh download in ~/Downloads wins; the copy in data/ is the fallback.
# ("*Popstock*" rather than "Catálogo Popstock": macOS may store the accent decomposed.)
CATALOGUE_GLOBS = [
    os.path.join(HOME, "Downloads", "*Popstock*Stock Activo*.xlsx"),
    os.path.join(ROOT, "data", "popstock.xlsx"),
]
# The catalogue has no header row. Column letter -> field.
CATALOGUE_COLUMNS = {
    "A": "artist", "B": "title", "C": "catno", "D": "format",
    "E": "price_code", "F": "list_price", "G": "barcode", "H": "label", "I": "qty",
}

# Shopify products exports (Products > Export > All products > CSV for Excel). Newest file wins.
# The "Refresh" button in the app re-reads it. Used to hide titles that are already in the shop.
PRODUCTS_EXPORT_GLOBS = [
    os.path.join(HOME, "Downloads", "products_export*.csv"),
    os.path.join(HOME, "Projects", "shopify-images", "products_export*.csv"),
]

# Existing tools that are imported, not copied.
SHOPIFY_IMAGES_DIR = os.path.join(HOME, "Projects", "shopify-images")  # orderin_lister.py, cover_finder.py
GENRES_JSON = os.path.join(ROOT, "genres.json")

OUT_DIR = os.path.join(ROOT, "out")                      # exports: out/<batch>-shopify.csv ...
DATA_DIR = os.path.join(ROOT, "data")                    # batches, caches, uploads (resumable state)
# Starred labels and label merges for the picker (gitignored). Seeded from the old Pop Stock picker.
STARRED_LABELS_FILE = os.path.join(DATA_DIR, "starred-labels.json")

# Files with KEY=value lines read at start-up (values already in the environment win).
ENV_FILES = [os.path.join(ROOT, ".env")]

# ----------------------------------------------------------------------------- API keys (env var names)
DISCOGS_TOKEN_ENV = "DISCOGS_TOKEN"         # https://www.discogs.com/settings/developers -> Generate token
ANTHROPIC_API_KEY_ENV = "ANTHROPIC_API_KEY"  # read by the anthropic SDK itself

# ----------------------------------------------------------------------------- server
HOST = "127.0.0.1"
PORT = 5077

# ----------------------------------------------------------------------------- batches
BATCH_SOFT_LIMIT = 100   # the picker warns above this

# ----------------------------------------------------------------------------- pricing
DISCOUNT = 0.15          # cost = list price x (1 - DISCOUNT)
# Sell multiplier by COST (euros). Between two breakpoints the multiplier eases linearly;
# below the first / above the last it stays flat.
PRICE_BREAKPOINTS = [
    (15.00, 1.80),
    (30.00, 1.65),
    (50.00, 1.50),
]
roundUpToWholeEuro = True  # always round the sell price UP to the next whole euro (24.00 stays, 24.01 -> 25.00)
# No VAT is added: ES -> PT is intra-EU between VAT-registered businesses.

# ----------------------------------------------------------------------------- matching
DISCOGS_HIGH_CONFIDENCE = 80   # score (0-100) at/above which a cat no / barcode match is trusted without review
MIN_CANDIDATE_SCORE = 30       # below this a Discogs search hit is ignored

# ----------------------------------------------------------------------------- listing fields
VENDOR = "Pop Stock"
SKU_PREFIX = "PS-"                       # SKU = PS-<CATNO>, same as orderin_lister.py
PRODUCT_CATEGORY = "Media > Music & Sound Recordings > Vinyl"
CONDITION = "New"
AVAILABILITY = "order_in"
PUBLISHED = "false"                      # as in the other supplier scripts; add the Online Store channel after import
STATUS = "draft"
# Tags per product. {format_tag} is lp / 12-single / 10-single / 7-single / cd. No supplier tags.
TAGS = ["vinyl", "new", "{format_tag}"]
TAGS_CD = ["cd", "new"]

STORE_NAME = "Pattern Records"
SEO_TITLE_MAX = 70
SEO_DESCRIPTION_MAX = 155
SEO_DESCRIPTION_TARGET = 150


# ----------------------------------------------------------------------------- descriptions (Anthropic API)
DESCRIPTION_MODEL = "claude-opus-5-5"
DESCRIPTION_EFFORT = "medium"
INCLUDE_TRACKLIST_DEFAULT = False

# ----------------------------------------------------------------------------- origin
# Controlled list for custom.origin. Plain place names ("Africa", not "African").
ORIGINS = [
    "Africa", "Brazil", "Portugal", "Cape Verde", "Angola", "Cuba", "Jamaica", "Caribbean",
    "Latin America", "Japan", "India", "Middle East", "Turkey", "France", "Italy", "Spain",
]
# Discogs style / genre (case-insensitive) -> origin suggestion. Only values in ORIGINS are used.
ORIGIN_HINTS = {
    "afrobeat": "Africa", "highlife": "Africa", "afro-cuban": "Cuba", "juju": "Africa", "soukous": "Africa",
    "mbalax": "Africa", "makossa": "Africa", "zouk": "Caribbean", "african": "Africa", "ethio-jazz": "Africa",
    "mpb": "Brazil", "samba": "Brazil", "bossa nova": "Brazil", "baião": "Brazil", "forró": "Brazil",
    "tropicália": "Brazil", "batucada": "Brazil", "fado": "Portugal", "kizomba": "Angola", "semba": "Angola",
    "funaná": "Cape Verde", "morna": "Cape Verde", "coladeira": "Cape Verde",
    "son": "Cuba", "guaracha": "Cuba", "rumba": "Cuba", "descarga": "Cuba", "bolero": "Latin America",
    "cumbia": "Latin America", "salsa": "Latin America", "latin": "Latin America",
    "reggae": "Jamaica", "roots reggae": "Jamaica", "rocksteady": "Jamaica", "ska": "Jamaica",
    "dancehall": "Jamaica", "lovers rock": "Jamaica", "calypso": "Caribbean", "soca": "Caribbean",
    "city pop": "Japan", "j-pop": "Japan", "enka": "Japan", "hindustani": "India", "bollywood": "India",
    "anatolian rock": "Turkey", "chanson": "France", "italo-disco": "Italy", "flamenco": "Spain",
}

# ----------------------------------------------------------------------------- genre mapping
# Discogs genre or style (case-insensitive) -> Pattern genre handle(s) from genres.json.
# Anything not listed is matched against the genres.json labels and mapping keys automatically
# (exact, then ignoring case/punctuation, "&" = "and"). Use [] to ignore a Discogs value.
DISCOGS_GENRE_MAP = {
    "electronic": [], "pop": [], "non-music": [], "children's": [], "brass & military": [],
    "funk / soul": [], "folk, world, & country": [],
    "stage & screen": ["soundtrack"], "score": ["soundtrack"],
    "deep house": ["house-deep-house"], "afro house": ["house-afro-house"], "acid house": ["house", "techno-acid"],
    "minimal techno": ["techno-minimal"], "detroit techno": ["techno-detroit"], "breaks": ["electro-breakbeat"],
    "ghetto house": ["electro-ghettotech"], "ghetto": ["electro-ghettotech"], "leftfield": ["techno-leftfield"],
    "idm": ["electronica"], "abstract": ["electronica-experimental"],
    "rhythm & blues": ["soul-rnb"], "neo soul": ["soul"], "northern soul": ["soul-northern"],
    "p.funk": ["funk-p-funk"], "italo-disco": ["disco-italo"], "post-punk": ["disco-post-punk"],
    "free jazz": ["jazz-avant-garde"], "avant-garde jazz": ["jazz-avant-garde"], "spiritual jazz": ["jazz-spiritual"],
    "modal": ["jazz-modern"], "hard bop": ["jazz-modern"], "post bop": ["jazz-modern"], "bop": ["jazz-modern"],
    "contemporary jazz": ["jazz-modern"], "big band": ["jazz-swing"], "jazz-funk": ["jazz", "funk"],
    "soul-jazz": ["jazz", "soul"], "latin jazz": ["jazz", "world-music-latin"], "fusion": ["jazz"],
    "roots reggae": ["reggae-roots"], "rocksteady": ["reggae"], "dancehall": ["reggae"], "lovers rock": ["reggae"],
    "heavy metal": ["rock-metal"], "psychedelic rock": ["rock-psychedelic"], "krautrock": ["rock-psychedelic"],
    "prog rock": ["rock"], "boom bap": ["hip-hop"], "conscious": ["hip-hop"], "instrumental": [],
    "cumbia": ["world-music-latin"], "afro-cuban": ["world-music-latin"], "mpb": ["world-music"],
    "samba": ["world-music"], "highlife": ["world-music"], "african": ["world-music"], "world": ["world-music"],
}
MAX_GENRES = 4  # suggestions beyond this are dropped (parents count)
