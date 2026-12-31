"""Propositions d’optiques à partir des seules plages du profil actif."""
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace as NS

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ui.gdtf_catalog import Channel, Resolved
from ui.gdtf_picker import OpticalPanel
from ui.gdtf_program import optical_channels, optical_code, value_choice
from ui.gdtf_ranges import ChannelReport, Condition, Interval


def channel(target, parts, offsets=(1,)):
    report = ChannelReport("Base", "1", offsets, target, target, "", tuple(parts))
    return Channel(report, offsets, offsets)


def profile(*channels, ident=1):
    return Resolved(ident,ident,"Tournée","abc",1,1,None,7,channels)


def choice(profiles, attr, code):
    def lookup(scene, ident, revision):
        if revision != 7:
            raise ValueError("révision")
        return next(row for row in profiles if row.ident==ident)
    grid = NS(points={row.ident: None for row in profiles}, blind=True, revision=7)
    return value_choice(NS(lookup=lookup),None,grid,1,attr,code)


class Optics(unittest.TestCase):
    def setUp(self):
        self.gobo = channel("GOBO", (
            Interval(0, 2, "0/1", "Fixe", "0/1", "", "Motifs", 1, "Ouvert"),
            Interval(3, 18, "3/1", "Fixe", "0/1", "Centre", "Motifs", 2, "Triangle"),
            Interval(19, 255, "19/1", "Shake", "19/1", "Vibration", "Motifs", 2, "Triangle")))
        self.rot = channel("GOBOROT", (
            Interval(0, 32765, "0/2", "Horaire", "0/2"),
            Interval(32766, 32766, "32766/2", "Arrêt", "32766/2"),
            Interval(32767, 65535, "32767/2", "Inverse", "32767/2")), (4, 2))
        self.spot = profile(self.rot, self.gobo)

    def test_distinguish_repeat_slot_and_confirm(self):
        self.assertEqual(tuple(optical_channels(self.spot)), ("GOBO","GOBOROT"))
        for i, code in enumerate((1,10,137)):
            self.assertEqual(optical_code(self.spot, self.gobo, i),code)
            self.assertIs(self.gobo.locate(code), self.gobo.report.ranges[i])
            result = choice([self.spot, replace(self.spot,ident=2)],"GOBO",code)
            self.assertEqual((result.body,result.guard,result.revision), (f"SET GOBO {code*257}","PROGEDIT",7))

    def test_rotation_stop_is_not_zero_or_middle_of_universe(self):
        self.assertEqual([optical_code(self.spot,self.rot,i) for i in range(3)], [16382,32766,49151])
        stop = choice([self.spot],"GOBOROT",32766)
        self.assertEqual(stop.body, "SET GOBOROT 32766")
        self.assertIn("Arrêt",stop.question)
        self.assertEqual(self.rot.read(bytes([0,254,0,127])+bytes(508)),32766)

    def test_other_wheels_and_prism_keep_their_own_attribute(self):
        for attr in ("GOBO2","GOBOROT2","PRISM","PRISMROT","IRIS","FROST","ZOOM","FOCUS"):
            optic = channel(attr,self.gobo.report.ranges)
            plant = profile(optic)
            code = optical_code(plant,optic,1)
            self.assertEqual(choice([plant],attr,code).body, "SET "+attr+" 2570")

    def test_incompatible_selection_and_unlabelled_raw(self):
        par = profile(channel("R", self.gobo.report.ranges), ident=10)
        self.assertFalse(optical_channels(par))
        self.assertFalse(optical_channels(profile(channel("GOBOROT",(Interval(0,255,"0/1","Rotation","0/1"),)))))
        with self.assertRaisesRegex(ValueError,"ID 10"):
            choice([self.spot,par],"GOBO",10)
        with self.assertRaisesRegex(ValueError,"ID 2"):
            choice([self.spot,replace(self.spot,ident=2,fingerprint="autre")],"GOBO",10)
        changed = channel("GOBO",(replace(self.gobo.report.ranges[0],slot_name="Autre"),*self.gobo.report.ranges[1:]))
        with self.assertRaisesRegex(ValueError,"ID 2"):
            choice([self.spot, profile(changed,ident=2)],"GOBO",10)

    def test_master_and_dependent_excluded(self):
        c = Condition("Base_GOBO.Fixe","0/1","255/1",8)
        rot = channel("GOBOROT", [replace(p,condition=c) for p in self.rot.report.ranges],(4,2))
        self.assertFalse(optical_channels(profile(self.gobo,rot)))

    def test_stale_source_and_bad_index(self):
        with self.assertRaises(ValueError):
            optical_code(self.spot,replace(self.gobo),0)
        for n in (True,-1,3,1.0):
            with self.assertRaises(ValueError):
                optical_code(self.spot,self.gobo,n)

    def test_tile_only_sets_local_code_and_stale_tiles_do_nothing(self):
        for state in ("ready","refresh","different","closed","review","disconnected"):
            actions = []
            grid = object()
            owner = NS(fixture=self.spot,ident=1,closed=state=="closed",review=state=="review",
                       importing=False,session=NS(ready=True,grid=grid,connected=lambda:state!="disconnected"),
                       ids=NS(selection=lambda:("1",)),close_optics=lambda:None,
                       attr=NS(set=actions.append),say=lambda *_:None,choose=lambda **kw:actions.append(kw))
            owner.optics = NS(owner=owner,fixture=self.spot,grid=grid,channel=self.gobo,start=0,SIZE=9)
            if state=="refresh":
                owner.session.grid = object()
            if state=="different":
                owner.fixture = replace(self.spot,ident=2)
            OpticalPanel.pick(owner.optics,self.gobo,1)
            self.assertEqual(actions, ["GOBO",dict(index=1,code=10)] if state=="ready" else [])


