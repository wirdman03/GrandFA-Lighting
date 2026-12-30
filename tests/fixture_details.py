"""Gestes et rendu logique de la fiche DMX, sans démarrer le pupitre."""
from dataclasses import replace
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ui import fixture_add, fixture_form as form, fixture_library as lib, surface_paint


class Measure:
    """Estimation pour exercer le retour à la ligne, sans connaître les fontes de l’hôte."""
    def __init__(self, size, bold):
        self.size, self.bold = size, bold

    def measure(self, text):
        return sum(.34 if c in " .!iIltf" else .88 if c in "MW" else .59 for c in str(text)) * self.size


class Paper(surface_paint.Paint):
    def __init__(self):
        self.hot, self.names, self.tape = [], {}, []
        self.scale = 1

    def begin(self, width, height):
        super().begin(width, height)
        self.tape.clear()

    def face(self, size, bold=False, mono=False):
        return Measure(size, bold)

    def _put(self, typ, points, **attrs):
        self.tape.append((typ, points, attrs))
        self.index += 1


def page(items, query=""):
    panel = object.__new__(fixture_add.FixtureAdd)
    panel.paint = Paper()
    panel.canvas = NS(focus_set=lambda: None)
    area = {}
    panel.entry = NS(focus_set=lambda: None, place_forget=area.clear, place=area.update, area=area)
    panel.vars = {key:NS(get=lambda value=val: value)
                  for key, val in dict(filter=query, name="", fid="1", qty="1", patch="").items()}
    panel.request = lambda: None
    panel.job = NS(valid=lambda: True, plan=None, error="", pending=False)
    panel.fields, panel.fold, panel.brands, panel.counts = set(lib.FILTERS), set(), {}, {}
    panel.desk = NS(open_rdm=None, open_user_fixture=None)
    panel.field, panel.error, panel.universe = "filter", "", 1
    panel.available, panel.current, panel.keyboard, panel.shift = True, False, False, False
    panel.refilter = panel.refresh = panel.closed = False
    panel.first = panel.index = panel.detail_first = panel.detail_limit = 0
    panel.mode = panel.details = panel.plan = panel.picker = None
    panel.catalog = NS(shown=False, pending=False, options=NS(value=NS(auto=False)))
    panel.models = lib.group_models(items)
    panel.collapse()
    return panel


class Details(unittest.TestCase):
    def setUp(self):
        warning = lib.warning
        self.addCleanup(setattr, lib, "warning", warning)
        lib.warning = lambda: ""
        self.items = lib.search(lib._with_supplement(lib.builtins(), (), lib.strips()),
                                "Shehds", available=True)

    def test_read_only_and_back(self):
        panel = page(self.items)
        panel.index = next(i for i, item in enumerate(panel.visible) if item.span == 108)
        original = panel.chosen
        panel.action("detail")
        self.assertIs(panel.details, original)
        form.draw(panel, 754, 478)
        self.assertGreater(panel.detail_limit, 0)
        self.assertEqual(panel.entry.area, {})
        panel.action("next")
        self.assertGreater(panel.detail_first, 0)
        for action in ("select", "please", "user:new", "apply", "rdm", "import", "row:1"):
            panel.action(action)
        self.assertIsNone(panel.plan)
        self.assertIsNone(panel.mode)
        panel.wheel(100)
        self.assertEqual(panel.detail_first, panel.detail_limit)
        form.draw(panel, 754, 478)
        self.assertTrue(any(a.get("text") == "108" for _, _, a in panel.paint.tape))
        panel.action("cancel")
        self.assertIsNone(panel.details)
        self.assertIs(panel.chosen, original)
        form.draw(panel, 754, 478)
        self.assertGreater(panel.entry.area["width"], 0)

    def test_all_addresses_including_fine_and_reserved(self):
        for model in [*self.items, lib.Model("Test", "A", "Contrôle", "DIM=1+3,RESERVED=512")]:
            for count in (3, 6):
                rows = form.detail_rows(model, Measure(14, True), 663, count)
                actual = [row for kind, values in rows if kind=="channels" for row in values]
                self.assertEqual(actual, list(enumerate(model.channels, 1)))

    def test_hidden_during_submission(self):
        v = page(self.items)
        v.job.plan = object()
        v.action("detail")
        self.assertIsNone(v.details)
        form.draw(v, 914, 598)
        self.assertNotIn("detail", v.paint.names)

    def test_focus_on_back_only_when_mapped_in_same_window(self):
        v = page(self.items)
        calls = []
        v.win = NS(focus_get=lambda: v.canvas)
        v.entry.focus_set = lambda: calls.append("field")
        v.entry.winfo_ismapped = lambda: False
        v.action("detail")
        v.action("detail:back")
        self.assertTrue(v.restore_entry)
        v.restore_focus()
        self.assertEqual(calls, [])
        v.entry.winfo_ismapped = lambda: True
        v.restore_focus()
        self.assertEqual(calls, ["field"])
        v.win.focus_get = lambda: None
        v.restore_focus()
        self.assertEqual(calls, ["field"])

    def test_interactive_targets_in_frame(self):
        for w, h in ((754, 478), (914, 598), (1220, 738), (1492, 830)):
            v = page(self.items, "Shehds")
            for action in ("", "detail", "next", "detail:back"):
                if action:
                    v.action(action)
                form.draw(v, w, h)
                self.assertIn("cancel", v.paint.names)
                self.assertIn("detail:back" if v.details else "detail", v.paint.names)
                for (left, top, right, bottom), name, _ in v.paint.hot:
                    self.assertTrue(0 <= left < right <= w and 0 <= top < bottom <= h, (name,w,h))
                self.assertIsNone(v.paint.hit(85, 12)[0])
                self.assertEqual(v.paint.hit(w-23, 18)[0], "cancel")
                if v.details:
                    self.assertNotIn("apply", v.paint.names)
                    self.assertNotIn("select", v.paint.names)

    def test_no_ellipsis_in_notes(self):
        face = Measure(14, True)
        for text in ("Changement au noir " * 44, "W" * 1024):
            lines = list(form.lines_for(text, face, 651))
            self.assertEqual("".join(lines).replace(" ", ""), text.replace(" ", ""))
            self.assertTrue(all(face.measure(line) <= 651 for line in lines))

    def test_unavailable_reason_is_readable(self):
        mode = replace(self.items[0], token="", note="Affectation à vérifier", unavailable=9)
        v = page([mode])
        v.action("detail")
        self.assertIn(("error", mode.note), form.detail_rows(v.details, Measure(14, True), 650, 3))


if __name__ == "__main__":
    unittest.main()
