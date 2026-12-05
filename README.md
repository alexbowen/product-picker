# product-picker

Pick products from supplier catalogues, either to list on the Pattern Records Shopify store as available to order or to order in for the shop. Pop Stock is the only supplier so far.

Split out of `pattern-scripts` on 5 December 2026 (it lived there as `popstock/`).

## How it works

One local web app that takes the Pop Stock catalogue spreadsheet to a Shopify import of **new order-in products**. It replaces the separate picker / `orderin_lister.py` / `cover_finder.py` / description steps, and imports those two scripts from `~/Projects/shopify-images` rather than copying them. It never changes existing products, and it doesn't call the Shopify API (no token): you import the CSV and that's it. The whole workflow is **pick → review → export → import the CSV in admin → done**; genres (`custom.pattern_genre`) are set by the CSV import itself.

### Setup (once)

```bash
cd ~/Projects/pattern-scripts
npm run setup        # creates .venv and installs the anthropic SDK (the only dependency)
```

Add these two keys to `.env` (or export them):

```
DISCOGS_TOKEN=...             # https://www.discogs.com/settings/developers -> Generate token
ANTHROPIC_API_KEY=...         # for the descriptions
```

Everything else is in **`picker/config.py`**: catalogue and products-export paths, price breakpoints (`roundUpToWholeEuro`), the origin list, the Discogs → genre table, tags and vendor.

### Workflow

```bash
npm start              # http://127.0.0.1:5077
```

1. **Pick.** The newest `~/Downloads/Catálogo Popstock Portugal - Stock Activo *.xlsx` is loaded. It has no header row; the column order is set in config.
   - Vinyl only by default; CDs and other formats can be shown with a toggle.
   - Search covers artist, title, label, cat no and barcode, with list-price and format filters.
   - **Labels ▾** opens the label picker: every label in the spreadsheet with its title count (the counts follow the other filters: vinyl only, hide titles in the shop, price, search). Sort by titles or A–Z, type to find a label, and tick several to see all their titles together. Each label also shows how many products you already have from it ("in shop"), from the products export.
   - **★ starred labels** are pinned at the top of the picker and shown as chips above the table (click a chip to filter to that label, click again to clear). **Starred labels only** shows just their titles. Stars are saved on every change in `data/starred-labels.json` (gitignored). The first start seeded it with the 65 labels starred in the old Pop Stock picker page on claude.ai.
   - Label names are grouped ignoring case, accents, punctuation and a trailing "Records"/"Recordings", and shown with their original spelling. **Suspected duplicates** lists other names that look like the same label (e.g. "BBE" and "BBE Music", or a distributor after "/"). **Merge** groups them in the picker only (saved in the same file, with undo); it doesn't change the spreadsheet, batches or listings.
   - Titles already in the shop are hidden (matched on barcode, SKU `PS-<catno>`, cat no, or artist + title). They're checked against the newest `~/Downloads/products_export*.csv`. Export **all products** from Shopify for this to be complete, then click **Refresh export**.
   - Tick rows and add them to a new or existing batch (about 100). The checkbox in the table header ticks every title matching the current filters, on all pages (it asks first if that is more than 100); untick it to clear them again. Batches are saved in `data/batches/`.
2. **Enrich.** Open the batch and click **Run all stages**. Each stage runs per title, and a title that's already done is skipped, so after any failure "Run all stages" carries on where it stopped. Stages never overwrite a field you edited by hand.
   - `match`: Discogs by barcode, then cat no, then artist + title, using cover_finder's scoring. A confident match (barcode, or cat no with score ≥ 80) also fixes the spelling and capitalisation from Discogs ("Bbe Music" → "BBE Music", "Kenny Kox" → "Kenny Cox"). Others are flagged "check"; paste a Discogs release URL and **Rematch** to override.
   - `covers`: the matched release's images, other Discogs hits, then MusicBrainz/Cover Art Archive, Apple and Deezer via cover_finder. The best publicly reachable one is chosen. You can pick another, paste a URL, or upload a file. An uploaded file isn't public: upload it in Admin → Content → Files and paste that URL, otherwise export is blocked.
   - `genre`: Discogs genres/styles → `genres.json` handles, with the parent added for a sub-genre. Also suggests an origin from `ORIGINS`.
   - `describe`: Anthropic API (`claude-opus-5-5`).
     - The first line is "label · cat no · format · year", then a few factual sentences of the model's own.
     - Never "Artist - Title"; this is checked, and a warning is shown if it appears.
     - No tracklist unless the release's checkbox is ticked.
   - `price`: cost = list × 0.85; sell = cost × 1.8, easing to 1.5 for pricier records, rounded **up** to the next whole euro. Editable per title.
   - `seo`: title tag (max 70), meta description (max 155), handle `artist-title-catno`.
3. **Review.** One card per title shows the cover, match confidence, all fields (editable), stage errors and validation messages. Actions: skip, mark reviewed, regenerate description, change cover, rematch, remove. Filters: needs attention, low match, cover problems.
4. **Dry run → Export.** The summary shows counts by genre/format/origin, the price range, missing or non-public covers, low-confidence matches and validation errors. **Export** is enabled only when there are no errors, and writes:
   - `out/<batch>-shopify.csv`: draft, `Published=false`, vendor Pop Stock, `order_in`, inventory tracked at 0 with `continue`. Also barcode, SKU, cost, SEO, image, and the custom metafields format/condition/label/origin/item_count and **Pattern genre** (genre handles separated by `; `, e.g. `jazz; jazz-spiritual`, which Shopify resolves to the existing Pattern genre entries).
   - `out/<batch>-checklist.md`: the import and admin steps: Online Store channel but not Shop, and kept off non-PT/ES shipping until the order-in shipping profile exists.
5. **Import** the CSV in Products → Import, with "Overwrite products with matching handles" **unticked**, then follow the checklist. Nothing else needs running.

### Genres in the CSV

`custom.pattern_genre` is a list of Pattern genre metaobject references. Shopify's product CSV accepts metaobject **handles** (or GIDs) separated by `; ` in a `Pattern genre (product.metafields.custom.pattern_genre)` column, and the handles in `genres.json` are the shop's metaobject handles. This was confirmed with a one-product test import on 2026-11-27. To re-check it (for example after changing the genre definition):

```bash
npm run genre-test     # out/genre-test-shopify.csv: one draft "ZZ TEST" product
```

Import it, open the product and check that Metafields → Pattern genre lists Jazz, Spiritual jazz and Modern jazz as linked entries, then delete the product.

### Command line

Every stage also runs without the web app:

```bash
npm run cli -- batches
npm run cli -- run <batch>                       # all stages, resuming
npm run cli -- run <batch> --stage describe --force
npm run cli -- summary <batch>                   # the dry run
npm run cli -- export <batch>                    # CSV (genres included) + checklist
npm test                                     # unit + end-to-end tests (network and API faked)
```

## Folders

```
picker/   the app (Python, standard library + the anthropic SDK)
data/     batches, caches, starred labels, the fallback Pop Stock list (gitignored)
out/      generated Shopify import files and checklists (gitignored)
```

Still uses `orderin_lister.py` and `cover_finder.py` from `~/Projects/shopify-images`.
