"""Independent local operator windows. One Tk interpreter and one engine dispatch path."""

import tkinter as tk
from copy import copy
from dataclasses import replace

if __package__:
    from .surface_views import layout
else:
    from surface_views import layout


class LocalViews:
    """Pin one display without changing the current display in any other window.

    The board is immutable between synchronously applied edits. A saved change
    still goes through DisplayViews._save_change, including its conflict lock.
    """

    def __init__(self, board, number):
        self._board = board
        self.screen = number

    @property
    def _reload_required(self):
        return self._board._reload_required

    def _snapshot(self):
        local = copy(self._board)
        local.select_display(self.screen)
        return local

    def select_display(self, n):
        if n != self.screen:
            raise ValueError("Choisis l’écran dans Displays.")

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        value = getattr(self._snapshot(), name)
        if not callable(value):
            return value

        # A caller may have held a bound method since before a recall.
        def call(*args, **kwargs):
            original = self._board
            local = self._snapshot()
            try:
                return getattr(local, name)(*args, **kwargs)
            finally:
                # These methods only access the model and the settings file.
                # No event loop runs here, even during a failed publication.
                original._reload_required = local._reload_required
                original._original, original._saved = local._original, local._saved
                if (
                    original._desk.areas is not local._desk.areas
                    or original._desk.groups is not local._desk.groups
                    or original._desk.active is not local._desk.active
                    or original._desk.baseline is not local._desk.baseline
                ):
                    original._desk = replace(local._desk, screen=original.screen)

        return call


class Displays:
    def __init__(self, main):
        self.main = main
        self.extra = {}
        self.positions = {}
        self.stamps = {}
        self.blocked = set()
        self.last = None

    def attach_line(self):
        self.line_revision = 0
        self.local_echo = None
        self.command_line = tk.StringVar(master=self.main.root)
        # The Tcl interpreter can outlive the main desk during reattachment.
        # Only the main surface owns this trace. A secondary display may close
        # independently without interrupting the shared command line.
        if __package__:
            from .gridview import watch_write
        else:
            from gridview import watch_write
        watch_write(self.main.frame, self.command_line, self._changed)

    def _changed(self,*_):
        self.line_revision += 1
        for screen in self.all():
            if screen.active and screen.modal in ("typing", "recent"):
                screen.request()

    def all(self):
        return (self.main, *tuple(self.extra.values()))

    def shown(self, n):
        return n == 1 or n in self.extra

    def pin(self, n):
        return LocalViews(self.main.screen.views, n)

    def read(self, v, now, period):
        # Reuse an in-flight base page only when its arguments, process and
        # requested pool width match. Each receiver checks its own revision.
        if self.extra:
            ctx = (*v.context(), v.pool_count())
            for other in self.all():
                pending = other.pending
                if (
                    other is not v
                    and other.active
                    and other.process is v.process
                    and pending
                    and 0 <= now - pending[0] < period
                    and pending[1][1:] == ctx
                ):
                    return pending
        return None

    def refresh(self, force=False):
        root = self.main.screen.views
        stamp = root.stamp
        if not force and stamp == self.last:
            return
        self.last = stamp
        for v in self.all():
            model = v.screen.views
            key = (model.screen, layout(model.panes), model.active)
            if self.stamps.get(v.number, key) != key:
                # A previous edit may reach this periodic refresh during a
                # later press. The modal already cancelled all other gestures.
                if v.modal != "windows" or not v.windows.same_contact():
                    v.blur()
                v.screen.cancel()
                if v.screen.selected is not None and not any(p.id == v.screen.selected for p in model.panes):
                    v.screen.selected = None
                v.refetch = True
                v.next_read = 0
            self.stamps[v.number] = key
            v.request()

    def place(self, n):
        if n == 1:
            return self.main
        return self.extra.get(n)

    def focus(self, n):
        v = self.place(n)
        if v and not self.main.guard.active:
            v.root.deiconify()
            v.root.lift()
            v.canvas.focus_set()

    def toggle(self, n):
        if type(n) is not int or not 2 <= n <= 7:
            return
        if n in self.extra:
            self.close(n)
        else:
            try:
                self.open(n)
            except tk.TclError as exc:
                raise ValueError("Impossible d’ouvrir cet écran.") from exc

    def open(self, n):
        v = self.main
        if type(n) is not int or not 2 <= n <= 7:
            raise ValueError("Écran supplémentaire de 2 à 7 attendu.")
        if not v.active or v.guard.active or v.desk.closing or v.desk.lost:
            raise ValueError("Pupitre indisponible.")
        if n in self.extra:
            self.focus(n)
            return self.extra[n]
        top = tk.Toplevel(v.root)
        try:
            top._grandfa_display = True
            top.withdraw()
            top.title(f"GrandFA   ·   Display {n}")
            top.minsize(826, 488)
            w, h = (1110, 700) if n <= 5 else (900, 550)
            w, h = min(w, max(826, top.winfo_screenwidth() - 90)), min(
                h, max(488, top.winfo_screenheight() - 140)
            )
            top.geometry(self.positions.get(n, f"{w}x{h}+{16+14*n}+{20+12*n}"))
            child = type(v)(v.desk, top=top, displays=self, number=n)
            child.universe, child.start, child.base, child.sequence, child.cue_start = v.context()
            child.lines.extend(v.lines)
            child.feature, child.unit = v.feature, v.unit
            top.protocol("WM_DELETE_WINDOW", lambda: self.close(n))
            top.bind("<Destroy>", lambda e: self._gone(e, n, child), add="+")
            child.show()
            self.extra[n] = child
            if v.screen.views.screen == n:
                v.screen.views.select_display(1)
                v.screen.finish(v.screen.views.active)
            top.deiconify()
        except Exception:
            self.extra.pop(n, None)
            top.destroy()
            raise
        self.refresh(True)
        return child

    def _gone(self, event, n, child):
        if event.widget is child.root and self.extra.get(n) is child:
            self.extra.pop(n)
            self.stamps.pop(n, None)
            self.blocked.discard(n)
            self.main.request()

    def close(self, n):
        child = self.extra.pop(n, None)
        if not child:
            return
        self.stamps.pop(n, None)
        self.blocked.discard(n)
        if child.root.winfo_exists():
            if child.root.state() == "normal" and child.root.winfo_ismapped():
                self.positions[n] = child.root.geometry()
            child.section.reset()
            child.reset()
            child.display.cancel_notice()
            child.active = False
            child.root.destroy()
        self.refresh(True)

    def close_all(self):
        for n in tuple(self.extra):
            self.close(n)

    def lock(self, enabled):
        for n, v in tuple(self.extra.items()):
            if enabled:
                v.section.reset()
                v.entry.delete(0, "end")
                v.reset()
                if v.root.state() != "withdrawn":
                    self.blocked.add(n)
                    v.root.withdraw()
            elif n in self.blocked:
                self.blocked.discard(n)
                v.root.deiconify()
                v.request()
