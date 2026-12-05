import collections
import json
import os
import tempfile
import threading
import unittest
import urllib.request
from unittest import mock

from picker import config, labels


def item(label, key="k"):
    return {"label": label, "key": key}


class Norm(unittest.TestCase):
    def test_groups_near_duplicates(self):
        same = ["Mississippi", "Mississippi Records", "MISSISSIPPI RECORDINGS", "Mississippi Recs.", "mississippi records"]
        self.assertEqual({labels.norm(x) for x in same}, {"mississippi"})
        self.assertEqual(labels.norm("Tiger´s Milk"), labels.norm("TIGERS MILK"))
        self.assertEqual(labels.norm("Akuphoné"), labels.norm("AKUPHONE"))
        self.assertEqual(labels.norm("R&S"), labels.norm("R & S Records"))
        self.assertEqual(labels.norm("The Numero Group"), labels.norm("NUMERO GROUP"))

    def test_keeps_different_labels_apart(self):
        self.assertNotEqual(labels.norm("BBE Music"), labels.norm("BBE"))      # only suspected, not merged
        self.assertNotEqual(labels.norm("Record Kicks"), labels.norm("Kicks"))
        self.assertEqual(labels.norm("Records"), "records")                   # never empty

    def test_loose_for_suspects(self):
        self.assertEqual(labels.loose("BBE Music"), labels.loose("BBE"))
        self.assertEqual(labels.loose("Warp / Music As Usual"), labels.loose("Warp Records"))


class StoreAndBuild(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "data", "starred-labels.json")
        self.p = mock.patch.object(config, "STARRED_LABELS_FILE", self.path)
        self.p.start()
        labels._store = None

    def tearDown(self):
        self.p.stop()
        labels._store = None

    def test_seeded_from_old_picker_and_saved_on_change(self):
        st = labels.store()
        self.assertEqual(len(st.data["starred"]), 65)
        with open(self.path) as f:
            self.assertIn("BBE MUSIC", json.load(f)["starred"])
        st.set_star("Bbe Music", False)                       # unstar by any spelling
        st.set_star("Strut Records", True)
        labels._store = None                                  # reload from disk
        st = labels.store()
        self.assertNotIn(labels.norm("BBE MUSIC"), st.starred_keys())
        self.assertEqual(sum(labels.norm(n) == "strut" for n in st.data["starred"]), 1)

    def test_build_counts_starred_duplicates_and_merge(self):
        items = [item("Mississippi Records"), item("Mississippi"), item("Mississippi"), item("BBE Music"), item("BBE"),
                 item("Warp / Music As Usual"), item("Some Label")]
        r = labels.build(items, collections.Counter({"mississippi": 3}))
        by = {l["key"]: l for l in r["labels"]}
        self.assertEqual(by["mississippi"]["titles"], 3)
        self.assertEqual(by["mississippi"]["name"], "Mississippi")              # most common original spelling
        self.assertEqual(by["mississippi"]["shop_products"], 3)
        self.assertTrue(by["mississippi"]["starred"] and by["bbemusic"]["starred"] and not by["somelabel"]["starred"])
        self.assertIn(["bbemusic", "bbe"], [sorted(d["keys"], reverse=True) for d in r["duplicates"]])
        labels.store().merge(["bbe"], "bbemusic")
        r = labels.build(items)
        self.assertEqual(r["keys"][4], "bbemusic")
        self.assertNotIn("bbe", [l["key"] for l in r["labels"]])
        self.assertFalse(any("bbe" in d["keys"] for d in r["duplicates"]))
        labels.store().unmerge("bbe")
        self.assertEqual(labels.build(items)["keys"][4], "bbe")


class Api(unittest.TestCase):
    def test_star_endpoint_persists(self):
        from picker import server
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "starred-labels.json")
        with mock.patch.object(config, "STARRED_LABELS_FILE", path):
            labels._store = None
            httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            url = f"http://127.0.0.1:{httpd.server_address[1]}/api/labels/star"
            try:
                req = urllib.request.Request(url, json.dumps({"name": "Kalita", "on": False}).encode(), {"Content-Type": "application/json"})
                with urllib.request.urlopen(req) as r:
                    self.assertNotIn("KALITA", json.load(r)["starred"])
                with open(path) as f:
                    self.assertNotIn("KALITA", json.load(f)["starred"])
                bad = urllib.request.Request(url, b"{}", {"Content-Type": "application/json", "Origin": "https://evil.example"})
                with self.assertRaises(urllib.error.HTTPError) as e:
                    urllib.request.urlopen(bad)
                self.assertEqual(e.exception.code, 403)
            finally:
                httpd.shutdown()
                httpd.server_close()
                labels._store = None


if __name__ == "__main__":
    unittest.main()
