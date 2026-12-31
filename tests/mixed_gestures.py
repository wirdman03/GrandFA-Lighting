"""Colour picker, names and keyboard syntax without a device, a Tk root or a port."""
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT/"tests")]
from surface_pool_display import Drawing
from ui import surface_book as book, surface_color as color
from ui.surface_programmer import translate_programmer as parse


class Keyboard(unittest.TestCase):
    def test_group_order_and_type_are_unambiguous(self):
        for line in ("Group 91 + 92", "Group 91+Group 92", "g 91 + g 92"):
            self.assertEqual(parse(line), "BATCH GROUP 91 ; GROUP 92 ADD")
        self.assertEqual(parse("Group 91 + Fixture 101 Thru 104"),
                         "BATCH GROUP 91 ; SELECT ADD 101 THRU 104")
        self.assertEqual(parse("Group 91 + 92 - 93 + F 7 + 8 - Group 101 At 50"),
                         "BATCH GROUP 91 ; GROUP 92 ADD ; GROUP 93 REMOVE ; "
                         "SELECT ADD 7 8 ; GROUP 101 REMOVE ; SET DIM 32768")
        self.assertIsNone(parse("GROUP 91"))
        for bad in ("G 91 + 0", "Group 2 + 3.2", "Group 2 + Fixture - Group 3",
                    "Group 1 + + 2", "G 1+2 Thru 4", "G 91 + 92 ; CLEAR", "G 1" + "+2" * 64):
            with self.assertRaises(ValueError, msg=bad):
                parse(bad)

    def test_attribute_is_strict_and_does_not_replace_dimmer(self):
        self.assertEqual(parse('Attribute "Pan" At 40'),"SET PAN 26214")
        self.assertEqual(parse('Attribute Tilt At 10 Thru 90'),"SET TILT 6554 THRU 58982")
        self.assertEqual(parse('Attribute Dimmer At 50'),"SET DIM 32768")
        for text in ('Attribute "Pan" At -1','Attribute "" At 1','Attribute Blue 9 At 3',
                     'Attribute Pan At 101', 'Attribute Pan At 1;CLEAR','Attribute "Pan At 20'):
            with self.assertRaises(ValueError, msg=text):
                parse(text)

    def test_gel_identity_exact_names_and_all_manufacturer_keys(self):
        for text, code in (("Lee 106","L106"), ('"LEE Filters" 106',"L106"),
                           ("Lee Filters 192","L192"), ("LEE Primary Red","L106"),
                           ("LEE Mauve","L126"), ("Pastels 106","106"),
                           ("Poudré","106"), ("GrandFA 008","008"),
                           ("Rosco 80","R80"), ("R27","R27")):
            self.assertEqual(book.gel(text).code,code)
            self.assertEqual(parse("At Gel "+text),"SET MIX "+" ".join(map(str, book.BY_REF[code].rgb)))
        self.assertNotEqual(parse("At Gel L106"),parse("At Gel 106"))
        for item in book.SWATCHES:
            if item.available:
                self.assertIs(book.gel(item.code),item)
            else:
                with self.assertRaises(ValueError):
                    parse("At Gel "+item.code)

    def test_ambiguous_unknown_or_physical_only_never_sends_white(self):
        for bad in ("Orange", "L129", "L226", "R3114", "7.44", "7.106", "", "Lee 0",
                    'Lee "106', "Lee 106;GO", "Lee 106\nGO", "F1", "L9999"):
            with self.assertRaises(ValueError, msg=bad):
                parse("At Gel "+bad)


def page(order, hidden=(), mode="SPOT"):
    rows = []
    for rank, fid in enumerate(order, 1):
        if fid in hidden:
            continue
        rgb = fid < 100
        rows.append(NS(id=fid, mode="WASH" if rgb else mode, rank=rank,
                       values=(32768,0,0,0,0,0,0) if rgb else (32768,0,0,None,None,None,0)))
    return NS(revision=92, selected=len(order), first=order[0], blind=False, fixtures=rows,
              absolute=0, inactive=0, programmer=(None,)*7)


