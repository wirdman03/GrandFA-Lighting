"""Recette de toutes les références livrées. Sans ouverture du spectacle ni du matériel."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ui import fixture_library as lib, fixture_supplement as supplement, sceneio


class InsertEveryMode(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.all_modes = lib.with_cells(lib.builtins())
        cls.ready = lib.search(cls.all_modes, "", available=True)

    def test_selectable_without_shadow_or_duplicate(self):
        keys = [m.fields for m in self.ready]
        self.assertEqual(len(set(keys)), len(keys))
        self.assertEqual(self.ready, tuple(m for m in self.all_modes if m.token))
        self.assertTrue(any(m.cells > 1 and m.partner for m in self.ready))
        self.assertTrue(any(m.cells > 1 and m.tail for m in self.ready))
        self.assertTrue(any(not m.token for m in self.all_modes))

    def test_every_record_has_a_public_source(self):
        for row in (*supplement.MODES, *supplement.STRIPS):
            with self.subTest(fixture=row[:3]):
                self.assertTrue(row[5])
                self.assertTrue(supplement.REFERENCES[row[6]].startswith("https://"))

    def test_relative_layout_and_scene_labels_at_both_universe_edges(self):
        scan = SimpleNamespace(scene_done=True, revision=17, fixtures={})
        for m in self.ready:
            with self.subTest(fixture=m.fields):
                self.assertEqual(len(m.channels), m.span)
                self.assertTrue(1 <= m.span <= 512)
                for first in {1, 513-m.span}:
                    plan = lib.proposal(scan, m, m.suggestion, "1", "101", f"1.{first:03d}", 1)
                    self.assertEqual(len(plan.rows), m.ids_per_unit)
                    self.assertEqual(plan.rows[-1].end, first+m.span-1)
                    self.assertTrue(plan.message(25).startswith("PATCHEDIT 17 25 INSERT "))
                    self.assertLessEqual(len(plan.items), 59991)
                    packets = plan.items.split()
                    self.assertEqual(len(plan.rows), len(packets))
                    next_address = first
                    for i, (row, packet) in enumerate(zip(plan.rows, packets)):
                        self.assertEqual((row.ident, row.universe, row.start), (101+i, 1, next_address))
                        location, metadata = packet.split("!")
                        self.assertEqual(location.split(":"), row.parts(False))
                        name, make, model, mode = sceneio.library_fields(metadata)
                        self.assertEqual((name, make, model), (row.name, *m.key))
                        self.assertTrue(mode == m.mode or mode.startswith(m.mode+" · "))
                        next_address = row.end + 1
                with self.assertRaises(ValueError):
                    lib.proposal(scan, m, m.suggestion, "1", "101", f"1.{514-m.span:03d}", 1)
        self.assertEqual(scan.fixtures, {})

    def test_excluded_rows_never_build_a_patch(self):
        scan = SimpleNamespace(scene_done=True, revision=4, fixtures={})
        for m in self.all_modes:
            if not m.token:
                with self.assertRaises(ValueError):
                    lib.proposal(scan, m, "Lampe", "1", "1", "1.001", 1)

    def test_search_terms_do_not_change_identities(self):
        for query, model, width in (("Sheds Alloy 18×18W 6 canaux", "LED Flat Par 18x18W", 6),
                                    ("SHEHDS lyre 60W 11ch", "LED Spot 60W", 11),
                                    ("CLZW300 15ch", "ZENIT W300", 15)):
            result = lib.search(self.ready, query)
            self.assertEqual([(m.model, m.span) for m in result], [(model, width)])
        self.assertFalse(lib.search(self.ready, "Alloy 18x18W", fields=("Manuf.",)))

    def test_shehds_different_menu_modes_same_footprint(self):
        rows = {(m.model, m.mode): m.channels for m in self.ready if m.manufacturer == "Shehds"}
        warm = "COB Par 200W Cool & Warm White"
        self.assertEqual(rows[warm, "6 CH · Nod1"], ("DIM", "AUX1", "AUX2", "STROBE", "AUX3", "AUX4"))
        self.assertEqual(rows[warm, "6 CH · Nod2"], ("DIM", "STROBE", "AUX3", "AUX4", "AUX1", "AUX2"))
        self.assertEqual(rows[warm, "2 CH · d001"], ("1.W", "2.W"))
        self.assertEqual(rows["Waterproof LED Par 18x18W RGBWA+UV", "6 CH · B001"],
                         rows["Waterproof LED Par 7x18W RGBWA+UV", "6 CH · d001"])
        self.assertEqual(rows["180W Beam Moving Head", "15 CH"][-4:],
                         ("AUX1", "FROST", "FOCUS", "CONTROL"))
        self.assertEqual(rows["Waterproof Floodlight 44x10W RGBW", "44 CH · 11 blocs RGBW"][40:],
                         ("11.R", "11.G", "11.B", "11.W"))
        self.assertEqual(rows["LED Spot 60W", "11-channel"][4:8],
                         ("COLOR", "GOBO", "STROBE", "DIM"))


if __name__ == "__main__":
    unittest.main()
