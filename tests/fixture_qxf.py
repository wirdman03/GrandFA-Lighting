"""Aperçus QXF et GDTF en mémoire, sans écriture ni pupitre."""
from io import BytesIO
from zipfile import ZipFile
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from contextlib import contextmanager

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ui import fixture_library as lib, fixture_qxf as q, profiles, user_fixtures as user

DIM = '<Channel Name="Master" Preset="IntensityMasterDimmer"/>'
PAN = '<Channel Name="Pan" Preset="PositionPan"/>'
LOW = '<Channel Name="Pan fine" Preset="PositionPanFine"/>'
EMPTY = '<Channel Name="Unused" Preset="NoFunction"/>'
REGULAR = '<Channel Name="Prism"><Group Byte="0">Prism</Group></Channel>'
ALIAS = ('<Channel Name="Switch"><Capability Min="0" Max="255">'
         '<Alias Mode="One" Channel="Master" With="Pan"/></Capability></Channel>')


@contextmanager
def memory(collection, data):
    saved = user.LocalSetting
    source = SimpleNamespace(value=data)
    published = []
    try:
        user.LocalSetting = lambda path, limit: SimpleNamespace(path=path, read=lambda: source.value)
        collection._publish = published.append
        yield source, published
    finally:
        user.LocalSetting = saved
        del collection._publish


def layout(*keys, name="Mode"):
    return (f'<Mode Name="{name}">' +
            ''.join(f'<Channel Number="{i}">{key}</Channel>' for i, key in enumerate(keys)) +
            '</Mode>')


def doc(channels=DIM, modes=layout("Master"), name="Studio 1", kind="Moving Head"):
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE FixtureDefinition>\n'
            '<FixtureDefinition xmlns="http://www.qlcplus.org/FixtureDefinition">'
            f'<Manufacturer>Atelier</Manufacturer><Model>{name}</Model><Type>{kind}</Type>'
            f'{channels}{modes}</FixtureDefinition>').encode()


def paired():
    return doc(DIM+PAN+LOW+EMPTY+REGULAR,
               layout("Pan", "Master", "Pan fine", "Prism", "Unused", name="5 CH") +
               layout("Pan fine", "Master", name="Octet isolé"))


