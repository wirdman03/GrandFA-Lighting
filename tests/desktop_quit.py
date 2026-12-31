"""La fermeture macOS doit toujours passer par le choix du propriétaire."""
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ui import desk_chrome as dc


class Window:
    def __init__(self, root=None):
        self.root = root or self
        self.tk = self
        self._w = "."
        self.os = "aqua"
        self.current = ""
        self.exists = True
        self.jobs = []
        self.commands = {}
        self.close = None

    def _root(self):
        return self.root

    def after_idle(self, func, arg):
        self.jobs.append((func, arg))

    def tick(self):
        queue, self.jobs = self.jobs, []
        for func, arg in queue:
            func(arg)

    def bind_class(self, *a, **kw):
        return "root-class"

    def bind(self, event, callback, **kw):
        assert event == "<Destroy>"
        self.destroyed = callback

    def createcommand(self, name, cmd):
        assert name not in self.commands
        self.commands[name] = cmd

    def deletecommand(self, name):
        del self.commands[name]

    def protocol(self, name, fn=None):
        assert name == dc.CLOSE
        if fn:
            self.close = fn
        return "confirm" if self.close else ""

    def winfo_exists(self):
        return self.exists

    def splitlist(self, line):
        return (line,)

    def call(self, *args):
        if args == ("tk", "windowingsystem"):
            return self.os
        if args == ("grab", "current", self._w):
            return self.current
        if args == ("info", "commands", dc.MAC_QUIT):
            return (dc.MAC_QUIT,) if dc.MAC_QUIT in self.commands else ()
        if args == ("confirm",):
            return self.close()
        raise AssertionError(args)


class DesktopQuit(unittest.TestCase):
    def setUp(self):
        self.w = w = Window()
        self.notes = []
        self.install(w)
        dc.bind_close(w, lambda: self.notes.append("normal"))
        self.quit = w.commands[dc.MAC_QUIT]

    @staticmethod
    def install(win):
        with patch.object(dc.sys, "platform", "darwin"), patch.object(dc.tk, "Tk", Window):
            dc.install(win)
            dc.install(win)

    def test_same_procedure_once_or_cancel(self):
        self.quit()
        self.quit()
        self.assertFalse(self.notes)
        self.w.tick()
        self.assertEqual(self.notes, ["normal"])
        self.assertTrue(self.w.exists)
        dc.request_close(self.w)
        self.assertEqual(self.notes, ["normal", "normal"])

    def test_ask_again_while_dialog_is_open(self):
        def cancel():
            self.quit()
            self.notes.append("annulé")
        dc.bind_close(self.w, cancel)
        self.quit()
        self.w.tick()
        self.assertFalse(self.w.jobs)
        self.assertEqual(self.notes, ["annulé"])
        dc.bind_close(self.w, lambda: self.notes.append("arrêt confirmé"))
        self.quit()
        self.w.tick()
        self.assertEqual(self.notes, ["annulé", "arrêt confirmé"])

    def test_other_modal_grab(self):
        self.w.current = ".question"
        self.quit()
        self.w.tick()
        self.assertFalse(self.notes)
        self.w.current = ""
        self.quit()
        self.w.tick()
        self.assertEqual(self.notes, ["normal"])

    def test_closed_or_replaced_window(self):
        main = self.w
        self.quit()
        second = Window(main)
        dc.bind_close(second, lambda: self.notes.append("nouveau"))
        main.tick()
        self.assertFalse(self.notes)
        self.quit()
        main.tick()
        self.assertEqual(self.notes, ["nouveau"])
        self.quit()
        second.exists = False
        main.tick()
        self.assertEqual(self.notes, ["nouveau"])

    def test_no_fallback_and_no_foreign_command_overwrite(self):
        self.w.close = None
        self.quit()
        self.w.tick()
        self.assertTrue(self.w.exists)
        separate = Window()
        separate.commands[dc.MAC_QUIT] = "intact"
        self.install(separate)
        self.assertEqual(separate.commands, {dc.MAC_QUIT: "intact"})
        self.assertFalse(hasattr(separate, "_grandfa_mac_quit"))

    def test_release_only_for_current_root(self):
        self.w.destroyed(NS(widget=Window(self.w)))
        self.assertIs(self.w.commands[dc.MAC_QUIT], self.quit)
        self.w.destroyed(NS(widget=self.w))
        self.assertEqual(self.w.commands, {})
        self.assertIsNone(self.quit.current)

    def test_other_displays(self):
        for kind in ("x11", "win32"):
            w = Window()
            w.os = kind
            self.install(w)
            dc.bind_close(w, lambda: self.notes.append(kind))
            self.assertEqual(w.commands, {})
            dc.request_close(w)
        self.assertEqual(self.notes, ["x11", "win32"])


if __name__ == "__main__":
    unittest.main()