def exercise(root, space, tick):
    """Isolated UI recipe. Caller withdraws the root and all children before idle."""
    from tkinter import Canvas, StringVar
    from unittest.mock import patch
    from ui import gdtf_picker, surface_paint, surface_pool_grid as tiles
    from ui.backup_view import RecentBar
    from ui.surface_preset_pools import Cell
    from ui.show_launch import Opening
    from ui.startup import Directory

    assert root.state()=="withdrawn" and not root.winfo_ismapped()
    details = {}
    demo = Optics()
    demo.setUp()
    long_wheel = channel("GOBO2", [
        Interval(i, i if i<100 else 255, f"{i}/1", "Fixe", "0/1", "", "Roue", i+1, f"Motif {i+1}")
        for i in range(101)])
    spot = profile(demo.rot,demo.gobo,long_wheel)
    desk = NS(root=root,import_patch=lambda:None)
    grid = NS(revision=7,blind=True,points={1:None})
    catalogue = NS(lookup=lambda scene,ident,revision:spot)
    session = NS(ready=True,grid=grid,task=None,pending=None,plan=None,connected=lambda:True,
                 store=NS(catalog=catalogue),scene=None,close=lambda:None,tick=lambda:None)
    with patch.object(gdtf_picker,"Session",return_value=session):
        desk.gdtf_view = v = gdtf_picker.Picker(desk)
    try:
        v.ident, v.fixture, v.keys = 1, spot, (1,)
        v.ids.insert("", "end",iid="1",values=(1,"1 · 1",spot.mode,"Lié"))
        v.ids.selection_set("1")
        v.attr.set("GOBO")
        v.choose()
        tick()
        dims = [v.win.winfo_reqwidth(),v.win.winfo_reqheight()]
        assert dims[0]<=970 and dims[1]<=620, dims
        details["requested"] = dims
        for attr, n, code in (("GOBO",1,10),("GOBOROT",1,32766),("GOBO2",99,99)):
            v.optics_button.invoke()
            tick()
            panel = v.optics
            assert panel is not None and panel.frame.winfo_manager()=="place"
            panel.selector.current(panel.channels.index(spot.channel(attr)))
            panel.switch(None)
            for _ in range(n//panel.SIZE):
                panel.next.invoke()
            tick()
            cells = panel.body.winfo_children()
            assert len(cells)==min(panel.SIZE,len(panel.channel.report.ranges)-panel.start)
            cells[n-panel.start].winfo_children()[0].invoke()
            tick()
            assert not v.optics and v.index==n and v.input_code()==code and v.attr.get()==attr
            assert v.ranges.selection()==(str(n),) and not v.review
            v.set_value.invoke()
            assert v.review and v.review[0].body == f"SET {attr} {spot.channel(attr).level(code)}"
            details[attr] = v.review[0].body
            v.cancel()
        v.optics_button.invoke()
        v.cancel()
        assert not v.optics and v.attr.get()=="GOBO2" and v.input_code()==99
        v.fixture = profile(channel("R",demo.gobo.report.ranges))
        v.attr.set("R")
        v.choose()
        assert v.optics_button.instate(("disabled",))
    finally:
        v.close()
    tick()
    assert desk.gdtf_view is None
    canvas = Canvas(root)
    try:
        pen = surface_paint.Paint(canvas)
        count = 0
        for size in (48,82,118):
            for attr,name,family in (("PAN","Jardin",2),("TILT","Fond",2),("GOBO","Triangle",3),
                                      ("GOBO2","Étoile",3),("GOBO","Fente",3)):
                cell = Cell("P",1,family,1,attr,level=32768,name=name)
                pen.begin(size,size)
                tiles.tile(pen,cell,(0,0,size,size),1,1,family,True,display="both")
                pen.end()
                assert canvas.find_all() and name in pen.at(size/2,size/2)[1]
                count+=1
        details["tiles"] = count
    finally:
        canvas.destroy()
    bar = object.__new__(RecentBar)
    bar.page = NS(accept=lambda name:True)
    bar.preference = NS(entries=tuple(Opening(Directory(space/p/"Set",1,i),"SHOW",(1,i,17,1,2))
                                     for i,p in enumerate(("Tournée","Salle"),1)))
    query = StringVar(root)
    found = []
    token = query.trace_add("write",lambda *_:found.append(tuple(
        item.path.parent.name for item in bar.rows(query.get(),("name",False)))))
    try:
        for search in ("tournee","Salle","absent"):
            query.set(search)
            tick()
        assert found==[("Tournée",),("Salle",),()]
        details["folder"] = found
    finally:
        query.trace_remove("write",token)
    return details


if __name__ == "__main__":
    unittest.main()