class Conversion(unittest.TestCase):
    def test_pair_and_footprint(self):
        fixture = q.read(paired())
        self.assertEqual(len(fixture.modes), 1)
        self.assertEqual(fixture.skipped[0][0], "Octet isolé")
        mode, = fixture.modes
        self.assertEqual(profiles.parse(mode.token), {"PAN": (1, 3), "DIM": (2,), "PRISM": (4,)})
        self.assertTrue(mode.token.endswith(",RESERVED=5"))
        entry, = user._from_qxf(paired())[0]
        self.assertEqual(user._decode(user._encode((entry,)), set()), (entry,))
        scan = SimpleNamespace(scene_done=True, revision=1, fixtures={})
        self.assertEqual(lib.prepare(scan, [(entry, "Cour", 1, 1, 508)]).rows[0].end, 512)
        with self.assertRaises(ValueError):
            lib.prepare(scan, [(entry, "Cour", 1, 1, 509)])

    def test_named_groups_and_zero_based_positions(self):
        channels = ('<Channel Name="Intensity"><Group Byte="0">Intensity</Group></Channel>'
                    '<Channel Name="Splash"><Group Byte="0">Colour</Group></Channel>'
                    '<Channel Name="Tilt"><Group Byte="0">Tilt</Group></Channel>'
                    '<Channel Name="Tilt LSB"><Group Byte="1">Tilt</Group></Channel>')
        fixture = q.read(doc(channels, layout("Intensity", "Splash", "Tilt", "Tilt LSB")))
        mode, = fixture.modes
        self.assertEqual(mode.token, "DIM=1,AUX1=2,TILT=3+4")
        self.assertIn("AUX1=Splash", mode.detail)

    def test_virtual(self):
        colors = ["Red", "Green", "Blue"]
        channels = ''.join(f'<Channel Name="{x}" Preset="Intensity{x}"/>' for x in colors)
        mode, = q.read(doc(channels, layout(*colors))).modes
        self.assertEqual(mode.token, "R=1,G=2,B=3")
        self.assertIn("virtuel", mode.detail)

    def test_hue_and_saturation_are_raw_with_a_unique_dimmer(self):
        hue = '<Channel Name="Hue" Preset="IntensityHue"/>'
        fine = '<Channel Name="Hue Fine" Preset="IntensityHueFine"/>'
        sat = '<Channel Name="Sat" Preset="IntensitySaturation"/>'
        value = '<Channel Name="V" Preset="IntensityValue"/>'
        profile, = q.read(doc(hue+fine+sat+value, layout("Hue", "Sat", "Hue Fine", "V"))).modes
        self.assertEqual(profile.token, "AUX1=1+3,AUX2=2,DIM=4")
        self.assertIn("teinte", profile.detail)
        self.assertNotIn("virtuel", profile.detail)
        for block in (layout("Hue", "V"), layout("V"), layout("Hue", "Sat", "V", "Master")):
            self.assertTrue(q.read(doc(hue+sat+value+DIM, block)).skipped)

    def test_indigo_needs_an_actual_dimmer(self):
        blue = '<Channel Name="Blue" Preset="IntensityBlue"/>'
        indigo = '<Channel Name="Indigo" Preset="IntensityIndigo"/>'
        x = q.read(doc(blue+indigo+DIM, layout("Blue", "Indigo", "Master")))
        self.assertEqual(x.modes[0].token, "B=1,AUX1=2,DIM=3")
        self.assertTrue(q.read(doc(blue+indigo, layout("Blue", "Indigo"))).skipped)

    def test_reject_dynamic(self):
        for data in (doc(DIM+ALIAS, layout("Master", "Switch")),
                     doc(DIM+LOW, layout("Master", "Pan fine")),
                     doc(PAN, layout("Pan")),
                     doc(DIM, layout("Master", "Master")),
                     doc(DIM+EMPTY, layout("Master", "Unused", name="4 CH")),
                     doc(DIM, layout("Unknown")),
                     doc(DIM+PAN, layout("Pan", "Master").replace('Number="1"', 'Number="0"')),
                     doc(DIM+PAN, layout("Pan", "Master").replace('Number="1"', 'Number="2"')),
                     doc(DIM+PAN, layout("Pan", "Master").replace('Number="1"', 'Number="512"'))):
            with self.subTest(example=data[-140:]), self.assertRaises(ValueError):
                user._from_qxf(data)

    def test_reject_unsafe(self):
        for payload in ('<Capability Min="0" Max="255" Preset="ResetAll"/>',
                        '<Capability Min="0" Max="8">Lamp on</Capability>',
                        '<Capability Min="0" Max="30">Auto program</Capability>',
                        '<Capability Min="300" Max="310">No function</Capability>',
                        '<Capability Min="1" Max="255">Laser</Capability>'):
            node = '<Channel Name="Control"><Group Byte="0">Maintenance</Group>'+payload+'</Channel>'
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                user._from_qxf(doc(DIM+node, layout("Master", "Control")))
        for data in (doc(kind="Laser"), doc(name="Smoke 22"), doc(kind="Fan"),
                     doc(name="Flame FX"), doc(name="Confetti Projector")):
            with self.assertRaises(ValueError):
                q.read(data)

    def test_reject_ambiguous_file(self):
        for raw in (b"", b"<bad", doc().replace(b"</Model>", b"</Model><Model>Y</Model>"),
                    doc(DIM+PAN.replace('Name="Pan"', 'Name="Master"')),
                    doc(modes=layout("Master")+layout("Master")),
                    doc().replace(b"www.qlcplus.org", b"test.invalid"),
                    doc().replace(b"FixtureDefinition>", b'FixtureDefinition SYSTEM "file:///dev/null">', 1),
                    b"\xef\xbb\xbf<!ENTITY x 'a'>"+doc(), b"x"*1_500_001):
            with self.assertRaises(ValueError):
                q.read(raw)

    def test_color_presets_are_not_reset_commands(self):
        wheel = ('<Channel Name="Color"><Group Byte="0">Colour</Group>'
                 '<Capability Min="0" Max="255">Color macro presets</Capability></Channel>')
        m, = q.read(doc(DIM+wheel, layout("Master", "Color"))).modes
        self.assertEqual(m.token, "DIM=1,COLOR=2")

    def test_identical_channel_record_can_be_shared(self):
        a, = q.read(doc(DIM+DIM)).modes
        self.assertEqual(a.token, "DIM=1")

    def test_specific_monochrome_luminaires_only(self):
        fixture = doc(name="F2 T PO", kind="Dimmer")
        with self.assertRaises(ValueError):
            q.read(fixture)
        self.assertEqual(q.read(fixture.replace(b"Atelier", b"Cameo")).modes[0].token, "DIM=1")
        with self.assertRaises(ValueError):
            q.read(doc(name="Multi", kind="Dimmer"))

    def test_asterisk_does_not_hide_a_second_mode(self):
        fixture = q.read(doc(modes=layout("Master", name="1*-Channel") +
                             layout("Master", name="1-Channel")))
        self.assertEqual(len({q.identity(m.name) for m in fixture.modes}), 2)

    def test_local_preview_changes_no_show(self):
        inbox = Path(__file__).resolve().with_name("paper.QXF")
        collection = user.Library((), path=inbox.with_suffix(".json"))
        collection.ready = True
        with memory(collection, paired()) as (read, published):
            incoming = collection.preview_import(inbox)
            self.assertFalse(published)
            self.assertTrue(incoming.skipped)
            self.assertFalse(incoming.conflicts)
            self.assertEqual(collection.import_profiles(incoming, incoming.entries), incoming.entries)
            self.assertEqual(published, [incoming.entries])
            with self.assertRaises(ValueError):
                collection._transfer(inbox)

    def test_no_overwrite_or_changed_input(self):
        inbox = Path(__file__).resolve().with_name("q.qxf")
        collection = user.Library((), path=inbox.with_suffix(".json"))
        collection.ready = True
        with memory(collection, paired()) as (read, published):
            collection.entries = user._from_qxf(paired())[0]
            incoming = collection.preview_import(inbox)
            self.assertEqual(incoming.conflicts, frozenset(incoming.entries))
            with self.assertRaises(ValueError):
                collection.import_profiles(incoming, incoming.entries)
            collection.entries = ()
            clean = collection.preview_import(inbox)
            read.value = doc()
            with self.assertRaises(ValueError):
                collection.import_profiles(clean, clean.entries)
            self.assertFalse(published)


