"""Vérifications locales de l'accueil, sans interface, journal utilisateur ni moteur."""
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ui import brand, desk_welcome, live_save, show_recent as recent, show_launch, startup, surface_views


class Setting:
    directory = object()

    def __init__(self):
        self.raw = None

    def read(self):
        return self.raw

    def publish(self, data, original):
        if self.raw != original:
            raise ValueError("Liste modifiée ailleurs")
        self.raw = data


def plan(i, parent=ROOT):
    return show_launch.Opening(startup.Directory(parent / f"Régie {i}", 1, i), "SHOW", (1, i, 17, 1, 2))


class Welcome(unittest.TestCase):
    def test_recent_search_matches_parent_and_name_before_and_after_sort(self):
        from ui.backup_view import RecentBar
        bar = object.__new__(RecentBar)
        bar.page = NS(accept=lambda name: True)
        a = plan(1, ROOT / "Tournée")
        b = plan(2, ROOT / "Studio")
        bar.preference = NS(entries=(b,a))
        for order in (None, ("name",False), ("date",True), ("size",False)):
            for word, target in (("tournee",a),("régie 2",b),("studio",b)):
                rows = bar.rows(word,order)
                self.assertEqual([item.path for item in rows],[target.folder.path])
        self.assertEqual(bar.rows("absent",None),())

    def test_fit(self):
        for width, height, size in ((914, 598, 864), (1280, 750, 1184), (1800, 1080, 1671),
                                    (1160, 930, 864), (1200, 700, 864), (830, 600, 0)):
            fits = desk_welcome.fitting(width, height)
            self.assertEqual(fits[0][0] if fits else 0, size)
        for w, h, file in desk_welcome.SIZES:
            with (ROOT / "ui" / file).open("rb") as stream:
                header = stream.read(24)
            self.assertEqual(header[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual((int.from_bytes(header[16:20], "big"), int.from_bytes(header[20:24], "big")), (w, h))
            self.assertNotIn((w, h, file), desk_welcome.fitting(w, h + desk_welcome.FOOT - 1))

    def test_wordmark_aspect(self):
        self.assertIsNone(brand.step_for(brand.WORD, 20, 100))
        for w, h in ((152, 46), (141, 33), (174, 49)):
            n = brand.step_for(brand.WORD, w, h)
            self.assertLessEqual((1672+n-1)//n, w)
            self.assertLessEqual((492+n-1)//n, h)

    def test_intro_only_once_manual_replay_allowed(self):
        root = NS()
        h = NS(closed=False, choosing=False, win=NS(_root=lambda: root))
        with patch.object(desk_welcome, "LaunchScreen") as intro:
            for _ in range(2):
                desk_welcome.show(h, automatic=True)
                h._welcome = None
            intro.assert_called_once_with(h, True)
            desk_welcome.show(h)
            desk_welcome.show(h)
            self.assertEqual(intro.call_count, 2)
            self.assertEqual(intro.return_value.open.call_count, 2)

    def test_v1_read_and_v2_migration(self):
        pref = recent.Recent(Setting(), None, False, None).toggle().promote(plan(1))
        doc = json.loads(pref._raw)
        doc.pop("others")
        doc["version"] = 1
        old = json.dumps(doc).encode()
        old_pref = recent.Recent(pref._setting, old, *recent._decode(old))
        self.assertEqual(old_pref.entries, (plan(1),))
        pref._setting.raw = old
        new = old_pref.promote(plan(2))
        self.assertEqual(new.entries, (plan(2), plan(1)))
        self.assertEqual(json.loads(pref._setting.raw)["version"], 2)
        self.assertEqual(new.promote(plan(1)).entries, (plan(1), plan(2)))

    def test_bounded_dedup_duplicate_stamp_and_forget(self):
        pref = recent.Recent(Setting(), None, False, None).toggle()
        for i in range(1, 65):
            pref = pref.promote(plan(i))
        self.assertTrue(1 < len(pref.entries) <= recent.MAX_SHOWS)
        self.assertLessEqual(len(pref._raw), recent.LIMIT)
        self.assertEqual(pref.last, plan(64))
        self.assertIs(pref.promote(plan(64)), pref)
        pref = pref.forget(plan(63))
        self.assertNotIn(plan(63), pref.entries)
        self.assertEqual(pref.last, plan(64))
        self.assertFalse(pref.toggle().entries)
        with self.assertRaises(ValueError):
            pref.promote(plan(12))

    def test_long_paths_do_not_overflow(self):
        pref = recent.Recent(Setting(), None, False, None).toggle()
        for i in range(1, 50):
            pref = pref.promote(plan(i, ROOT / ("A" * 170) / ("Z" * 160)))
        self.assertTrue(1 < len(pref.entries) < recent.MAX_SHOWS)
        self.assertLessEqual(len(pref._raw), recent.LIMIT)

    def test_reject_malformed_or_ambiguous_history(self):
        pref = recent.Recent(Setting(), None, False, None).toggle().promote(plan(1))
        doc = json.loads(pref._raw)
        item = doc["last"]
        for fields in (dict(others=[item]), dict(others=[dict(item, folder=str(ROOT / "alias"))]),
                       dict(others=[dict(item, inode=99)]), dict(others=[True]), dict(version=1),
                       dict(version=3), dict(others=[] , enabled=False), dict(others=[None]*64),
                       dict(last=None, others=[item]), dict(others=[dict(item, folder="../test")])):
            with self.assertRaises(ValueError):
                recent._decode(json.dumps({**doc, **fields}).encode())

    def test_explicit_library_import_preserves_current_and_excludes_alternates(self):
        old = recent.Recent(Setting(), None, False, None).toggle().promote(plan(1))
        rows = [NS(primary=(i != 3), path=plan(i).folder.path, identity=(1, i), stamp=plan(i).stamp)
                for i in (1, 2, 2, 3)]
        with patch.object(Path, "stat", side_effect=AssertionError("No rescan")):
            pref = old.add_library(rows)
            self.assertEqual(pref.entries, (plan(1), plan(2)))
            self.assertIs(pref, pref.add_library(rows))

    def test_manual_receipt_must_be_current_and_correlated(self):
        pref = recent.Recent(Setting(), None, False, None).toggle()
        index = recent.SaveIndex(pref, plan(1).folder)
        proc = NS(poll=lambda: None)
        desk = NS(directory=plan(1).folder.path, proc=proc, shared=True, closing=False, lost=False)
        with patch.object(recent.SaveIndex, "saved") as saved:
            index.receive(desk, "OK SAVE revision=2")
            for invalid in ("OK SAVE revision=02", "OK SAVE revision=2 extra", "OK SAVE",
                            "OK SAVE revision=18446744073709551616", "ERR erreur"):
                index.sent(desk)
                index.receive(desk, invalid)
                index.receive(desk, "OK SAVE revision=3")
            with patch.object(recent.time, "monotonic", side_effect=(0, 22)):
                index.sent(desk)
                index.receive(desk, "OK SAVE revision=4")
            saved.assert_not_called()
            index.sent(desk)
            index.receive(desk, "OK STATUS")
            index.receive(desk, "OK SAVE revision=5")
            index.receive(desk, "OK SAVE revision=5")
            saved.assert_called_once_with(desk, proc)

    def test_live_save_only_for_our_confirmed_write(self):
        for state, current, changes in (("SAVED", 8, 1), ("FAILED", 8, 0), ("SAVED", 9, 0)):
            sent = []
            desk = NS(proc=NS(resumed=False, poll=lambda: None), dispatch=sent.append,
                      note=Mock(), recent_saves=Mock())
            follow = live_save.LiveSave(desk, Mock())
            def respond(ticket, stage, rev, now):
                tag = follow._pending.tag
                follow.receive(f"OK LIVESAVE #{tag} ticket={ticket} state={stage} revision={rev} current={now}")
            follow.start()
            respond(1, "IDLE", 0, 8)
            respond(2, "WRITING", 8, 8)
            desk.recent_saves.saved.assert_not_called()
            follow._send("follow")
            respond(2, state, 8, current)
            self.assertEqual(desk.recent_saves.saved.call_count, changes)
            follow.check()
            respond(2, state, 8, current)
            self.assertEqual(desk.recent_saves.saved.call_count, changes)

    def test_unset_is_not_a_previous_opt_out_and_never_overwrites_one(self):
        state = Setting()
        first = recent.Recent(state, None, True, None)
        refused = first.toggle()
        self.assertFalse(refused.enabled)
        self.assertIsNone(recent.SaveIndex.for_result(refused, ("show", ROOT)))
        with self.assertRaises(ValueError):
            first.promote(plan(2))
        self.assertEqual(state.raw, refused._raw)
        self.assertFalse(recent._decode(state.raw)[0])

    def test_save_relaunch_rotation_cancel_and_no_automatic_access(self):
        place = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(place.rmdir)
        show = place / "Lumières"
        show.mkdir()
        self.addCleanup(show.rmdir)
        for path in (place / "show-recent.json", place / "show-recent.lock", show / "show.journal"):
            self.addCleanup(path.unlink, missing_ok=True)
        with patch.object(surface_views, "default_path", return_value=place / "views.json"):
            pref = recent.Recent.read()
            self.assertTrue(pref.enabled)
            self.assertFalse((place / "show-recent.json").exists())
            self.assertIs(type(pref.track(plan(1))), show_launch.Opening)
            index = recent.SaveIndex.for_result(pref, ("show", show))
            proc, notes = NS(poll=lambda: None), []
            desk = NS(directory=show, proc=proc, shared=True, closing=False, lost=False, note=notes.append)
            self.assertFalse(recent.Recent.read().entries)
            primary = show / "show.journal"
            index.sent(desk)
            primary.write_bytes(b"test")
            index.receive(desk, "OK SAVE revision=1")
            with patch.object(startup.Directory, "inspect", side_effect=AssertionError("No volume access")):
                first = recent.Recent.read()
                self.assertEqual(first.last.folder.path, show)
            self.assertEqual(first.recall().verify(), show)
            primary.write_bytes(b"another")
            self.assertIsNone(first.recall())
            index.saved(desk, NS())
            self.assertEqual(first._raw, recent.Recent.read()._raw)
            index.saved(desk, proc)
            second = recent.Recent.read()
            self.assertEqual(len(second.entries), 1)
            self.assertEqual(second.recall().verify(), show)
            self.assertNotEqual(first._raw, second._raw)
            with self.assertRaises(ValueError):
                first.recall()
            second.toggle()
            disabled = recent.Recent.read()
            self.assertFalse(disabled.enabled)
            self.assertIsNone(recent.SaveIndex.for_result(disabled, ("show", show)))
            index.saved(desk, proc)
            self.assertIn("non actualisée", notes[-1])
            self.assertFalse(recent.Recent.read().entries)
            self.assertEqual(primary.read_bytes(), b"another")


if __name__ == "__main__":
    unittest.main()
