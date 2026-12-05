"""End to end on a temp data dir, with Discogs, cover sources, URL checks and the Anthropic API faked."""
import pathlib
import json
import os
import shutil
import tempfile
import types
import unittest
from unittest import mock

from picker import config, covers, describe, discogs, export, pipeline, shopindex, store
from picker.util import coverfinder

RELEASE = {
    "id": 27314100, "uri": "https://www.discogs.com/release/27314100-Sphere-Inside-Ourselves", "title": "Inside Ourselves",
    "artists": [{"name": "Sphere (19)", "join": ""}], "labels": [{"name": "BBE", "catno": "BBE714ALP"}],
    "year": 2023, "master_id": 5, "country": "UK", "genres": ["Jazz"], "styles": ["Spiritual Jazz", "Modal"],
    "formats": [{"name": "Vinyl", "qty": "2", "descriptions": ["LP", "Album"]}],
    "tracklist": [{"position": "A1", "title": "Inside Ourselves", "type_": "track"}],
    "extraartists": [{"name": "Gary Bartz", "role": "Alto Saxophone"}], "notes": "Recorded in [b]1976[/b].",
    "images": [{"type": "primary", "uri": "https://i.discogs.com/sphere.jpg", "uri150": "https://i.discogs.com/sphere-150.jpg"}],
}


def fake_get_json(url, source, headers=None, method="GET"):
    if "database/search" in url and "barcode=" in url:
        return {"results": [{"id": 27314100, "title": "Sphere (19) - Inside Ourselves", "catno": "BBE714ALP",
                             "cover_image": "https://i.discogs.com/sphere.jpg", "uri": "/release/27314100"}]}
    if "database/search" in url:
        return {"results": []}
    if url.endswith("/releases/27314100"):
        return RELEASE
    if url.endswith("/masters/5"):
        return {"year": 1976}
    return None


class FakeMessages:
    def __init__(self):
        self.calls = []

    def create(self, **kw):
        self.calls.append(kw)
        text = json.dumps({"paragraphs": ["Recorded in 1976 with Gary Bartz on alto saxophone."],
                           "seo_description": "Sphere's Inside Ourselves on 2LP: a 1976 spiritual jazz session with Gary Bartz, reissued by BBE."})
        return types.SimpleNamespace(stop_reason="end_turn", model="claude-opus-5-5",
                                     content=[types.SimpleNamespace(type="text", text=text)])


