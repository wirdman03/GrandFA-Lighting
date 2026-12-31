"""Sélection et symboles des presets, sur la vraie géométrie, sans spectacle ni projet."""
from dataclasses import replace
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from surface_pool_display import Drawing, tile
from ui import surface_views as views, surface_multiview as multi
from ui import surface_pool_grid as grid, surface_preset_pools as banks
from ui.surface_frames import Frames
from ui.surface_preset_layout import Editor


class Families(unittest.TestCase):
    def setUp(self):
        self.m = m = multi.DisplayViews(ROOT/".tmp"/"never-read.json")
        m.recall(2)
        self.sent = []
        desk = NS(proc=object(), closing=False, lost=False, poll_display=self.sent.append)
        s = NS(views=m, quick=False, editing=False, history=False, all_banks=False,
               box=(0, 0, 1000, 640), _first_row=0)
        self.v = v = NS(screen=s, active=True, modal=None, keys=False,
                        canvas=NS(winfo_width=lambda:1000, winfo_height=lambda:640, focus_set=lambda:None),
                        guard=NS(active=False), desk=desk, process=desk.proc, blur=lambda:None,
                        display=NS(state="normal"),
                        selection=NS(setup=NS(active=False)), displays=NS(main=NS(screen=s)),
                        data=NS(revision=11, selected=2, blind=False), section=NS(latched=True),
                        request=lambda:None, feature=0, send=self.sent.append, live=True)
        s.v = v
        v.banks = banks.Banks(v)
        v.banks.prepare()
        self.f = Frames(s)

    def tearDown(self):
        self.assertEqual(self.sent, [])

    def test_layout_covers_each_cell_once_and_roundtrips_to_disk_format(self):
        family = views.PRESET_FAMILIES
        for y in range(views.ROWS):
            for x in range(views.COLS):
                self.assertEqual(sum(p.contains(x,y) for p in family.panes), 1)
        self.f.action("frame:families")
        self.assertEqual(self.m.panes, family.panes)
        self.assertEqual(len(self.v.banks.panes), 6)
        self.assertEqual(self.m.slots[2], views.PRESET_HOME)
        self.assertTrue(self.m.modified)
        self.m.store(2,"Preset")
        saved = multi._decode(multi._encode(self.m.stamp.groups))
        self.assertEqual(saved[2][1], family)
        self.assertEqual(self.f.template(), views.PRESET_HOME)
        self.m.recall(1)
        self.m.recall(2)
        self.assertEqual(self.m.panes, family.panes)

    def test_picker_page_and_dynamic_positions_survive_switch_and_undo(self):
        picker = views.PickerSettings("Book", collection=5)
        paging = views.PoolSettings(first=17)
        remembered = views.PoolSettings(positions=((4, 22),))
        self.m.set_picker(self.m.pane(3), picker)
        self.m.set_pool(self.m.pane(4), paging)
        self.m.set_pool(self.m.pane(1), remembered)
        before = self.m.panes
        self.f.action("frame:families")
        self.assertEqual(self.m.pane(3).picker, picker)
        self.assertEqual(self.m.pane(4).pool, paging)
        self.assertIsNone(self.m.pane(1).pool)
        self.f.action("frame:undo")
        self.assertEqual(self.m.panes, before)
        self.f.action("frame:redo")
        self.m.set_pool(self.m.pane(5), views.PoolSettings(display="symbol"))
        self.f.action("frame:dynamic")
        self.assertEqual(self.m.panes, before)
        self.f.action("frame:families")
        self.assertEqual(self.m.pane(5).pool.display, "symbol")

    def test_no_overwrite_during_dialog_effects_or_custom_view(self):
        initial = self.m.panes
        self.v.modal = object()
        self.f.action("frame:families")
        self.assertEqual(self.m.panes, initial)
        self.v.modal = None
        self.v.screen.effects_tab = True
        self.f.action("frame:families")
        self.assertEqual(self.m.panes, initial)
        self.v.screen.effects_tab = False
        custom = (views.Pane(20,"color",0,0,12,8),)
        self.m.arrange_current(custom,self.m.stamp)
        self.f.action("frame:families")
        self.assertEqual(self.m.panes, custom)
        self.m.store(2, "Mon écran")
        self.assertIsNone(self.f.template())

    def test_headers_keep_action_target_and_undo_separate(self):
        for width in (140, 280, 640):
            for key in ("frame:families", "frame:dynamic"):
                p = Drawing()
                self.f.tools(p, (0,0,width,35))
                x,y,r,b = p.names[key]
                self.assertEqual(p.at((x+r)/2, (y+b)/2)[0],key)
                if "frame:undo" in p.names:
                    self.assertLessEqual(p.names["frame:undo"][2], x)
                self.f.action(key)

    def test_draft_and_saved_view_stay_separate(self):
        editor = Editor(self.v.screen)
        editor.open()
        editor.act("families")
        self.assertEqual(editor.panes,views.PRESET_FAMILIES.panes)
        self.assertEqual(self.m.panes,views.PRESET_HOME.panes)
        editor.act("undo")
        self.assertEqual(editor.panes,self.m.panes)
        editor.act("redo")
        self.assertEqual(editor.panes,views.PRESET_FAMILIES.panes)
        editor.act("factory")
        self.assertEqual(editor.panes,self.m.panes)


class Symbols(unittest.TestCase):
    def test_one_axis_range_never_supplies_the_other(self):
        for attr, axis in (("PAN",0),("TILT",1)):
            points = []
            for level in (0,32768,65535):
                c = banks.Cell("P",3,2,2,attr,level=level)
                p = tile(c,"symbol")
                pnt = [xy for shape,xy,opt in p.items if shape=="oval" and opt["fill"]==grid.CYAN]
                self.assertEqual(len(pnt),1)
                points.append(pnt[0])
                self.assertFalse(tile(c,"text").fills("oval"))
            self.assertEqual(len({pt[1-axis] for pt in points}),1)
            self.assertEqual(len({pt[axis] for pt in points}),3)
            self.assertEqual(points[0][axis] < points[2][axis], attr=="PAN")
            self.assertFalse(tile(replace(c,relative=True),"both").fills("oval"))

    def test_gobo_preview_uses_exact_label_not_a_guessed_wheel(self):
        for attr in ("GOBO","GOBO2"):
            c = banks.Cell("P",3,3,2,attr,level=28*257)
            for name in ("", "Triangle flou", "Autre"):
                p = tile(replace(c,name=name),"both")
                self.assertIn("28",p.labels())
                self.assertIn("DMX 8 bits 28",p.at(41,41)[1])
                self.assertNotIn("Symbole",p.at(41,41)[1])
            for name in ("Triangle","Gobo étoile","RING","Ouvert","carre","croix"):
                p = tile(replace(c,name=name),"symbol")
                self.assertIn("Symbole d’après le nom",p.at(41,41)[1])
                self.assertNotIn("28",p.labels())
                self.assertFalse(tile(replace(c,name=name),"text").fills("oval"))
                self.assertEqual(p.at(41,41)[0],"pbank:slot:3:3")
            self.assertIsNone(grid.gobo_sample("Non ouvert"))
            self.assertNotIn("Symbole",tile(replace(c,attr="GOBOROT",name="Triangle"),"both").at(41,41)[1])


if __name__ == "__main__":
    unittest.main()
