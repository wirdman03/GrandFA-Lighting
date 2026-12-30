"""Desk lock for local Tk input. Playback, supervision and safety stops stay live."""

import time
import tkinter as tk

if __package__:
    from .surface_paint import BLACK, WHITE, SOFT, DIM, YELLOW, RED, GREEN
else:
    from surface_paint import BLACK, WHITE, SOFT, DIM, YELLOW, RED, GREEN


class DeskGuard:
    KEYS = ("f9", "pause")
    PATTERN = (0, 3, 1, 2)

    def __init__(self, v):
        self.v = v
        self.active = False
        self.path = ()
        self.until = 0
        self.blocked = []
        self.menus = []
        self.tag = "LanterneLocked" + str(id(self))
        for event in (
            "<ButtonPress>",
            "<ButtonRelease>",
            "<MouseWheel>",
            "<KeyPress>",
            "<KeyRelease>",
            "<B1-Motion>",
            "<<Paste>>",
            "<<Cut>>",
            "<<Undo>>",
            "<<Redo>>",
            "<<Clear>>",
        ):
            v.root.bind_class(self.tag, event, self.ignore)

    def ignore(self, event):
        if self.active:
            self.v.canvas.focus_set()
            return "break"

    def _shield(self, parent):
        # Visit existing widgets only. Never acquire a global grab or block
        # a new error dialog from the supervisor.
        for child in parent.winfo_children():
            if child is self.v.frame:
                continue
            if isinstance(child, tk.Menu):
                continue
            child.bindtags((self.tag, *child.bindtags()))
            self.blocked.append(child)
            self._shield(child)

    def _toolbar(self):
        root = self.v.root
        name = root.cget("menu")
        if not name:
            return
        menu = root.nametowidget(str(name))
        end = menu.index("end")
        for i in range((end if end is not None else -1) + 1):
            if menu.type(i) in ("cascade", "command") and menu.entrycget(i, "state") == "normal":
                self.menus.append((menu, i))
                menu.entryconfigure(i, state="disabled")

    def restore(self):
        for widget in self.blocked:
            try:
                if widget.winfo_exists():
                    widget.bindtags(tuple(tag for tag in widget.bindtags() if tag != self.tag))
            except tk.TclError:
                pass
        self.blocked.clear()
        for menu, i in self.menus:
            try:
                menu.entryconfigure(i, state="normal")
            except tk.TclError:
                pass
        self.menus.clear()

    def toggle(self):
        v = self.v
        if self.active:
            self.restore()
            self.active = False
            v.displays.lock(False)
            self.path = ()
            v.focused = v.moving = None
            v.tip = ""
            v.geometry = None
            v.entry.configure(state="normal")
            v.request()
            (v.entry if v.display.actual().command or v.keys else v.canvas).focus_set()
        elif v.active and not v.modal and not v.desk.closing:
            if v.root.grab_current() is not None:
                return
            v.blur()
            v.section.latched = False
            v.phase.cancel(True)
            v.cues.cancel()
            v.macros.cancel()
            v.extension.reset()
            v.content.reset()
            v.recipes.reset()
            v.timeline.reset()
            v.patch.reset()
            v.mapper.reset()
            v.creategroups.reset()
            v.createpresets.reset()
            v.swatches.reset()
            v.spread.reset()
            v.layout.reset()
            v.selection.reset()
            v.dmx.reset()
            v.calc.cancel()
            v.entry.delete(0, "end")
            v.entry.place_forget()
            v.entry.configure(state="disabled")
            self.active = True
            if hasattr(v.desk, "revoke_mcp"):
                v.desk.revoke_mcp()
            v.displays.lock(True)
            self.path = ()
            v.canvas.focus_set()
            try:
                self._shield(v.root)
                self._toolbar()
            except (tk.TclError, KeyError):
                self.toggle()
                v.reject("Impossible de verrouiller les fenêtres ouvertes.")
            v.request()

    def action(self, key):
        if key.startswith("stop:") and key != "stop:repere":
            self.v.release_safety(key)
            return
        if not key.startswith("corner:"):
            self.path = ()
            self.v.request()
            return
        now = time.monotonic()
        if now >= self.until:
            self.path = ()
        n = int(key[-1])
        if n == self.PATTERN[len(self.path)]:
            self.path = (*self.path, n)
        else:
            self.path = (0,) if n == 0 else ()
        self.until = now + 4.0
        if self.path == self.PATTERN:
            self.toggle()
        self.v.request()

    def draw(self, p, w, h):
        s = p.scale
        side = round(94 * s)
        p.box(0, 0, w, h, BLACK)
        p.region("locked", (0, 0, w, h))
        for i in range(4):
            x, y = (w - side if i % 2 else 0), (h - side if i >= 2 else 0)
            p.region(f"corner:{i}", (x, y, x + side, y + side))
            c = YELLOW if i in self.path else "#484851"
            a, b = x + side * 0.5, y + side * 0.5
            p.circle(a, b, 14 * s, "", c, 2)
            if i in self.path:
                p.circle(a, b, 7 * s, c, "")
        for i, j in zip(self.path, self.path[1:]):

            def center(n):
                return (w - side / 2 if n % 2 else side / 2, h - side / 2 if n >= 2 else side / 2)

            p.line(*center(i), *center(j), color="#514b2c", w=2)
        x = w / 2
        y = h / 2
        p.box(x - 265 * s, y - 147 * s, x + 265 * s, y + 159 * s, BLACK)
        p.arc(x, y - 85 * s, 20 * s, 0, 180, YELLOW, max(2, round(6 * s)))
        p.bevel(x - 29 * s, y - 85 * s, x + 29 * s, y - 43 * s, YELLOW, 4)
        p.circle(x, y - 68 * s, 5 * s, BLACK, "")
        p.line(x, y - 68 * s, x, y - 58 * s, color=BLACK, w=3)
        p.txt(x, y - 7 * s, "Desk Locked", WHITE, 31, bold=True)
        p.txt(x, y + 37 * s, "F9   /   Pause", YELLOW, 18, bold=True)
        p.txt(x, y + 70 * s, "Ou touche les coins dans cet ordre", SOFT, 15)
        p.txt(x, y + 103 * s, "↖      ↘      ↗      ↙", SOFT, 22)
        v = self.v
        state = "Lecture du pupitre indisponible"
        if v.live:
            state = f"Univers {v.universe}    ·    Séq. {v.sequence}    ·    Cue {v.data.active or '–'}"
        p.txt(x, h - 49 * s, state, SOFT if v.live else RED, 15, width=w - 2 * side - 8)
        v.safety(p, side, w - side)
        if not v.desk.lost and not v.desk.closing:
            p.button(
                (x - 79 * s, h - 113 * s, x + 79 * s, h - 72 * s),
                "stop:all",
                "Stop All",
                fg=WHITE,
                bg="#732323",
                bold=True,
            )
