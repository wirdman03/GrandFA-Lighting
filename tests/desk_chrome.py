"""Contrat de présentation local, sans connexion ni moteur."""
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ui import desk_chrome as dc, workspaces as ws, appearance, fixture_form, patchbay
from ui import desk_prompt


class WindowGestures(unittest.TestCase):
    def test_dynamic_title_without_resize(self):
        calls = []
        label = NS(cget=lambda _: "Ancien", configure=lambda **k: calls.append(k["text"]))
        w = NS(title=calls.append, _grandfa_frame=NS(name=label, back=None))
        dc.set_title(w, "GrandFA   /   Séquence 1   /   Ondes")
        self.assertEqual(calls, ["GrandFA   /   Séquence 1   /   Ondes",
                                 "Séquence 1   /   Ondes"])

    def test_numeric_dialog_uses_decimal_and_bounds(self):
        for raw in ("010", " 10 ", "+10"):
            self.assertEqual(desk_prompt.number(raw, 1, 10), 10)
        for raw in ("", "0", "-1", "11", "1.5", "1e1", "0xA", "1_0"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                desk_prompt.number(raw, 1, 10)
        self.assertEqual(desk_prompt.number("0", 0, 0), 0)

    def test_cancel_and_explicit_text(self):
        old = desk_prompt._ask
        self.addCleanup(setattr, desk_prompt, "_ask", old)
        desk_prompt._ask = lambda title, prompt, root, initial, convert: convert(initial)
        self.assertEqual(desk_prompt.askstring("ID", "", parent=None, initialvalue=" 1 "), " 1 ")
        self.assertEqual(desk_prompt.askinteger("ID", "", parent=None, initialvalue="0010"), 10)
        desk_prompt._ask = lambda *a: None
        self.assertIsNone(desk_prompt.askinteger("ID", "", parent=None))
        self.assertIsNone(desk_prompt.askstring("ID", "", parent=None))

    def setUp(self):
        self.monitors = (ws.Rect(0, 32, 1440, 830), ws.Rect(-1260, 32, 1260, 720))
        self.start = ws.Rect(40, 100, 904, 500)
        self.limits = ((690, 350), (1450, 920), (1, 1))

    def gesture(self, kind, limits=None):
        return dc.Gesture(kind, 24, 106, self.start, limits or self.limits, self.monitors)

    def test_drag_delta(self):
        self.assertEqual(self.gesture("move").apply(40, 120), ws.Rect(56, 114, 904, 500))

    def test_negative_monitor(self):
        p = self.gesture("move").apply(-1050, 106)
        self.assertEqual((p.x, p.y), (-1034, 100))
        self.assertEqual(p.geometry(), "904x500+-1034+100")
        self.assertEqual(self.gesture("move").apply(-15, 107).x, 1)

    def test_native_flags_as_tcl_or_python(self):
        interpreter = NS(splitlist=str.split, getboolean=lambda x: bool(int(x)))
        for raw in ((0, 1), "0 1", (False, True)):
            self.assertEqual(dc._axes(NS(resizable=lambda: raw, tk=interpreter)), (False, True))

    def test_preserve_a_grip_on_an_existing_screen(self):
        for where in ((-8000, -900), (8200, 8200), (685, -150), (1950, 220)):
            self.assertTrue(self.gesture("move").apply(*where).reachable(self.monitors))

    def test_minimum_maximum_and_disabled_axis(self):
        self.assertEqual(self.gesture("resize").apply(0, 100), ws.Rect(40, 100, 880, 494))
        self.assertEqual(self.gesture("resize").apply(-1000, -500), ws.Rect(40, 100, 690, 350))
        self.assertEqual(self.gesture("resize").apply(5000, 5000), ws.Rect(40, 100, 1450, 920))
        limits = (*self.limits[:2], (0, 1))
        self.assertEqual(self.gesture("resize", limits).apply(160, 136), ws.Rect(40, 100, 904, 530))

    def test_close_reuses_current_handler_and_respects_refusal(self):
        log = []
        win = NS(winfo_exists=lambda: True, protocol=lambda key: "guard" if key==dc.CLOSE else "",
                 tk=NS(splitlist=lambda key: (key,), call=lambda key: log.append(key)))
        self.assertEqual(dc.request_close(win), "break")
        self.assertEqual(log, ["guard"])
        win.protocol = lambda _: ""
        dc.request_close(win)
        win.protocol = lambda _: "unknown"
        win.winfo_exists = lambda: False
        dc.request_close(win)
        self.assertEqual(log, ["guard"])

    def test_no_hook_on_system_or_display_windows(self):
        for alive, override, display in ((False, False, False), (True, True, False), (True, False, True)):
            win = NS(winfo_exists=lambda: alive, overrideredirect=lambda: override,
                     _grandfa_display=display)
            self.assertIsNone(dc.attach(win))

    def test_idempotence(self):
        calls = []
        root = NS(bind_class=lambda *a, **kw: calls.append(a) or "bound")
        dc.install(root)
        dc.install(root)
        self.assertEqual(len(calls), 1)
        frame = object()
        win = NS(winfo_exists=lambda: True, overrideredirect=lambda: False, _grandfa_frame=frame)
        self.assertIs(dc.attach(win), frame)

    def test_canvas_controls_keep_their_target(self):
        top = object.__new__(dc.Frame)
        canvas = NS(winfo_width=lambda: 800)
        top.integrated = NS(canvas=canvas, hit=lambda x, y: ("patch" if x>100 else None, "", None))
        self.assertTrue(top.hit(NS(x=46, y=13, widget=canvas)))
        for xy in [(102, 20), (60, 40), (750, 12)]:
            self.assertFalse(top.hit(NS(x=xy[0], y=xy[1], widget=canvas)))

    def test_capture_ceases_on_release_or_window_blur(self):
        calls = []
        top = object.__new__(dc.Frame)
        top.win = NS(geometry=calls.append)
        top.drag = self.gesture("move")
        top.motion(NS(x_root=27, y_root=107))
        top.release(None)
        top.motion(NS(x_root=29, y_root=130))
        self.assertEqual(calls, ["904x500+43+101"])
        top.drag = self.gesture("resize")
        top.cancel(NS(widget=top.win))
        self.assertIsNone(top.drag)

    def test_caption_and_palette(self):
        self.assertEqual(dc.caption("GrandFA   /   Feuille de séquence 1"), "Feuille de séquence 1")
        self.assertEqual(dc.caption("GrandFA   /   Patch / U1"), "Patch   /   U1")
        self.assertEqual(dc.caption("Fiches utilisateur"), "Fiches utilisateur")
        self.assertEqual(fixture_form.HEAD, patchbay.CAP)
        self.assertEqual(appearance.HOVER, patchbay.CAP)
        self.assertEqual(appearance.ACCENT, patchbay.ACCENT)
        self.assertEqual(appearance.text_on_swatch(patchbay.CAP), "#ffffff")


if __name__ == "__main__":
    unittest.main()
