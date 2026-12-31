"""Nuancier 0.1.1. Données embarquées, affichage et mélanges hors ligne."""
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace as NS
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ui import gel_library as gels, surface_book as book, surface_color as picker, surface_views as views


class Paint:
    def __init__(self, width, height, scale):
        self.width, self.height, self.scale = width, height, scale
        self.regions = {}

    def box(self, a, t, r, b, *_):
        if not 0 <= a <= r <= self.width + .01 or not 0 <= t <= b <= self.height + .01:
            raise AssertionError((self.width, self.height, a, t, r, b))

    def region(self, name, rect, *args, **kwargs):
        self.box(*rect)
        if name in self.regions:
            raise AssertionError(name)
        self.regions[name] = rect

    def button(self, rect, name, *args, **kwargs):
        self.region(name, rect)

    def txt(self, x, y, *args, **kwargs):
        self.box(x, y, x, y)

    def face(self, size):
        return NS(measure=lambda text: len(text) * size * self.scale)


class References(unittest.TestCase):
    def test_data(self):
        self.assertEqual((len(gels.LEE), len(gels.ROSCO)), (152, 169))
        self.assertIn("MIT License", gels.LICENSE)
        self.assertEqual(len(book.BY_REF), len(book.BY_ID))
        self.assertEqual(len(book.SWATCHES), len(book.BY_ID))
        self.assertEqual(len(book.SWATCHES), 385)
        self.assertEqual(sum(s.available for s in book.SWATCHES), 382)
        self.assertEqual(book.BY_REF["L036"].name, "Medium Pink")
        self.assertEqual(book.BY_REF["L109"].name, "Light Salmon")
        for s in book.SWATCHES:
            self.assertIs(book.BY_REF[s.code], s)
            self.assertRegex(s.color, "^#[0-9a-f]{6}$")
            self.assertTrue(all(0 <= c <= 65535 for c in s.rgb))

    def test_operators_queries(self):
        for text, ref in (("LEE 106", "L106"), ("lee filters #106", "L106"), ("L-106", "L106"),
                          ("Lee rouge primaire", "L106"), ("R80", "R80"), ("rosco 080", "R80"),
                          ("Rosco primary blue", "R80"), ("Roscolux #27", "R27"), ("Rosco 02", "R02"),
                          ("R3202", "R3202"), ("CTB lee 201", "L201"), ("L002", "L002"),
                          ("l2", "L002"), ("Rosco 3407", "R3407"), ("Scène electrique", "208"),
                          ("lee 205 demi", "L205"), ("R 00", "R00")):
            with self.subTest(text=text):
                self.assertEqual([s.code for s in book.items(0, text, 0)], [ref])
        self.assertEqual(len(book.items(0, "Rosco", 0)), 169)
        self.assertEqual(len(book.items(0, "LEE", 0)), 152)
        self.assertFalse(book.items(0, "R9999", 0))
        self.assertIn(book.BY_REF["L106"], book.items(0, "106", 0))
        self.assertIn(book.BY_REF["106"], book.items(0, "106", 0))

    def test_search_names_hex_and_exact_references(self):
        for entry in book.SWATCHES:
            with self.subTest(entry=entry.code):
                rows = book.items(0, entry.code, 0)
                if entry.reference:
                    self.assertEqual(rows, (entry,))
                else:
                    self.assertIn(entry, rows)
                self.assertIn(entry, book.items(entry.group, entry.name, 1))
                self.assertIn(entry, book.items(0, entry.color, 2))
                self.assertIn(entry, book.items(0, entry.color[1:].upper(), 0))

    def test_filter_navigates_and_restores_group(self):
        state = book.Book()
        state.setting("group:3")
        state.filter("Lee 106")
        self.assertEqual((state.scope, state.visible[0].code), (5, "L106"))
        state.setting("clear")
        self.assertEqual(state.scope, 3)
        state.filter("R80")
        state.setting("group:5")
        self.assertEqual((state.scope, state.query), (5, ""))
        state.setting("group")
        self.assertEqual(state.group, 6)
        state.setting("group")
        self.assertEqual(state.group, 0)

    def test_info_is_read_only_and_no_white_substitute(self):
        state = book.Book()
        for code in gels.INFO_ONLY:
            state.filter(code)
            s, = state.matches
            self.assertFalse(s.available)
            self.assertIsNone(state.lookup(book.CHIP + str(s.key)))
            p = Paint(400, 260, 1)
            state.draw(p, (0, 0, 400, 260), (0, 0, 0), "")
            self.assertFalse(any(k.startswith(book.CHIP) for k in p.regions))

    def test_catalogue_honours_viewport_in_each_display_mode(self):
        for width, height, scale in ((150, 68, .8), (258, 152, .92), (440, 301, 1),
                                     (575, 340, 1.6), (752, 444, 2.5), (782, 560, 1)):
            for view in range(3):
                for ref in ("L106", "R3202"):
                    state = book.Book()
                    state.view = view
                    state.filter(ref)
                    p = Paint(width, height, scale)
                    state.draw(p, (0, 0, width, height), (0, 0, 0), "")
                    key = book.CHIP + str(book.BY_REF[ref].key)
                    self.assertIn(key, p.regions)
                    self.assertEqual(state.lookup(key).code, ref)
                    state.filter("zzz")
                    self.assertIsNone(state.lookup(key))

    def test_view_roundtrip_contains_only_presentation(self):
        for collection in range(7):
            settings = views.PickerSettings("Book", collection=collection, view=1)
            pane = views.Pane(1, "color", 0, 0, 12, 8, picker=settings)
            original = views.View("Couleurs", (pane,))
            raw = views._encode({2: original})
            self.assertNotIn(b"query", raw)
            self.assertNotIn(b"L106", raw)
            again = views._decode(raw)[2]
            self.assertEqual(again, original)
            self.assertEqual(picker._Panel(again.panes[0].picker).book.group, collection)
        with self.assertRaises(ValueError):
            replace(settings, collection=7)

    def test_only_three_color_channels_are_requested(self):
        for code, rgb in (("L106", (32896, 0, 0)), ("R80", (0, 0, 32896)), ("L201", (0, 32896, 65535))):
            s = book.BY_REF[code]
            self.assertIn("Approximation", s.hint)
            self.assertEqual(s.rgb, rgb)
            c = picker.Color.from_rgb(s.rgb)
            for mode, channels in (("RGB", rgb), ("CMY", tuple(65535-i for i in rgb))):
                expected = "BATCH " + " ; ".join(f"SET {k} {v}" for k,v in zip(mode, channels))
                self.assertEqual(picker._batch(mode, c.channels(mode)), expected)

    def test_mixed_profiles_do_not_offer_partial_application(self):
        wash = NS(id=1, mode="WASH", rank=1, values=(0,) * 7)
        spot = NS(id=2, mode="SPOT", rank=2, values=(0, 1, 2, None, None, None, 0))
        dim = NS(id=3, mode="DIM", rank=3, values=(0, None, None, None, None, None, None))
        data = NS(selected=3, fixtures=[wash, spot, dim])
        calls = []
        color = object.__new__(picker.ColorPicker)
        color.v = NS(data=data, request=lambda: None, send=calls.append)
        color.target = NS(relative=False)
        color._identify()
        self.assertEqual(calls, [])
        self.assertIsNone(color.source)
        self.assertIn("F3", color.reason)
        self.assertNotIn("F1", color.reason)
        self.assertNotIn("F2", color.reason)
        self.assertIn("Aucun triplet", color.reason)


if __name__ == "__main__":
    unittest.main()