class StepCursor(unittest.TestCase):
    def make(self, active=0, blind=False, editor=False):
        from ui.surface_clock import State
        from ui.surface_audition import Audition
        self.sent = []
        phase = NS(preset=NS(sent=False, source=None), pending=None, drag=None, review=None,
                   menu=None, draft=NS(points=(0,1)), book=NS(focus=0, multi=True))
        self.view = view = NS(live=True, screen=NS(uses=lambda name: editor and name=="phaser"),
                             phase=phase, keys=False, data=NS(blind=blind, revision=12),
                             desk=NS(proc=object(),dispatch=self.sent.append), guard=NS(active=False),
                             check_indicators=lambda:None, request=lambda:None, reject=self.fail)
        a = Audition(view)
        a.owner = view.desk.proc
        a.state = State(8,12,9,blind,active,False,0 if blind else active,False)
        a.until = time.monotonic()+10
        return a

    def test_command_does_not_freeze_playback_and_moves_the_real_editor_cursor(self):
        a = self.make(editor=True)
        self.assertTrue(a.command("sTeP 2"))
        self.assertEqual((a.selected(),self.view.phase.book.focus,self.view.phase.book.multi),(2,1,False))
        self.assertFalse(a.command("Clear Step"))
        self.assertFalse(self.sent)

    def test_armed_single_step_uses_revision_and_generation_only_once(self):
        a = self.make(active=1)
        a.command("Step 2")
        self.assertEqual(len(self.sent),1)
        self.assertRegex(self.sent[0],r"^PROGCLOCK [1-9][0-9]* 12 9 LIVE STEP 2$")
        with self.assertRaises(ValueError):
            a.command("Step 2")
        self.assertEqual(len(self.sent),1)
        a = self.make(active=2,blind=True)
        a.command("Step Off")
        self.assertRegex(self.sent[0],r"^PROGCLOCK [1-9][0-9]* 12 9 BLIND STEP OFF$")

    def test_refuse_invalid_busy_stale_and_replayed_commands(self):
        a = self.make(editor=True)
        for line in ("Step", "Step 0", "Step 65", "Step 3", "Step 2;GO", "Step -1", "Step 1\nGO"):
            with self.assertRaises(ValueError,msg=line):
                a.command(line)
        with self.assertRaises(ValueError):
            a.command("Step 2",repeat=True)
        self.view.phase.review = object()
        with self.assertRaises(ValueError):
            a.command("Step 2")
        self.view.phase.review = None
        self.view.data.revision += 1
        with self.assertRaises(ValueError):
            a.command("Step 2")
        self.assertEqual(self.view.phase.book.focus,0)
        self.assertFalse(self.sent)

    def test_failed_dispatch_does_not_repeat_or_override_the_draft(self):
        a = self.make(active=1,editor=True)
        def lose(line):
            self.sent.append(line)
            raise OSError("lost")
        self.view.desk.dispatch = lose
        for _ in range(2):
            with self.assertRaises(ValueError):
                a.command("Step 2")
        self.assertTrue(a.uncertain)
        self.assertEqual(self.view.phase.book.focus,0)
        self.assertEqual(len(self.sent),1)


class StoredColors(unittest.TestCase):
    def setup_color(self, order, **kw):
        from ui.surface_swatches import Swatches
        self.sent = []
        v = NS(process=object(), live=True, data=page(order, **kw), send=self.sent.append)
        editor = Swatches(v)
        editor._context = lambda: (1, "Color")
        editor.target = editor._target(editor._context())
        editor.draft = book.BY_REF["008"].rgb
        editor.page = NS(start=1, revision=92, values=(editor.draft,))
        return editor

    def test_stored_color_accepts_both_orders_and_subtractive_only(self):
        for order, system in (([1,101],"RGB + CMY"), ([101,1],"RGB + CMY"),
                              ([101],"CMY"), ([1],"RGB")):
            ed = self.setup_color(order)
            self.assertIn(system+" ×",ed._status()[0])
            self.assertTrue(ed._can("APPLY"))
            ed._write("APPLY",0)
            self.assertEqual(len(self.sent),1)
            self.assertRegex(self.sent[0],r"^PRESETEDIT 92 [0-9]+ COLORPRESET 1 APPLY$")

    def test_incompatible_or_changed_state_rejects_whole_gesture(self):
        ed = self.setup_color([1,101],mode="DIM")
        self.assertIn("ID 101",ed._status()[0])
        self.assertFalse(ed._can("APPLY"))
        ed._write("APPLY",0)
        self.assertFalse(self.sent)
        ed = self.setup_color([1,101])
        ed.v.data.revision += 1
        ed._write("APPLY",0)
        self.assertFalse(self.sent)

    def test_hidden_or_unknown_mode_is_not_greenlit_by_visible_rgb(self):
        for kw in (dict(hidden=(101,)),dict(mode="CUSTOM")):
            ed = self.setup_color([1,101],**kw)
            self.assertTrue(ed.target.uncertain)
            self.assertIn("vérifier",ed._status()[0])
            self.assertFalse(self.sent)


