"""Options locales des banques, sans fenêtre, spectacle, lecteur ni sortie."""
from dataclasses import replace
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ui import surface_pool_grid as grid, surface_preset_pools as banks
from ui.surface_paint import Paint
from ui.surface_views import Pane


class Face(NS):
    def measure(self, value):
        return round(.62 * self.pixels * len(value))


class Drawing(Paint):
    """Use the desk's own shapes, text fitting, hit areas and drawing order."""
    def __init__(self, size=(1024, 684)):
        super().__init__(None)
        self.begin(*size)
        self.items = []

    def face(self, size, bold=False, mono=False):
        pixels = max(10, round(size * self.scale))
        return Face(pixels=pixels, bold=bold, mono=mono)

    def _put(self, typ, points, **opts):
        self.items.append((typ, points, opts))

    def labels(self):
        return [o["text"] for kind, _, o in self.items if kind == "text"]

    def fills(self, shape):
        return [o["fill"] for kind, _, o in self.items if kind == shape]


def tile(cell, display, selected=2, side=82):
    p = Drawing()
    grid.tile(p, cell, (0, 0, side, side), selected, 3, cell.family if cell else 1,
              True, display=display)
    return p


class Tiles(unittest.TestCase):
    def test_chase_tiles_distinguish_the_suffix_and_keep_the_complete_name(self):
        for size in (48,64,76,88,120):
            for word in ("coupé","fondu"):
                name = "Chenillard "+word
                cell = banks.Cell("P",3,1,2,"DIM",name=name,phaser=(2,1600,0,45,"FREE"))
                for mode in ("text","both"):
                    p = tile(cell,mode,side=size)
                    self.assertTrue(any(s.endswith(word) for s in p.labels()),p.labels())
                    self.assertIn(name,p.at(size/2,size/2)[1])

    def test_dimmer_text_symbol_and_full_tooltip(self):
        cell = banks.Cell("P", 3, 1, 2, "DIM", level=32768, links=7, name="Soirée")
        both, text, symbol = [tile(cell, mode) for mode in ("both", "text", "symbol")]
        self.assertEqual(both.hot, text.hot)
        self.assertEqual(both.hot, symbol.hot)
        key, hint = symbol.at(41, 41)
        self.assertEqual(key, "pbank:slot:1:3")
        for word in ("Soirée", "50%", "7 référence", "2/2"):
            self.assertIn(word, hint)
        for p in (both, text, symbol):
            self.assertIn("3", p.labels())
            self.assertIn("7", p.labels())
            self.assertIn("U", p.labels())
            self.assertIn(grid.ACTIVE, p.fills("rectangle"))
            self.assertIn(grid.CYAN, p.fills("rectangle"))
        self.assertIn("Soirée", both.labels())
        self.assertIn("50%", both.labels())
        self.assertIn("Soirée", text.labels())
        self.assertNotIn("50%", text.labels())
        self.assertFalse(text.fills("oval"))
        self.assertNotIn("Soirée", symbol.labels())
        self.assertNotIn("50%", symbol.labels())
        self.assertEqual(both.fills("oval"), symbol.fills("oval"))
        self.assertIn("#808080", symbol.fills("oval"))
        for mode in grid.DISPLAY:
            self.assertIn("7", tile(replace(cell, name=""), mode).labels())

    def test_distinct_fixture_count_under_number_or_beside_it_when_narrow(self):
        cell = banks.Cell("P", 3, 1, 2, "DIM", level=6554, links=2, name="Test")
        for side in (54, 82, 112):
            p = tile(cell, "both", side=side)
            labels = {o["text"]:(point, o["fill"]) for k,point,o in p.items if k=="text"}
            (x,y),ink = labels["2"]
            self.assertEqual(ink, grid.CYAN)
            (left,top),_ = labels["3"]
            if side >= 82:
                self.assertEqual(x,left)
                self.assertGreater(y,top)
            else:
                self.assertGreater(x,left)
                self.assertEqual(y,top)
            self.assertIn("Test", labels)
        self.assertNotIn("2", tile(replace(cell,links=0), "both").labels())

    def test_color_and_white_partial_selection_inactive_and_unnamed(self):
        cell = banks.Cell("G", 3, 4, 1, color=(65535, 0, 32896, 16448))
        symbol = tile(cell, "symbol")
        text = tile(cell, "text", side=48)
        self.assertIn("FF0080", text.labels())
        self.assertIn("W 64", text.labels())
        self.assertIn("#ff40c0", symbol.fills("oval"))
        self.assertIn("W", symbol.labels())
        zero = replace(cell, color=cell.color[:3] + (0,))
        rgb = replace(cell, color=cell.color[:3])
        self.assertIn("W0", tile(zero, "symbol").labels())
        self.assertIn("W 0", tile(zero, "text").labels())
        self.assertIn("W0", tile(replace(zero, name="Test"), "text").labels())
        self.assertIn("RGB", tile(rgb, "text").labels())
        self.assertNotIn("W0", tile(rgb, "symbol").labels())
        for display in ("text", "symbol", "both"):
            small = Drawing()
            grid.tile(small, replace(zero, slot=65535, name="Test"), (0, 0, 48, 48), 1,
                      65535, 4, True, display=display)
            self.assertIn("65535", small.labels())
            self.assertIn("W0", small.labels())
        self.assertNotIn("U", symbol.labels())
        self.assertIn(grid.PARTIAL, text.fills("rectangle"))
        self.assertIn("1/2 compatibles", symbol.at(1, 1)[1])
        dark = tile(replace(cell, compatible=0), "symbol")
        self.assertIn("#5f1848", dark.fills("oval"))
        black = tile(banks.Cell("C", 3, 4, 0, color=(0, 0, 0)), "symbol", selected=0)
        self.assertIn("#000000", black.fills("oval"))
        self.assertIn("U", black.labels())

    def test_extended_swatch_keeps_dark_uv_and_explicit_zeroes(self):
        cell = banks.parse_cell("G@3@RGBW+A+UV@800000000000000000008000@2".split("@"), 2, True)
        self.assertEqual(grid.swatch(cell), (128, 0, 0))
        self.assertEqual(cell.color_attrs, ("R", "G", "B", "W", "A", "UV"))
        for display in grid.DISPLAY:
            stamp = tile(cell, display, side=98)
            self.assertIn("UV 50%", stamp.labels())
            tip = stamp.at(1,1)[1]
            self.assertIn("R 128   G 0   B 0   W 0   A 0   UV 128", tip)
            self.assertIn("RGBW+A+UV", tip)
        uv = replace(cell, color=(0,0,0,0,0,65535))
        self.assertEqual(grid.swatch(uv), (0,0,0))
        amber = banks.parse_cell("G@3@RGB+A@000000000000FFFF@2".split("@"), 2, True)
        self.assertEqual(grid.swatch(amber), (255, 127, 0))
        self.assertNotIn("W", tile(amber, "text").at(1, 1)[1])
        self.assertEqual(amber.color_attrs[-1], "A")

    def test_no_invented_symbol_and_unchanged_groups_and_empty_slots(self):
        rel = banks.Cell("P", 3, 2, 2, "PAN", relative=True, level=-32768, name="Cour")
        p = tile(rel, "symbol")
        self.assertFalse(p.fills("oval"))
        self.assertIn("Cour", p.labels())
        self.assertIn("-50%", p.labels())
        self.assertIn("Pan -50%", p.at(40, 40)[1])
        for c in (banks.Cell("H", 3, 0, 2, members=5, name="Face"), None):
            ref = tile(c, "both")
            for mode in ("text", "symbol"):
                other = tile(c, mode)
                self.assertEqual((ref.items, ref.hot), (other.items, other.hot))

    def test_title_marks_only_known_universal_sources(self):
        for row, source, marked in ((0, "auto", False), (1, "auto", True), (4, "auto", False),
                                    (4, "G", False), (4, "C", True), (4, "P", True)):
            p = Drawing()
            grid.title(p, (0, 0, 68, 57), row, banks.NAMES[row], source, dynamic=bool(row))
            self.assertEqual("U" in p.labels(), marked)
            self.assertEqual(p.at(65, 3)[0], f"pbank:title:{row}")
            if row:
                self.assertIn(f"DYN {row}", p.labels())


