"""Profils additionnels et préparation du patch, sans E/S sur le spectacle."""
from dataclasses import replace
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ui import fixture_library as lib, fixture_supplement as data, profiles, sceneio
from ui import user_fixtures as user


class Fixtures(unittest.TestCase):
    def setUp(self):
        self.scan = SimpleNamespace(scene_done=True, revision=3, fixtures={})

    def library(self, personal=()):
        old_models = user.models
        old_snapshot = lib._snapshot
        try:
            user.models = lambda base: personal
            lib._snapshot = None
            return lib.reload_library()
        finally:
            user.models = old_models
            lib._snapshot = old_snapshot
            lib.keys.cache_clear()
            for cached in lib._indexes:
                cached.cache_clear()

    def test_new_profiles_in_library_search(self):
        stock = self.library()
        self.assertEqual(stock[:len(lib.BASIC)], lib.builtins()[:len(lib.BASIC)])
        self.assertEqual(stock, lib.builtins())
        self.assertEqual(len(stock), len(lib.original_catalog()) + len(data.MODES))
        self.assertTrue(lib.search(stock, "zenit w300 15ch", available=True))
        self.assertTrue(lib.search(stock, "intimidator 360x 14ch", available=True))
        self.assertTrue(lib.search(stock, "shehds spot 60w 11ch", available=True))

    def test_no_overwrite_after_upgrade(self):
        m = lib.supplement()[0]
        own = replace(m, model=m.model.swapcase(), source=user.SOURCE, token="DIM")
        stock = self.library((own,))
        self.assertIn(own, stock)
        self.assertNotIn(m, stock)
        frozen = lib.builtins()
        self.assertEqual(lib._with_supplement(frozen, (), (frozen[-1],)), frozen)

    def test_search_spelling_without_renaming_the_model(self):
        catalog = lib.builtins()
        hit = lib.search(catalog, "Cameo Zénith W300 15 canaux", available=True)
        self.assertTrue(any(m.model == "ZENIT W300" for m in hit))
        self.assertTrue(all(m.span == 15 for m in hit))
        self.assertTrue(lib.search(catalog, "Sheds 60W 11 ch", available=True))
        self.assertTrue(lib.search(catalog, "ADJ", ("Manuf.",), available=True))
        self.assertFalse(lib.search(catalog, "Sheds", ("Mode",), available=True))
        self.assertNotEqual(lib.normalized("Sheds"), lib.normalized("Shehds"))

    def test_width_is_not_a_partial_match(self):
        rows = tuple(lib.Model("Test", "PAR", f"{n}-channel", f"DIM={n}") for n in (4,14,24,104))
        for term in ("4ch", "4-CH", "4 channels", "4 canaux", "04ch"):
            self.assertEqual(lib.search(rows, term), rows[:1])
        self.assertEqual(lib.search(rows, "4ch 24ch"), ())
        self.assertFalse(lib.search(rows, "4ch", ("Manuf.",)))

    def test_tokens_and_roundtrips_at_both_universe_boundaries(self):
        keys = set()
        for m, raw in zip(lib.supplement(), data.MODES, strict=True):
            with self.subTest(fields=m.fields):
                self.assertTrue(data.REFERENCES[raw[-1]].startswith("https://"))
                self.assertNotIn(lib._identity(m), keys)
                keys.add(lib._identity(m))
                self.assertTrue(set(profiles.parse(m.token)) & (profiles.ADDITIVE | {"DIM"}))
                self.assertLessEqual(len(m.note.encode()), 1024)
                self.assertTrue(1 <= m.span <= 512)
                self.assertEqual(len(m.channels), m.span)
                for start in (1, 513-m.span):
                    plan = lib.prepare(self.scan, [(m, "Face", 101, 1, start)])
                    self.assertEqual(plan.rows[0].end, start+m.span-1)
                    self.assertEqual(sceneio.library_fields(plan.items.split("!")[1]),
                                     ("Face", *m.fields))
                with self.assertRaises(ValueError):
                    lib.prepare(self.scan, [(m, "Face", 101, 1, 514-m.span)])

    def test_importable_collections(self):
        fixed = {lib._identity(m) for m in lib.original_catalog()}
        rows = lib.supplement()
        for index in range(0, len(rows), user.CAPACITY):
            pack = rows[index:index+user.CAPACITY]
            imported = user._decode(user._encode(pack), fixed)
            self.assertEqual([(r.fields, r.token, r.note) for r in pack],
                             [(r.fields, r.token, r.note) for r in imported])

    def test_preexisting_personal_mode_survives_the_update(self):
        m = lib.supplement()[0]
        own = user.profile(*m.fields, "DIM", "Réglage personnel")
        local = user.Library(lib.builtins(), path=Path(__file__).resolve().with_suffix(".json"))
        local._read = lambda _setting: user._encode((own,))
        self.assertEqual(local.load(), (own,))
        self.assertIn(own, self.library(local.entries))
        self.assertNotIn(m, self.library(local.entries))
        self.assertIn(user._key(own), local.taken)
        with self.assertRaises(ValueError):
            local.save(own)

    def test_w300_matching_widths_do_not_mask_different_modes(self):
        rows = [m for m in lib.supplement() if m.model == "ZENIT W300" and m.source == "Cameo"]
        self.assertEqual(sorted(m.span for m in rows), [2, 3, 3, 4, 6, 8, 8, 10, 15])
        self.assertEqual({m.token for m in rows if m.span == 3},
                         {"DIM=1,STROBE=2,COLOR=3", "R=1,G=2,B=3"})
        self.assertEqual({m.token for m in rows if m.span == 8},
                         {"DIM=1,STROBE=2,R=3,G=4,B=5,W=6,COLOR=7,CCT=8",
                          "R=1+2,G=3+4,B=5+6,W=7+8"})
        self.assertEqual(len(lib.search(rows, "w300 8ch", available=True)), 2)
        self.assertEqual(len(lib.search(rows, "w300 3ch", available=True)), 2)

    def test_manufacturer_fix_is_limited_to_known_originals(self):
        legacy = {m.fields:m for m in lib.original_catalog()}
        current = {m.fields:m for m in self.library()}
        changed = [m for key, m in current.items() if key in legacy and m != legacy[key]]
        self.assertEqual(len(changed), 7)
        for m in changed:
            old = legacy[m.fields]
            self.assertEqual(m.source, "Aputure")
            self.assertEqual(old.span, m.span+1)
            self.assertEqual(old.source, "OFL")
            self.assertEqual(m.span, 4+("16-bit" in m.mode)+("Lighting" in m.mode))
            self.assertEqual(lib.prepare(self.scan, [(m, "Face", 100, 1, 513-m.span)]).rows[0].end, 512)
            own = replace(old, source=user.SOURCE)
            unknown = replace(old, token="DIM=1,AUX1=2")
            self.assertEqual(lib._manufacturer_editions((own, unknown)), (own, unknown))
            self.assertNotEqual(old.token, m.token)

    def test_matching_names_different_footprints(self):
        rows = {m.fields:m for m in lib.supplement()}
        tube = rows["amaran", "T4c", "4 · RGB 8 bit"]
        self.assertEqual(tube.channels, ("DIM", "R", "G", "B", "—", "—", "STROBE"))
        pro = rows["Aputure", "LS 600c Pro II", "4 · RGB 8 bit"]
        self.assertEqual(pro.channels, ("DIM", "R", "G", "B", "STROBE"))
        xy = rows["Aputure", "LS 600c Pro", "18 · xy 16 bit"]
        self.assertEqual(profiles.parse(xy.token)["AUX2"], (5, 6))
        self.assertEqual(xy.span, 7)

    def test_variant_lookup_respects_the_exact_model(self):
        stock = self.library()
        rows = {m.fields: m for m in stock}
        for panel in ("B PANEL180TW", "B PANEL360TW"):
            self.assertEqual(rows["Luxibel", panel, "2 CH"].channels, ("DIM", "STROBE"))
            self.assertEqual(rows["Luxibel", panel + " 110 V", "2 CH"].channels, ("DIM", "CCT"))
        self.assertEqual(rows["LCPRO", "Show.CYC B4", "4 CH"].channels, ("R", "G", "B", "LIME"))
        self.assertNotIn(("LCPRO", "Show.LED C6", "6 CH"), rows)
        self.assertEqual(rows["LCPRO", "Show.LED C6 MK2", "6 CH"].channels[-1], "UV")
        self.assertEqual(rows["LCPRO", "Show.LED C6", "9 CH"].channels[6:], ("UV", "STROBE", "COLOR"))

    def test_selector_does_not_shorten_the_dmx_footprint(self):
        rows = lib.search(self.library(), "Neewer PL60C", available=True)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].channels, ("CONTROL", "DIM", "AUX1", "AUX2", "AUX3",
                                            "AUX4", "AUX5", "AUX6"))
        plan = lib.proposal(self.scan, rows[0], "Plateau 1", "2", "11", "1.505", 1)
        self.assertEqual([(e.universe, e.start, e.end) for e in plan.rows], [(1, 505, 512), (2, 1, 8)])

    def test_infinity_variants_remain_distinct(self):
        stock = lib.with_cells(self.library())
        fresnel = {m.mode: m for m in stock if m.key == ("Infinity", "TF-260C7 Fresnel")}
        self.assertEqual(sorted(m.span for m in fresnel.values()), [1, 7, 11, 11, 11, 21])
        self.assertEqual(fresnel["11 CH · CMY Pro"].channels[4:7], ("C", "M", "Y"))
        self.assertEqual(fresnel["11 CH · RGB Pro"].channels[4:7], ("R", "G", "B"))
        self.assertEqual(profiles.parse(fresnel["11 CH · HSI Pro"].token)["AUX2"], (5, 6))
        self.assertEqual(profiles.parse(fresnel["21 CH · RAW"].token)["AUX3"], (16, 17))
        head, = [m for m in stock if m.key == ("Infinity", "iW-720 RDM") and m.span == 29]
        self.assertEqual(head.channels[:5], ("PAN", "TILT", "PAN fine", "TILT fine", "SPEED"))
        self.assertEqual(head.channels[5:21], tuple(
            f"{n}.{color}" for n in range(1, 5) for color in "RGBW"))
        self.assertEqual(head.channels[-5:], ("DIM", "SHUTTER", "ZOOM", "CONTROL", "AUX3"))
        plan = lib.proposal(self.scan, head, "Parterre", "1", "11", "1.484", 1)
        self.assertEqual([(r.start, r.end) for r in plan.rows], [
            (484, 488), (489, 492), (493, 496), (497, 500), (501, 504), (505, 512)])

    def test_kreios_variants_and_compensation(self):
        by_model = {}
        for m in lib.supplement():
            if m.model.startswith("KREIOS PAR"):
                by_model.setdefault(m.model, {})[m.mode.split()[0]] = m
        self.assertEqual(sum(map(len, by_model.values())), 31)
        for suffix in ("", " IP"):
            a = by_model["KREIOS PAR 144 W" + suffix]
            b = by_model["KREIOS PAR 162 W" + suffix]
            self.assertEqual(a["ARC.2"].channels, ("R", "G", "B", "W"))
            self.assertNotIn("ARC.2", b)
            self.assertEqual(b["STAG"].channels[4:9], ("AUX1", "W", "COLOR", "STROBE", "CONTROL"))
            self.assertEqual((a["AR2.s"].span, b["AR2.s"].span), (6, 7))
        c = by_model["KREIOS PAR 108 W"]
        self.assertEqual(c["STAG"].channels[-5:], ("STROBE", "CONTROL", "AUX1", "AUX2", "AUX3"))
        self.assertEqual(c["HSV"].channels, ("AUX1", "AUX2", "DIM"))
        self.assertNotIn("AR2.s", c)

    def test_storm_channel_count_and_mixed_resolutions(self):
        books = {}
        for m in self.library():
            if m.manufacturer == "Aputure" and m.model.startswith("STORM "):
                number = int(m.mode.split(" ")[0][1:])
                self.assertNotIn(number, books.setdefault(m.model, {}))
                books[m.model][number] = m
        single = [3, 6, 6, 9, 10, 13, 3, 6, 6, 9, 10, 13, 6, 12, 9, 15,
                  7, 14, 10, 17, 5, 10, 8, 13, 3, 6, 6, 9, 4, 8, 7, 11]
        for unit in ("1200x", "400x", "700x"):
            book = books["STORM " + unit]
            self.assertEqual(set(book), set(range(1, 33)))
            for i, expected in enumerate(single, 1):
                variable = unit != "1200x" and i in (5, 6, 11, 12)
                self.assertEqual(book[i].span, expected+int(variable))
            self.assertEqual(book[5].channels[-3:], ("STROBE", "CONTROL", "FAN"))
            self.assertEqual(book[32].channels[6:8], ("A", "A fine"))
        color = [7, 14, 17, 26, 10, 20, 20, None, 3, 6, 5, 10, 15, 22, 8, 16,
                 18, None, 3, 6, 3, 6, 4, 8, None, None, 3, 6, 4, 7, 5, 6]
        for unit in ("80c", "1000c"):
            book = books["STORM " + unit]
            self.assertEqual(len(book), 56)
            for i, expected in enumerate(color, 1):
                if expected is None:
                    self.assertFalse({i, i+40}.intersection(book))
                    continue
                self.assertEqual(book[i].span, expected)
                self.assertEqual(book[i+40].channels, book[i].channels+("STROBE", "CONTROL", "FAN"))
            self.assertEqual(profiles.parse(book[30].token),
                             {"DIM": (1, 2), "COLOR": (3,), "AUX1": (4, 5), "AUX2": (6, 7)})
            self.assertEqual(book[32].channels[:3], ("DIM", "DIM fine", "CCT"))
            self.assertEqual(book[17].channels[-1], "AUX16")

    def test_reference_channel_plans(self):
        models = {m.fields: m for m in lib.supplement()}
        wash = models["cameo", "ZENIT W300", "15 CH Full Access 16 bit"]
        self.assertEqual(wash.span, 15)
        self.assertEqual(profiles.parse(wash.token)["W"], (10, 11))
        self.assertEqual(profiles.parse(wash.token)["DIM"], (1, 2))
        spot = models["Chauvet DJ", "Intimidator Spot 360X", "14 CH"]
        self.assertEqual(profiles.parse(spot.token)["DIM"], (11,))
        self.assertEqual(profiles.parse(spot.token)["PAN"], (1, 2))


if __name__ == "__main__":
    unittest.main()
