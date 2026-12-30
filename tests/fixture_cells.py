"""Recette du patch de projecteurs à cellules indépendantes, sans matériel."""
from dataclasses import replace
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ui import fixture_library as lib, fixture_qxf as q, fixture_supplement as data
from ui import profiles, sceneio, user_fixtures as user


def fixture(colors="RGBRGB", heads=()):
    presets = {"R": "Red", "G": "Green", "B": "Blue"}
    definitions = "".join(f'<Channel Name="{c}" Preset="Intensity{presets[c]}"/>' for c in presets)
    channels = "".join(f'<Channel Number="{idx}">{name}</Channel>' for idx, name in enumerate(colors))
    parts = "".join("<Head>" + "".join(f"<Channel>{i}</Channel>" for i in indices)
                    + "</Head>" for indices in heads)
    return (f'<FixtureDefinition><Manufacturer>Fixture</Manufacturer><Model>Bande</Model>'
            f'<Type>LED Bar (Pixels)</Type>{definitions}<Mode Name="Pixels">{channels}{parts}'
            f'</Mode></FixtureDefinition>').encode()


class PixelPatch(unittest.TestCase):
    def setUp(self):
        self.scan = NS(scene_done=True, revision=2, fixtures={})
        self.strip = lib.Model("Fixture", "Bande", "6 canaux", "R=1,G=2,B=3", cells=2)

    def patch(self, mode=None, name="Face 1", qty=1, fid=100, start=1, universe=1):
        return lib.proposal(self.scan, mode or self.strip, name, str(qty), str(fid), str(start), universe)

    def test_period(self):
        for heads in ((), ((3, 5, 4), (0, 2, 1))):
            sample, = q.read(fixture(heads=heads)).strips
            self.assertEqual((sample.width, sample.cells, sample.token), (6, 2, "R=1,G=2,B=3"))

    def test_skip_variations_and_shared_heads(self):
        for raw in (fixture("RGBRBG"), fixture("RGBRGBB"), fixture(heads=((0, 2, 4), (1, 3, 5))),
                    fixture(heads=((1, 2, 3), (1, 2, 3))),
                    fixture().replace(b'Name="R"', b'Name="R" Default="1"')):
            parsed = q.read(raw)
            self.assertTrue(parsed.skipped)
            self.assertFalse(parsed.modes or parsed.strips)

    @staticmethod
    def pixel_file(sequence, *, names=None, heads=()):
        keys = {"d": "IntensityDimmer", "R": "IntensityRed", "r": "IntensityRedFine",
                "G": "IntensityGreen", "g": "IntensityGreenFine", "s": "ShutterStrobeSlowFast",
                "z": "BeamZoom", "p": "PositionPan", "f": "PositionPanFine", "n": "NoFunction"}
        labels = names or list(sequence)
        assert len(sequence) == len(labels)
        defs = "".join(f'<Channel Name="{k}" Preset="{keys[c]}"/>'
                       for k, c in dict(zip(labels, sequence)).items())
        slots = "".join(f'<Channel Number="{i}">{k}</Channel>' for i, k in enumerate(labels))
        layers = "".join("<Head>" + "".join(f"<Channel>{i}</Channel>" for i in block)
                         + "</Head>" for block in heads)
        return (f'<FixtureDefinition><Manufacturer>X</Manufacturer><Model>Test</Model>'
                f'<Type>LED Bar (Pixels)</Type>{defs}<Mode Name="Cellules">{slots}{layers}'
                f'</Mode></FixtureDefinition>').encode()

    def test_pixel_fines_stay_inside_their_head(self):
        for heads in ((), ((3, 4, 5, 6), (7, 8, 9, 10))):
            m, = q.read(self.pixel_file("pfdRrGgRrGgzs", heads=heads)).strips
            self.assertEqual((m.cells, m.common, m.token, m.tail, m.width),
                             (2, "PAN=1+2,DIM=3", "R=1+2,G=3+4", "ZOOM=1,STROBE=2", 13))

    def test_endings_and_implicit_prefix(self):
        m, = q.read(self.pixel_file("sRGRGd")).strips
        self.assertEqual((m.common, m.tail, m.cells), ("STROBE=1", "DIM=1", 2))
        m, = q.read(self.pixel_file("RGRGs")).strips
        self.assertEqual((m.common, m.tail, m.cells), ("", "STROBE=1", 2))

    def test_reject_mixed_period_or_orphan_fines(self):
        for raw in (self.pixel_file("RrGRG"), self.pixel_file("RGRGRGg"),
                    self.pixel_file("RrGRrG", names=["R1","R2 Fine","G1","R2","R1 Fine","G2"]),
                    self.pixel_file("RGRGnn"), self.pixel_file("RGRGr", heads=((0,1),(2,3))),
                    self.pixel_file("RGRGs", heads=((0,1),(3,4))),
                    self.pixel_file("RGRG", heads=((0,1,2,3),))):
            with self.subTest(raw=raw[-150:]):
                source = q.read(raw)
                self.assertTrue(source.skipped)
                self.assertFalse(source.modes or source.strips)

    def test_moving_head_preserves_shared_16bit_axes_and_independent_cells(self):
        m = next(v for v in lib.strips() if v.manufacturer == "Shehds" and v.span == 97)
        self.assertEqual(m.cells, 19)
        self.assertIn(m, lib.search((m,), "lyre sheds 97ch", available=True))
        self.assertEqual(profiles.parse(m.common)["PAN"], (14, 15))
        self.assertEqual(profiles.parse(m.common)["TILT"], (16, 17))
        self.assertEqual(m.channels[21:25], ("1.R", "1.G", "1.B", "1.W"))
        arrival = self.patch(m, start=416)
        self.assertEqual(len(arrival.rows), 20)
        self.assertEqual((arrival.rows[0].end, arrival.rows[-1].end), (436, 512))
        self.assertEqual(arrival.rows[1].start, 437)
        with self.assertRaises(ValueError):
            self.patch(replace(self.strip, common="DIM=1,PAN=2"))

    def test_one_fixture_one_universe(self):
        plan = self.patch(qty=2, start=506)
        self.assertEqual([(r.ident, r.universe, r.start, r.end) for r in plan.rows],
                         [(100, 1, 506, 508), (101, 1, 509, 511), (102, 2, 1, 3), (103, 2, 4, 6)])
        self.assertEqual([r.name for r in plan.rows], ["Face 1 / 01", "Face 1 / 02", "Face 2 / 01", "Face 2 / 02"])
        self.assertTrue(plan.message(5).startswith("PATCHEDIT 2 5 INSERT "))
        self.assertEqual(self.scan.fixtures, {})

    def test_no_partial_insert(self):
        for kw in (dict(start=508), dict(start=507, qty=2, universe=32768), dict(qty=513),
                   dict(name="é"*39), dict(fid=65535), dict(mode=replace(self.strip, cells=0)),
                   dict(mode=replace(self.strip, token="DIM=1,CONTROL=2"))):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                self.patch(**kw)
        self.scan.fixtures = {101: NS(start=300, end=302, ident=101, universe=1)}
        with self.assertRaises(ValueError):
            self.patch()
        self.scan.fixtures = {50: NS(start=6, end=6, ident=50, universe=1)}
        with self.assertRaises(ValueError):
            self.patch()
        self.assertEqual(set(self.scan.fixtures), {50})

    def test_no_as_single_fixture(self):
        with self.assertRaises(ValueError):
            user._from_qxf(fixture())
        with self.assertRaises(ValueError):
            user._encode([self.strip])
        with self.assertRaises(ValueError):
            lib.prepare(self.scan, [(self.strip, "Face", 1, 1, 1)])

    def test_catalog_insertion_only(self):
        self.assertTrue(lib.strips())
        base = lib.builtins()
        complete = lib._with_supplement(base, (), lib.strips())
        self.assertEqual(len(complete), len(base)+len(lib.strips()))
        self.assertTrue(all(m.cells == 1 for m in base))
        self.assertTrue(lib.search(complete, "SHEHDS 108ch", available=True))
        self.assertFalse(lib.search(base, "SHEHDS 108ch", available=True))

    def test_all_ranges_and_roundtrips(self):
        for m, row in zip(lib.strips(), data.STRIPS, strict=True):
            with self.subTest(fields=m.fields):
                self.assertIn(row[6], data.REFERENCES)
                self.assertEqual(m.span, len(m.channels))
                self.assertEqual(m.span, m.cells * sum(profiles.span(t) for t in (m.token, m.partner) if t) +
                                 sum(profiles.span(t) for t in (m.common, m.tail) if t))
                for start in (1, 513 - m.span):
                    plan = self.patch(m, name=m.suggestion, start=start)
                    self.assertEqual(len(plan.rows), m.ids_per_unit)
                    self.assertEqual((plan.rows[0].start,plan.rows[-1].end), (start, start+m.span-1))
                    for item, actual in zip(plan.items.split(), plan.rows, strict=True):
                        role = "commun" if m.common and actual == plan.rows[0] else "cellule"
                        if m.tail and actual == plan.rows[-1]:
                            role = "fin"
                        if role == "cellule" and m.partner:
                            role += " " + actual.name[-1]
                        self.assertEqual(sceneio.library_fields(item.split("!")[1]),
                                         (actual.name, m.manufacturer, m.model, m.mode+" · "+role))
                    self.assertEqual(len({r.name for r in plan.rows}), m.ids_per_unit)
                with self.assertRaises(ValueError):
                    self.patch(m, start=514-m.span)

    def test_shared_after_pixels(self):
        tail = [m for m in lib.strips() if m.source == "OFL" and m.tail]
        self.assertGreaterEqual(len(tail), 52)
        for m in tail:
            with self.subTest(mode=m.fields):
                plan = self.patch(m, start=513-m.span)
                self.assertEqual(plan.rows[-1].start, 513-profiles.span(m.tail))
                self.assertEqual(plan.rows[-1].name, "Face 1 / F")
                self.assertEqual(plan.rows[-2].end+1, plan.rows[-1].start)
                self.assertEqual(plan.rows[-1].end, 512)
                with self.assertRaises(ValueError):
                    self.patch(replace(m, tail="CONTROL=1,CONTROL=2"))
        with self.assertRaises(ValueError):
            self.patch(replace(self.strip, tail="DIM=1"))

    def test_cold_warm_between_rgb_and_amber_uv(self):
        m = next(v for v in lib.strips() if v.model == "LED 7C-7 Silent Slim" and v.span == 7)
        self.assertEqual(m.channels, ("R", "G", "B", "1.W", "2.W", "A", "UV"))
        self.assertIn("Blanc froid puis blanc chaud", m.note)
        rows = self.patch(m, start=506, qty=2).rows
        self.assertEqual([(r.start, r.end) for r in rows[:4]], [(506,508),(509,509),(510,510),(511,512)])
        self.assertEqual([(r.universe, r.start) for r in rows[4:]], [(2,1),(2,4),(2,5),(2,6)])

    def test_twin_cct(self):
        m = next(v for v in lib.strips() if v.manufacturer == "LiteGear" and v.span == 8)
        self.assertEqual(m.channels, ("1.DIM", "1.DIM fine", "1.CCT", "1.CCT fine",
                                      "2.DIM", "2.DIM fine", "2.CCT", "2.CCT fine"))
        self.assertEqual(m.ids_per_unit, 2)

    def test_registration_includes_model_and_tail(self):
        m = next(v for v in lib.strips() if v.tail)
        with self.assertRaises(ValueError):
            self.patch(replace(m, model="Autre appareil"))
        with self.assertRaises(ValueError):
            self.patch(replace(m, tail="CONTROL=1"))

    def test_marvel_six_emitters_keep_both_whites(self):
        m = next(v for v in lib.strips() if v.model == "Marvel" and v.span == 54)
        self.assertEqual(m.ids_per_unit, 18)
        self.assertEqual(m.channels[-6:], ("9A.R", "9A.G", "9A.B", "9A.W", "9B.W", "9B.LIME"))
        rows = self.patch(m, start=459).rows
        self.assertEqual([r.name[-3:] for r in rows[:4]], ["01A","01B","02A","02B"])
        self.assertEqual([(r.start,r.end) for r in rows[-2:]], [(507,510),(511,512)])
        with self.assertRaises(ValueError):
            self.patch(replace(m, partner="R=1,G=2"))

    def test_apelabs_exact_table(self):
        modes = [m for m in (*lib.builtins(), *lib.strips()) if m.manufacturer == "Ape Labs" and m.token]
        self.assertEqual({m.span for m in modes if m.model == "Neon Tube PIX"}, {4,7,32,64,128})
        self.assertEqual({m.span for m in modes if m.model == "Marvel"}, {6,7,12,36,54})
        table = {m.model:m.channels for m in modes if m.span == 8}
        self.assertEqual(table["ApeStick"][2:6], ("B","B fine","G","G fine"))
        self.assertEqual(table["Maxi"][2:6], ("G","G fine","B","B fine"))


if __name__ == "__main__":
    unittest.main()
