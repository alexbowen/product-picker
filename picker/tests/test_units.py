import csv
import io
import os
import tempfile
import unittest

from picker import config, export, formats, pricing, seo
from picker.genres import taxonomy


class Pricing(unittest.TestCase):
    def test_round_up_to_whole_euro(self):
        self.assertEqual(str(pricing.round_sell(24.00)), "24.00")
        self.assertEqual(str(pricing.round_sell(24.01)), "25.00")
        self.assertEqual(str(pricing.round_sell(24.99)), "25.00")
        self.assertEqual(str(pricing.round_sell(24.50)), "25.00")   # never .50

    def test_cost_and_multiplier(self):
        p = pricing.price(10.00)                     # cost 8.50 x 1.8 = 15.30 -> 16
        self.assertEqual((p["cost"], p["multiplier"], p["sell"]), (8.5, 1.8, 16.0))
        p = pricing.price(60.00)                     # cost 51.00 x 1.5 = 76.50 -> 77
        self.assertEqual((p["cost"], p["multiplier"], p["sell"]), (51.0, 1.5, 77.0))
        self.assertAlmostEqual(pricing.multiplier(22.5), 1.725)  # halfway 15 -> 30
        self.assertEqual(pricing.price(4.3899999999999997)["cost"], 3.73)

    def test_exact_whole_number_stays(self):
        # list 17.65 -> cost 15.00 x 1.8 = 27.00 exactly -> stays 27.00
        self.assertEqual(pricing.price(17.65)["sell"], 27.0)

    def test_override(self):
        p = pricing.price(30.82, override="39.5")
        self.assertEqual((p["sell"], p["override"]), (39.5, 39.5))
        self.assertLess(p["margin"], pricing.price(30.82)["margin"])


class Formats(unittest.TestCase):
    cases = {
        "LP": ("vinyl", "LP", 1), "2LP": ("vinyl", "LP", 2), "3LP 180G": ("vinyl", "LP", 3),
        "LP CLEAR": ("vinyl", "LP", 1), "7": ("vinyl", '7" Single', 1), '7"': ("vinyl", '7" Single', 1),
        "45": ("vinyl", '7" Single', 1), '12"EP': ("vinyl", '12" Single', 1), "12": ("vinyl", '12" Single', 1),
        '10"': ("vinyl", '10" Single', 1), "10 Single": ("vinyl", '10" Single', 1), '2X10"': ("vinyl", '10" Single', 2),
        "3 x 12": ("vinyl", '12" Single', 3), 'LP+7"': ("vinyl", "LP", 2), "LP+CD": ("vinyl", "LP", 1),
        "CD": ("cd", "CD", 1), "2CD": ("cd", "CD", 2), "CD+7": ("cd", "CD", 1), "CASSETTE": ("other", "", 1),
        "MC": ("other", "", 1), "DVD": ("other", "", 1), "BOOK+7": ("vinyl", '7" Single', 1),
    }

    def test_cases(self):
        for raw, (cat, fmt, n) in self.cases.items():
            p = formats.parse(raw)
            self.assertEqual((p["category"], p["format"], p["item_count"]), (cat, fmt, n), raw)

    def test_canonical_strings(self):
        self.assertEqual(set(formats.TAG), {'LP', '12" Single', '10" Single', '7" Single', 'CD'})

    def test_display(self):
        self.assertEqual(formats.parse("2LP")["display"], "2LP")
        self.assertEqual(formats.parse("LP INDIES TRANS RED")["display"], "LP, trans red vinyl")
        self.assertEqual(formats.parse('LP+7"')["display"], 'LP + 7"')


class Seo(unittest.TestCase):
    def test_title_tag(self):
        self.assertEqual(seo.title_tag("Illa J", "No Traffic", "LP", 1), "Illa J - No Traffic (LP) | Pattern Records")
        t = seo.title_tag("The Lyman Woodard Organization", "Saturday Night Special", "LP", 2)
        self.assertEqual(t, "The Lyman Woodard Organization - Saturday Night Special (2LP)")
        long = seo.title_tag("Hideyasu Terakawa Quartet", "Introducing Hideyasu Terakawa Quartet Live Featuring Hiroshi Fujii", "LP")
        self.assertLessEqual(len(long), config.SEO_TITLE_MAX)

    def test_meta_and_handle(self):
        d = seo.meta_description("x " * 200, "fallback")
        self.assertLessEqual(len(d), config.SEO_DESCRIPTION_MAX)
        self.assertEqual(seo.handle("Illa J", "No Traffic", "BBE732ALP"), "illa-j-no-traffic-bbe732alp")
        self.assertEqual(seo.handle("Illa J", "No Traffic", "BBE732ALP", {"illa-j-no-traffic-bbe732alp"}), "illa-j-no-traffic-bbe732alp-2")