class Windows(unittest.TestCase):
    def setUp(self):
        self.model = NS(screen=1, active=2, panes=(Pane(1, "banks", 0, 0, 12, 8),),
                        slots={}, can_split_presets=lambda: True)
        screen = NS(views=self.model, quick=False, editing=False, history=False)
        self.sent = []
        desk = NS(proc=object(), lost=False, closing=False, poll_display=self.sent.append)
        self.v = NS(screen=screen, data=NS(revision=11, selected=2, blind=False), active=True,
                    live=True, feature=0, guard=NS(active=False), modal=None, keys=False, desk=desk,
                    process=desk.proc, request=lambda: None, send=self.sent.append)
        self.owner = banks.Banks(self.v)
        self.owner.prepare()

    def draw(self, pool, size=(1024, 684)):
        p = Drawing(size)
        w, h = size
        box = (34, 40, w-80, h-199)
        pool.draw(p, box)
        self.owner.overlay(p, box)
        return p

    def tap(self, p, key):
        x, y, r, b = p.names[key]
        self.assertEqual(p.at((x+r)/2, (y+b)/2)[0], key)
        self.assertTrue(self.owner.action(key))

    def test_pool_action_badges_and_menu_survive_paging_but_do_not_edit(self):
        pool = self.owner.focus
        pool.preview = pool.review = pool.stamp()
        for size in ((1024, 684), (1410, 860)):
            for mode, caption in grid.ACTIONS.items():
                press = self.owner.stamp_key("pbank:slot:4:1")
                previous = pool.actions.get(4, "auto")
                self.tap(self.draw(pool, size), "pbank:title:4")
                menu = self.draw(pool, size)
                key = "pbank:gesture:"+mode
                x, y, r, b = menu.names[key]
                self.assertGreaterEqual(b-y, 38)
                self.assertIn(caption, menu.labels())
                self.tap(menu, key)
                self.assertEqual(pool.actions.get(4, "auto"), mode)
                if mode != previous:
                    self.assertNotEqual(press, self.owner.stamp_key("pbank:slot:4:1"))
                if mode != "auto":
                    self.assertIn(grid.BADGES[mode], self.draw(pool, size).labels())
                self.assertFalse(self.sent)
        pool.page(1)
        self.assertEqual(pool.actions, {4:"none"})
        pool.reset()
        self.assertEqual(pool.actions, {})

    def test_options_fit_and_do_not_request_a_new_page_or_edit(self):
        pool = self.owner.focus
        pool.preview = pool.review = pool.stamp()
        pool.cells["C", 1] = banks.Cell("C", 1, 4, 2, color=(0, 0, 0), name="Noir")
        self.assertEqual(pool.display, "both")
        for size, mode in (((1024, 684), "symbol"), ((1410, 860), "text"), ((1024, 684), "both")):
            p = self.draw(pool, size)
            press = self.owner.stamp_key("pbank:slot:4:1")
            self.tap(p, "pbank:title:4")
            menu = self.draw(pool, size)
            for opt, label in grid.DISPLAY.items():
                key = "pbank:display:"+opt
                x, y, r, b = menu.names[key]
                self.assertTrue(34 < x < r < size[0]-80 and 40 < y < b < size[1]-199)
                self.assertGreaterEqual(b-y, 38)
                self.assertIn(label, menu.labels())
                color, = [o["fill"] for k, point, o in menu.items
                          if k == "text" and o["text"] == label and x < point[0] < r and y < point[1] < b]
                self.assertEqual(color == grid.YELLOW, pool.display == opt)
            self.assertNotIn("pbank:slot:4:1", menu.names)
            self.tap(menu, "pbank:display:"+mode)
            self.assertEqual(pool.display, mode)
            self.assertIsNone(self.owner.menu)
            self.assertNotEqual(press, self.owner.stamp_key("pbank:slot:4:1"))
            shown = self.draw(pool, size)
            self.assertEqual(shown.hot, p.hot)
            self.assertEqual("Noir" in shown.labels(), mode != "symbol")
            self.assertEqual(bool(shown.fills("oval")), mode != "text")
            self.owner.tick(1)
            self.assertTrue(pool.current())
        self.assertFalse(self.sent)

    def test_choice_stays_local_through_dynamic_pages_and_closes_with_window(self):
        self.model.panes = (Pane(2, "bank_dynamic", 0, 0, 12, 4),
                            Pane(3, "bank_color", 0, 4, 12, 4))
        self.owner.prepare()
        dyn, fixed = self.owner.panes.values()
        self.owner.action("pbank:w2:title:1")
        self.owner.action("pbank:w3:display:text")
        self.owner.action("pbank:display:unknown")
        self.assertEqual(self.owner.menu, 1)
        self.owner.action("pbank:display:symbol")
        self.owner.action("pbank:display:both")
        self.owner.action("pbank:w2:next")
        first = dyn.first
        self.assertGreater(first, 1)
        self.v.feature = 3
        self.owner.prepare()
        self.assertEqual((dyn.family, dyn.display, dyn.first), (4, "symbol", 1))
        self.owner.action("pbank:w2:title:4")
        self.owner.action("pbank:source:C")
        self.assertEqual((dyn.display, dyn.source), ("symbol", "C"))
        self.assertEqual((fixed.display, fixed.source), ("both", "auto"))
        self.owner.action("pbank:w2:title:4")
        self.v.feature = 0
        self.owner.action("pbank:display:text")
        self.assertEqual((dyn.display, dyn.first, dyn.menu), ("symbol", first, None))
        self.owner.reset()
        self.owner.prepare()
        self.assertEqual(self.owner.panes[2].display, "both")
        self.assertFalse(self.sent)

    def test_partial_final_page_never_turns_backwards_after_a_resize(self):
        pool = self.owner.focus
        pool.capacity, pool.first = 24, 65510
        pool.page(1)
        self.assertEqual(pool.first, 65534)
        pool.page(1)
        self.assertEqual(pool.first, 65534)
        pool.page(-1)
        self.assertEqual(pool.first, 65510)
        pool.capacity = 48
        pool.page(1)
        self.assertEqual(pool.first, 65510)
        self.assertFalse(self.sent)

    def test_group_title_offers_no_inert_display_option(self):
        pool = self.owner.focus
        self.tap(self.draw(pool), "pbank:title:0")
        self.assertFalse(any(key.startswith("pbank:display:") for key in self.draw(pool).names))
        self.owner.action("pbank:display:symbol")
        self.assertEqual((pool.display, pool.menu), ("both", 0))
        self.assertFalse(self.sent)


if __name__ == "__main__":
    unittest.main()
