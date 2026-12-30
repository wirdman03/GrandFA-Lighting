"""Vérification isolée des cadres sous Tk. Aucun moteur, stockage ni pilote.

Les fenêtres restent retirées. Le gestionnaire d'affichage est invoqué
explicitement sur les vraies fenêtres, sans demande de focus ou événement
de clavier. La disposition sur un écran physique reste un contrôle distinct.
"""
from pathlib import Path
import sys
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace as Box
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ui import appearance, desk_chrome as chrome, cues, fixture_add, fixture_edit
from ui import fixture_catalog, fixture_form as form, fixture_library as lib
from ui import patchbay, user_fixtures


def simulate_read(job):
    job.process = job.desk.proc
    job.book = Box(scan=Box(scene_done=True, revision=1, fixtures={}), modes={})
    job.changed()


def local_preferences(panel):
    return Box(shown=False, pending=None, cancel=lambda: None,
               options=Box(value=Box(auto=False)))


class WindowFrames(unittest.TestCase):
    def replace(self, owner, attr, replacement):
        self.addCleanup(setattr, owner, attr, getattr(owner, attr))
        setattr(owner, attr, replacement)

    def setUp(self):
        self.tops = []
        self.messages = []
        self.errors = []
        self.focus_calls = []
        self.root = root = tk.Tk()
        root.withdraw()
        self.addCleanup(self.shutdown)
        root.report_callback_exception = lambda *args: self.errors.append(args)
        create = tk.Toplevel.__init__

        def withdrawn(win, *args, **kwargs):
            create(win, *args, **kwargs)
            win.withdraw()
            self.tops.append(win)
            win.bind("<Map>", lambda e: self.errors.append("visible") if e.widget is win else None, add="+")

        self.replace(tk.Toplevel, "__init__", withdrawn)
        for name in ("focus_set", "focus", "focus_force"):
            self.replace(tk.Misc, name, lambda widget: self.focus_calls.append(str(widget)))
        self.replace(fixture_catalog, "Panel", local_preferences)
        self.replace(fixture_edit.PatchJob, "read", simulate_read)
        self.replace(user_fixtures, "models", lambda base: ())
        self.replace(lib, "_snapshot", None)
        for item in lib._indexes:
            item.cache_clear()
            self.addCleanup(item.cache_clear)
        self.desk = Box(root=root, proc=Box(poll=lambda: None), closing=False, lost=False,
                        poll_display=False, surface=None, readout=Box(feed=Box(floor=0)),
                        dispatch=self.messages.append, patchbay=None, cues=None, fixture_add=None)
        self.assertTrue(appearance.install(root))
        binding = root.bind_class("Toplevel", "<Map>")
        self.assertIn(root._grandfa_binding, binding)
        self.assertTrue(appearance.install(root))
        self.assertEqual(root.bind_class("Toplevel", "<Map>"), binding)

    def shutdown(self):
        try:
            self.assertFalse(self.root.winfo_ismapped())
            for win in self.tops:
                if win.winfo_exists():
                    self.assertEqual(win.state(), "withdrawn")
                    self.assertFalse(win.winfo_ismapped())
        finally:
            self.root.destroy()
        self.assertEqual(self.errors, [])

    def frame(self, win):
        self.assertEqual(win.state(), "withdrawn")
        before = win.minsize()
        chrome._on_map(Box(widget=win))
        result = win._grandfa_frame
        self.root.update_idletasks()
        chrome._on_map(Box(widget=win))
        self.assertIs(chrome.attach(win), result)
        self.assertIs(win._grandfa_frame, result)
        self.assertFalse(win.winfo_ismapped())
        self.assertEqual(win.state(), "withdrawn")
        self.assertIsNotNone(result.grip)
        self.assertTrue(result.grip.bind("<B1-Motion>"))
        self.assertGreaterEqual(win.minsize()[1], before[1])
        return result

    def key(self, frame, title):
        matches = [w for w in frame.bar.winfo_children() if isinstance(w, ttk.Button)
                   and w.cget("text") == title]
        self.assertEqual(len(matches), 1)
        return matches[0]

    def test_desk_pages(self):
        home = []
        diagnostic = chrome.Frame(self.root, back=lambda: home.append("desk"))
        self.assertEqual(diagnostic.name.cget("text"), "Diagnostic DMX")
        self.key(diagnostic, "×").invoke()
        self.key(diagnostic, "Retour au pupitre   F2").invoke()
        self.assertEqual(home, ["desk", "desk"])
        self.assertTrue(self.root.winfo_exists())

        desk = self.desk
        desk.cues = sheet = cues.Cues(desk)
        frame = self.frame(sheet.win)
        self.assertEqual(sheet.win.pack_slaves()[0], frame.bar)
        self.assertTrue(frame.name.bind("<ButtonPress-1>"))
        self.assertTrue(frame.name.bind("<Double-Button-1>"))
        self.key(frame, "□")
        self.assertIsNotNone(sheet.query)
        tag, _ = sheet.query
        self.assertTrue(sheet.receive(f"OK SHEET #{tag} seq=1 tracking=ON live=3 name=4E756974 "
                                     "1@500@100@OFF@3@-@4574C3A9 3@200@0@150@1@9 revision=2"))
        self.assertIn("Nuit", frame.name.cget("text"))
        self.assertEqual(sheet.tree.get_children(), ("1", "3"))
        self.key(frame, "×").invoke()
        self.assertIsNone(desk.cues)
        self.assertFalse(sheet.win.winfo_exists())

        desk.patchbay = patch = patchbay.Patchbay(desk, universe=1)
        frame = self.frame(patch.win)
        self.assertEqual(patch.win.pack_slaves()[0], frame.bar)
        self.assertEqual(frame.name.cget("text"), "Patch des projecteurs")
        self.key(frame, "×").invoke()
        self.assertIsNone(desk.patchbay)
        self.assertFalse(patch.win.winfo_exists())

        grid = tk.Toplevel(self.root)
        grid._grandfa_grid_bar = True
        child = tk.Frame(grid)
        child.grid(row=1, column=1)
        frame = self.frame(grid)
        self.assertEqual(int(frame.bar.grid_info()["row"]), 0)
        self.assertEqual(int(frame.bar.grid_info()["columnspan"]), 2)
        self.assertEqual(int(child.grid_info()["row"]), 1)
        refused = []
        grid.protocol("WM_DELETE_WINDOW", lambda: refused.append(True))
        self.key(frame, "×").invoke()
        self.assertEqual(refused, [True])
        self.assertTrue(grid.winfo_exists())
        grid.protocol("WM_DELETE_WINDOW", grid.destroy)
        self.key(frame, "×").invoke()
        self.assertFalse(grid.winfo_exists())

        desk.fixture_add = panel = fixture_add.FixtureAdd(desk, query="Zenith W300 15ch")
        frame = self.frame(panel.win)
        self.assertIs(frame.integrated, panel.paint)
        self.assertIsNone(frame.bar)
        self.assertTrue(panel.canvas.bind("<B1-Motion>"))
        self.assertTrue(panel.job.ready())
        self.assertIsNotNone(panel.chosen)
        self.assertEqual(panel.chosen.model, "ZENIT W300")
        self.assertEqual(panel.chosen.span, 15)
        widths = [(754, 478), (914, 598), (1220, 738)]
        for w, h in widths:
            form.draw(panel, w, h)
            self.assertTrue({"detail", "cancel", "select"} <= panel.paint.names.keys())
            panel.action("detail")
            form.draw(panel, w, h)
            self.assertEqual(panel.details.model, "ZENIT W300")
            self.assertTrue({"cancel", "detail:back"} <= panel.paint.names.keys())
            self.assertFalse({"apply", "select", "read"} & panel.paint.names.keys())
            panel.action("detail:back")
            self.assertIsNone(panel.details)
        panel.choose()
        panel.update()
        self.assertEqual(panel.plan.rows[-1].end, 15)
        for w, h in widths:
            form.draw(panel, w, h)
            self.assertIn("apply", panel.paint.names)
        panel.action("cancel")
        self.assertIsNone(desk.fixture_add)
        self.assertFalse(panel.win.winfo_exists())
        self.assertTrue(self.messages)
        self.assertLessEqual({m.split()[0] for m in self.messages},
                             {"UNIVERSES", "SHEET", "PATCHVIEW", "RATEVIEW", "HOLDVIEW"})
        self.assertEqual(len(self.tops), 4)


if __name__ == "__main__":
    unittest.main()