class Genres(unittest.TestCase):
    def test_parent_added_and_origin(self):
        s = taxonomy().suggest(["Funk / Soul"], ["Afrobeat"])
        self.assertEqual(s["genres"], ["world-music", "world-music-afrobeat"])
        self.assertEqual(s["origin"], "Africa")

    def test_drop_and_unmapped(self):
        s = taxonomy().suggest(["Electronic", "Pop"], ["Deep House", "Vaporwave"])
        self.assertEqual(s["genres"], ["house", "house-deep-house"])
        self.assertEqual(s["unmapped"], ["Vaporwave"])

    def test_origins_are_place_names(self):
        for o in config.ORIGINS + list(config.ORIGIN_HINTS.values()):
            self.assertFalse(o.endswith(("an", "ese", "ish")) and o not in ("Japan", "Caribbean"), o)


def sample_item(**over):
    item = {
        "key": "k1", "artist": "Kirk Degiorgio", "title": 'Modal Forces 12" "Edit"', "label": "BBE", "catno": "BBE722ALP",
        "barcode": "0196626513878", "format": "LP", "item_count": 2, "format_tag": "lp", "format_display": "2LP",
        "include_tracklist": True, "skip": False, "reviewed": True, "source": {"format_raw": "2LP", "list_price": 20},
        "release": {"tracklist": [{"position": "A1", "title": "One, Two\nThree"}], "year": 2023},
        "description": {"first_line": "BBE · BBE722ALP · 2LP · 2023", "paragraphs": ['A "jazz" record,\nrecorded live.']},
        "price": pricing.price(20), "seo": {"title": "t", "description": "d", "handle": "h"},
        "cover": {"url": "https://i.discogs.com/x.jpg", "check": {"ok": True}}, "genres": ["jazz"], "origin": "",
        "stages": {s: {"status": "done"} for s in ["match", "covers", "genre", "describe", "price", "seo"]},
        "match": {"high": True},
    }
    item.update(over)
    return item


class Csv(unittest.TestCase):
    def test_escaping_round_trip(self):
        r = export.row(sample_item())
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.csv")
            export.write_csv(p, [r])
            with open(p, encoding="utf-8-sig") as fh:
                raw = fh.read()
            back = list(csv.DictReader(io.StringIO(raw)))[0]
        self.assertIn('""Edit""', raw)                                 # doubled quotes
        self.assertEqual(back["Title"], 'Kirk Degiorgio - Modal Forces 12" "Edit"')
        self.assertEqual(back["Format (product.metafields.custom.format)"], "LP")
        self.assertEqual(back["Item Count (product.metafields.custom.item_count)"], "2")
        self.assertEqual(back["Availability (product.metafields.custom.pattern_availability)"], "order_in")
        self.assertEqual((back["Variant Inventory Qty"], back["Variant Inventory Policy"], back["Status"]), ("0", "continue", "draft"))
        self.assertEqual(back["Variant Price"], "31.00")     # 17.00 x 1.78 = 30.26 -> 31
        self.assertEqual(back["Cost per item"], "17.00")
        self.assertEqual(back["Variant SKU"], "PS-BBE722ALP")
        self.assertEqual(back["Tags"], "vinyl, new, lp")
        self.assertIn("&quot;jazz&quot;", back["Body (HTML)"])
        self.assertIn("<strong>Tracklist</strong><br>A1 One, Two\nThree", back["Body (HTML)"])

    def test_validation_blocks_bad_rows(self):
        e, _ = export.validate_item(sample_item(price={"sell": 10, "cost": 12}, cover={"url": "http://127.0.0.1/x.jpg", "check": {"ok": False, "note": "local"}}), set())
        self.assertTrue(any("not above cost" in x for x in e))
        self.assertTrue(any("not publicly reachable" in x for x in e))


if __name__ == "__main__":
    unittest.main()