def fixture_archive(*, manufacturer="Atelier", scene=False, ambiguous=False):
    def channel(attribute, offset):
        return (f'<DMXChannel Geometry="Base" Offset="{offset}" DMXBreak="1">'
                f'<LogicalChannel Attribute="{attribute}"><ChannelFunction Attribute="{attribute}" '
                'DMXFrom="0/1"/></LogicalChannel></DMXChannel>')

    def patch(name, body):
        return (f'<DMXMode Name="{name}" Geometry="Base"><DMXChannels>{body}</DMXChannels>'
                '</DMXMode>')

    dim = channel("Dimmer", 1)
    modes = (patch("Base 1 CH", dim) + patch("Pan fin", dim + channel("Pan", "6,3"))
             + patch("Inconnu", channel("TestSansRole", 1)))
    if ambiguous:
        modes += patch("BASE 1 CH", dim)
    xml = (f'<GDTF DataVersion="1.2"><FixtureType Name="PAR été" Manufacturer="{manufacturer}">'
           '<Geometries><Geometry Name="Base"/></Geometries>'
           f'<DMXModes>{modes}</DMXModes></FixtureType></GDTF>')
    stream = BytesIO()
    with ZipFile(stream, "w") as z:
        z.writestr("description.xml", xml)
        if scene:
            z.writestr("GeneralSceneDescription.xml", b"<GeneralSceneDescription/>")
    return stream.getvalue()


class PersonalGDTF(unittest.TestCase):
    def test_selection_of_simple_modes_preserves_offsets(self):
        path = Path(__file__).resolve().with_name("maquette.GDTF")
        collection = user.Library((), path=path.with_suffix(".json"))
        collection.ready = True
        with memory(collection, fixture_archive()) as (_, published):
            preview = collection.preview_import(path)
            self.assertEqual(preview.format_name, "GDTF")
            self.assertEqual([m.mode for m in preview.entries], ["Base 1 CH", "Pan fin"])
            self.assertEqual([name for name, _ in preview.skipped], ["Inconnu"])
            self.assertFalse(published)
            chosen = preview.entries[1:]
            self.assertEqual(profiles.parse(chosen[0].token)["PAN"], (6, 3))
            self.assertEqual(user._decode(user._encode(chosen), set()), chosen)
            collection.import_profiles(preview, chosen)
            self.assertEqual(published, [chosen])
            with self.assertRaises(ValueError):
                collection._transfer(path)

    def test_reject_scene_and_missing_maker(self):
        for raw in (fixture_archive(scene=True), fixture_archive(manufacturer=""), b""):
            with self.assertRaises(ValueError):
                user._from_gdtf(raw)

    def test_duplicate_names_never_pick_one_arbitrarily(self):
        rows, skipped = user._from_gdtf(fixture_archive(ambiguous=True))
        self.assertEqual([row.mode for row in rows], ["Pan fin"])
        self.assertEqual({name for name, _ in skipped}, {"Inconnu", "Base 1 CH", "BASE 1 CH"})

    def test_change_after_approval_requires_fresh_preview(self):
        path = Path(__file__).resolve().with_name("maquette.gdtf")
        collection = user.Library((), path=path.with_suffix(".json"))
        collection.ready = True
        with memory(collection, fixture_archive()) as (read, published):
            preview = collection.preview_import(path)
            read.value = fixture_archive(manufacturer="Autre")
            with self.assertRaises(ValueError):
                collection.import_profiles(preview, preview.entries)
            self.assertFalse(published)


if __name__ == "__main__":
    unittest.main()