class Flow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.patches = [
            mock.patch.object(config, "DATA_DIR", os.path.join(self.tmp, "data")),
            mock.patch.object(config, "OUT_DIR", os.path.join(self.tmp, "out")),
            mock.patch.object(store, "_DIR", os.path.join(self.tmp, "data", "batches")),
            mock.patch.object(covers, "_CACHE", os.path.join(self.tmp, "data", "cover-cache.json")),
            mock.patch.dict(os.environ, {config.DISCOGS_TOKEN_ENV: "test"}),
            mock.patch.object(coverfinder(), "get_json", side_effect=fake_get_json),
            mock.patch.object(coverfinder(), "find_covers", return_value=[
                {"source": "Apple", "image": "https://is1-ssl.mzstatic.com/sphere.jpg", "thumb": "", "score": 70}]),
            mock.patch.object(shopindex, "get", return_value=shopindex.ShopIndex(None)),
            mock.patch.object(covers, "check_public", side_effect=lambda u: {"ok": u.startswith("https://"), "url": u, "status": 200, "note": ""}),
        ]
        for p in self.patches:
            p.start()
        store._open.clear()
        pipeline.JOBS.clear()
        self.fake = FakeMessages()
        describe._client = types.SimpleNamespace(beta=types.SimpleNamespace(messages=self.fake))

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        describe._client = None
        store._open.clear()
        shutil.rmtree(self.tmp)

    def row(self, **over):
        r = {"key": "abc", "row": 9, "artist_raw": "SPHERE", "title_raw": "INSIDE OURSELVES", "artist": "Sphere",
             "title": "Inside Ourselves", "catno": "BBE714ALP", "label": "Bbe Music", "barcode": "0196626320650",
             "format_raw": "2LP", "list_price": 28.24}
        r.update(over)
        return r

    def test_full_batch(self):
        b = store.create("Test batch", [self.row()])
        pipeline.run(b["id"])
        item = store.get(b["id"])["items"][0]
        self.assertTrue(all(s["status"] == "done" for s in item["stages"].values()), item["stages"])
        self.assertEqual(item["match"]["how"], "barcode")
        self.assertTrue(item["match"]["high"])
        self.assertEqual(item["label"], "BBE Music")                         # casing from Discogs
        self.assertEqual(item["genres"], ["jazz", "jazz-spiritual", "jazz-modern"])
        self.assertEqual(item["cover"]["url"], "https://i.discogs.com/sphere.jpg")
        self.assertEqual(item["description"]["first_line"], "BBE Music · BBE714ALP · 2LP · 2023 reissue (originally 1976)")
        self.assertEqual(item["price"]["sell"], 42.0)
        self.assertEqual(item["seo"]["handle"], "sphere-inside-ourselves-bbe714alp")
        call = self.fake.calls[0]
        self.assertEqual(call["model"], "claude-opus-5-5")
        self.assertEqual(call["fallbacks"], "default")
        self.assertEqual(call["output_config"]["format"]["type"], "json_schema")

        s = export.summary(store.get(b["id"]))
        self.assertTrue(s["ok_to_export"], s["errors"])
        res = export.export(b["id"])
        csv_path = os.path.join(config.OUT_DIR, f"{b['id']}-shopify.csv")
        self.assertIn(csv_path, res["written"])
        body = pathlib.Path(csv_path).read_text(encoding="utf-8-sig")
        self.assertIn("order_in", body)
        self.assertIn("42.00", body)
        self.assertNotIn("Sphere - Inside Ourselves</p>", body.split("\n")[1].split(",", 3)[2])  # no Artist - Title in body
        self.assertTrue(os.path.exists(os.path.join(config.OUT_DIR, f"{b['id']}-checklist.md")))
        checklist = pathlib.Path(os.path.join(config.OUT_DIR, f"{b['id']}-checklist.md")).read_text()
        self.assertIn("Online Store", checklist)
        self.assertIn("Shop", checklist)

        row = next(__import__("csv").DictReader(body.splitlines()))
        self.assertEqual(row[export.GENRE_HEADER], "jazz; jazz-spiritual; jazz-modern")
        self.assertEqual(sorted(res["written"]), sorted([csv_path, os.path.join(config.OUT_DIR, f"{b['id']}-checklist.md")]))

    def test_resume_and_hand_edits(self):
        b = store.create("Resume", [self.row()])
        with mock.patch.object(describe, "generate", side_effect=RuntimeError("API down")):
            pipeline.run(b["id"])
        item = store.get(b["id"])["items"][0]
        self.assertEqual(item["stages"]["describe"]["status"], "error")
        self.assertFalse(export.summary(store.get(b["id"]))["ok_to_export"])
        item["artist"], item["edited"] = "Sphere (Kirk Lightsey)", ["artist"]
        store._open.clear()                                  # reload from disk, as after a restart
        pipeline.run(b["id"])                                # only the failed stage runs again
        item = store.get(b["id"])["items"][0]
        self.assertEqual(item["stages"]["describe"]["status"], "done")
        self.assertEqual(len(self.fake.calls), 1)

    def test_already_in_shop_blocks_export(self):
        real = shopindex.ShopIndex(None)
        real.barcodes["196626320650"] = "sphere-inside-ourselves-bbe714alp"
        with mock.patch.object(shopindex, "get", return_value=real):
            b = store.create("Dupe", [self.row()])
            pipeline.run(b["id"])
            s = export.summary(store.get(b["id"]))
        self.assertFalse(s["ok_to_export"])
        self.assertIn("already in the shop as sphere-inside-ourselves-bbe714alp (barcode); skip or remove it",
                      list(s["errors"].values())[0]["errors"])

    def test_low_confidence_and_override(self):
        with mock.patch.object(discogs, "search", return_value=[{"id": 27314100, "score": 55, "cat_hit": False, "barcode_hit": False}]):
            b = store.create("Low", [self.row(barcode="")])
            pipeline.run(b["id"], ["match"])
        item = store.get(b["id"])["items"][0]
        self.assertFalse(item["match"]["high"])
        self.assertIsNone(item["release"])                    # too weak to trust its data
        item["match"]["override_url"] = "https://www.discogs.com/release/27314100-Sphere"
        pipeline.run(b["id"], ["match"], force=True)
        item = store.get(b["id"])["items"][0]
        self.assertTrue(item["match"]["high"])
        self.assertEqual(item["release"]["id"], 27314100)


if __name__ == "__main__":
    unittest.main()