class Mixed(unittest.TestCase):
    def make(self, order, **kw):
        self.sent, self.reads = [], []
        proc = NS(poll=lambda:None)
        self.v = v = NS(data=page(order, **kw), relative=False, process=proc, keys=False,
                        live=True, modal=None, request=lambda:None, send=self.sent.append,
                        desk=NS(proc=proc, dispatch=self.reads.append), context=lambda:(1,0,1,1,0),
                        screen=NS(views=NS(panes=()),uses=lambda k:k=="color"), paint=Drawing())
        self.p = p = color.ColorPicker(v)
        p.action("color:Book")
        p.tick(time.monotonic())
        return p

    def contact(self, num=8):
        p = self.p
        p.book.capacity = 16
        key = book.CHIP+str(num)
        box = (20,30,70,80)
        self.v.paint.region(key,box)
        self.assertTrue(p.press(key,box,50,50))
        self.assertIsNotNone(p.drag)
        self.assertFalse(self.sent)

    def answer(self):
        p = self.p
        pending = p.pending
        body = pending.body[6:].encode("ascii").hex().upper()
        text = (f"OK ACTIONCHECK #{pending.tag} op=BATCH id=0 exists=0 "
                f"steps={1 if 'MIX' in pending.body else 3} body={body} revision=92")
        self.assertTrue(p.receive(text))

    def test_twelve_in_both_orders_keep_brightness_and_use_the_same_swatch(self):
        order = [*range(8,0,-1), *range(101,105)]
        for selected in (order, order[::-1]):
            p = self.make(selected)
            self.assertTrue(p.mixed)
            self.assertIsNone(p.white)
            self.assertFalse(self.reads)
            self.contact()
            self.assertTrue(p.release(50,50))
            self.assertFalse(p.release(50,50))
            self.assertEqual(self.sent,["SURFEDIT 92 BATCH SET MIX 65535 25957 0"])
            self.assertEqual(self.sent[0].split("BATCH ")[1],parse("At Gel 008"))

    def test_interrupted_gestures_never_commit(self):
        for change in ("later","modal","close","changed","filter","outside"):
            p = self.make((101,1))
            self.contact()
            if change == "later":
                self.v.data.revision += 1
            elif change == "modal":
                self.v.modal = "menu"
            elif change == "close":
                self.v.live = False
            elif change == "changed":
                self.v.data = page((1,101))
            elif change == "filter":
                p.book.filter("rouge")
            p.release(71 if change=="outside" else 50,50)
            self.assertFalse(self.sent, change)

    def test_custom_and_offpage_require_the_exact_dry_run(self):
        p = self.make((1,101),mode="CUSTOM")
        self.assertIsNone(p.source)
        self.assertEqual(self.reads,[f"ACTIONCHECK 92 {p.pending.tag} BATCH SET MIX 0 0 0"])
        self.answer()
        self.assertTrue(p.mixed)
        self.contact()
        p.release(50,50)
        self.assertEqual(len(self.sent),1)
        p = self.make((101,1),hidden=(101,))
        self.assertIn("SET R 0",self.reads[0])
        err = f"ERR ACTIONCHECK #{p.pending.tag} action 1 refusée (attribut absent de la sélection)"
        self.assertTrue(p.receive(err))
        self.assertIsNone(p.source)
        self.assertIn("SET MIX",self.reads[1])
        self.answer()
        self.assertTrue(p.book_only)
        p.action("color:Fader")
        self.assertFalse(p._valid())
        p.action("color:Book")
        self.contact()
        p.release(50,50)
        self.assertEqual(self.sent,["SURFEDIT 92 BATCH SET MIX 65535 25957 0"])

    def test_incomplete_or_stale_read_is_inert(self):
        for stale in (False, True):
            p = self.make((1,101),mode="CUSTOM")
            if stale:
                self.v.data.revision += 1
            result = f"ERR ACTIONCHECK #{p.pending.tag} action 1 refusée (F101 sans triplet RGB ni CMY)"
            self.assertTrue(p.receive(result))
            self.assertIsNone(p.source)
            self.assertIn("Relire" if stale else "F101", p.reason)
            self.assertFalse(self.sent)
        p = self.make((1,101),mode="DIM")
        self.assertIn("F101",p.reason)
        self.assertFalse(self.reads)
        self.assertFalse(self.sent)


if __name__ == "__main__":
    unittest.main()
