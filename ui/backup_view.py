"""Accueil des spectacles. Les raccourcis restent sur cet ordinateur."""

from datetime import datetime, timezone
from pathlib import Path
import queue
from dataclasses import replace
import shutil
import threading
import tkinter as tk
from tkinter import filedialog

if __package__:
    from . import brand, build_info, desk_welcome, show_catalog, show_launch, show_recent, startup as home
else:
    import brand, build_info, desk_welcome, show_catalog, show_launch, show_recent, startup as home

BLACK, EVEN, ODD, BLUE = "#060910", "#111a28", "#172234", "#234b71"
TEXT, MUTED, GOLD = "#dddde5", "#b1b1bb", "#ffdb19"
KEY, HOT, FACE, EDGE = "#27272e", "#53535e", "#9999ac", "#38383e"


class Key(home.Action):
    def __init__(self, parent, title, command, width=144, *, symbol=None, style="", primary=False):
        self.style = style
        super().__init__(parent, title, command, width, symbol, primary=primary)

    def paint(self, _event=None):
        w = self.winfo_width() if self.winfo_width() > 1 else int(self["width"])
        h = self.winfo_height() if self.winfo_height() > 1 else int(self["height"])
        self.delete("all")
        nav = self.style == "head"
        check = self.style == "check"
        close = self.symbol == "close"
        fill = FACE if close else HOT if nav or self.active else KEY
        ink = GOLD if self.active and not nav else TEXT
        if not self.enabled:
            fill, ink = "#17171c", "#90909a"
        elif self.down:
            fill, ink = GOLD, BLACK
        elif self.over:
            fill = "#676776" if nav or self.active else EDGE
        edge = GOLD if self.focused and self.enabled else "#696979" if nav else fill
        # A compact continuous row for selectors. Other actions have rounded ends.
        r = 0 if nav or check else min(6, w // 4, h // 4)
        self.create_polygon(
            1 + r,
            1,
            w - 1 - r,
            1,
            w - 1,
            1,
            w - 1,
            1 + r,
            w - 1,
            h - 1 - r,
            w - 1,
            h - 1,
            w - 1 - r,
            h - 1,
            1 + r,
            h - 1,
            1,
            h - 1,
            1,
            h - 1 - r,
            1,
            1 + r,
            1,
            1,
            fill=fill,
            outline=edge,
            smooth=True,
            splinesteps=8,
        )
        if self.primary and not nav and self.enabled:
            self.create_line(6, 2, w - 6, 2, fill=GOLD if not self.down else BLACK, width=2)
        if check:
            x, y = 19, h // 2
            self.create_rectangle(x - 8, y - 8, x + 8, y + 8, fill="#24242a", outline=ink, width=1)
            if self.active:
                self.create_line(x - 5, y, x - 1, y + 4, x + 6, y - 5, width=3, fill=GOLD, joinstyle="round")
        elif self.symbol == "back":
            x, y = 19, h // 2
            self.create_polygon(
                x - 9, y, x, y - 9, x, y - 4, x + 9, y - 4, x + 9, y + 4, x, y + 4, x, y + 9, fill=ink
            )
        elif self.symbol:
            home.icon(self, self.symbol, w / 2 if close else 20, h / 2, ink)
        if self.title and self.subtitle:
            center = (w + (26 if self.symbol else 0)) / 2
            color = GOLD if self.enabled and self.primary and not self.down else ink
            self.create_text(center, h/2 - 7, text=self.title, font=home.font(14, True), fill=color)
            self.create_text(center, h/2 + 10, text=self.subtitle, font=home.font(12),
                             fill=BLACK if self.down else MUTED if self.enabled else ink)
        elif self.title:
            self.create_text(
                (w + (26 if check or self.symbol else 0)) / 2,
                h / 2,
                text=self.title,
                font=home.font(14),
                fill=ink,
            )
        if nav and self.active and not close:
            self.create_line(2, h - 2, w - 2, h - 2, width=2, fill=GOLD)


def setup(home_ui):
    h = home_ui
    # Ce bandeau contient déjà le titre, le logo et la croix de fermeture.
    h.win._grandfa_display = True
    h.win.configure(padx=0, pady=0, bg=BLACK)
    h.win.title(build_info.PRODUCT + "   /   Mes spectacles")
    head = tk.Frame(h.win, bg=brand.NAVY)
    head.pack(fill="x")
    # Keep the original wordmark at its natural aspect ratio. Only the
    # empty margins are outside this fixed-height strip on small displays.
    mark = tk.Canvas(head, width=152, height=46, highlightthickness=0, bd=0, bg=brand.NIGHT)
    mark.pack(side="left", fill="y")
    mark.configure(cursor="hand2", takefocus=1)
    for sequence in ("<ButtonRelease-1>", "<Return>", "<space>"):
        mark.bind(sequence, lambda _event: desk_welcome.show(h))
    mark.art = brand.image(mark, brand.WORD, 152, 46)
    if mark.art:
        mark.create_image(76, 23, image=mark.art)
    else:
        mark.create_text(76, 23, text=build_info.NAME, fill=TEXT, font=home.font(17, True))
    h.title = home.label(head, "Mes spectacles", brand.LIGHT, 16, True, width=1)
    h.title.pack(side="left", fill="x", expand=True, padx=4)
    h.context = home.label(head, "", MUTED, 13)
    h.context.pack(side="left", padx=7)
    footer = tk.Frame(h.win, bg=brand.NAVY)
    footer.pack(side="bottom", fill="x")
    logo = tk.Canvas(footer, width=47, height=47, bg=brand.NIGHT, bd=0, highlightthickness=0)
    logo.pack(side="left", padx=(0, 1))
    logo.art = brand.image(logo, brand.LAMP, 47, 47)
    if logo.art:
        logo.create_image(23, 23, image=logo.art)
    else:
        home.icon(logo, "open", 23, 23, TEXT)
    field = tk.Frame(footer, bg=brand.NAVY)
    field.pack(side="left", fill="x", expand=True, padx=12)
    home.label(field, "Bêta " + build_info.RELEASE, brand.GOLD, 13, True).pack(side="left")
    h.status = home.label(field, "", MUTED, 13, width=1)
    h.status.pack(side="left", fill="x", expand=True, padx=(13, 4))
    h.nav = {}
    for key, title, symbol, width in (
        ("open", "Spectacles", None, 115),
        ("new", "Nouveau", None, 123),
        ("guest", "Poste invité", "guest", 133),
        ("diagnostic", "Diagnostic", "diagnostic", 136),
        ("guide", "F1   Aide", "guide", 114),
    ):
        nav = key in ("open", "new")
        button = Key(
            head if nav else footer,
            title,
            lambda k=key: h.choose_page(k),
            width,
            symbol=symbol,
            style="head" if nav else "",
        )
        button.bind("<Up>", lambda _, k=key: h.step(k, -1))
        button.bind("<Down>", lambda _, k=key: h.step(k, 1))
        h.nav[key] = button
    h.quit_button = Key(head, "", h.close, 48, style="head", symbol="close")
    h.quit_button.pack(side="right")
    h.volume = Key(head, "Local…", lambda: h.backup.choose_device(), 133, style="head")
    h.volume.pack(side="right", padx=(1, 0))
    for key in ("new", "open", "guide", "diagnostic", "guest"):
        h.nav[key].pack(side="right", padx=(1, 0))
    panel = tk.Frame(h.win, bg=BLACK)
    panel.pack(fill="both", expand=True)
    h.intro = home.label(panel, "", MUTED, 15, width=1, height=2, wraplength=530)
    h.intro.bind("<Configure>", lambda e: h.intro.configure(wraplength=max(1, e.width - 6)))
    h.pages = {
        kind: tk.Frame(
            panel,
            bg=BLACK if kind == "show" else home.PANEL,
            padx=0 if kind == "show" else 10,
            pady=0 if kind == "show" else 7,
        )
        for kind in ("show", "guide", "tool", "prisme")
    }
    h.backup = Backup(h, h.pages["show"])
    h.tool_layout(h.pages["tool"])
    h.guide_layout(h.pages["guide"])


def drive(path):
    if not path:
        return "Local…", ""
    root = Path(path.anchor)
    if path.parts[:2] == ("/", "Volumes") and len(path.parts) > 2:
        root = Path(*path.parts[:3])
    display = root.name or root.drive or "Local"
    title = display if len(display) <= 13 else display[:12] + "…"
    try:
        usage = shutil.disk_usage(path)
        return title, f"Free Space: {usage.free*100//max(1,usage.total)}% ({usage.free//10**9} GB)"
    except (OSError, ValueError):
        return title, "Espace non disponible"


class Browser:
    """Only a click, key or drag in this canvas can change the current row."""

    def __init__(self, page, parent):
        self.page = page
        self.table = tk.Canvas(
            parent, highlightthickness=0, bg=BLACK, bd=0, takefocus=1, height=175, width=10
        )
        self.table.bind("<Configure>", self.paint)
        self.table.bind("<Button-1>", self.press)
        self.table.bind("<Double-Button-1>", self.double)
        self.table.bind("<B1-Motion>", self.drag)
        self.table.bind("<ButtonRelease-1>", self.release)
        self.table.bind("<FocusOut>", self.blur)
        self.table.bind("<MouseWheel>", self.wheel)
        self.table.bind("<Button-4>", lambda _: self.scroll(-3))
        self.table.bind("<Button-5>", lambda _: self.scroll(3))
        self.table.bind("<Key>", self.key)
        self.head = 34
        self.rh = 34
        self.steps = 6
        self.offset = 0
        self.catalog = None
        self.parent = None
        self.rows = ()
        self.chosen = self.pressed = None
        self.serial = 0
        self.busy = False
        self.timer = None
        self.order, self.desc = "date", True
        self.recent_order = None
        self.last_row_click = self.double_key = None

    def select_folder(self):
        h = self.page.h
        if h.mode != "open" or h.choosing or h.closed or self.busy:
            return
        h.choosing = True
        try:
            result = filedialog.askdirectory(
                parent=h.win, title="Dossier contenant les spectacles", mustexist=True
            )
            if result and not h.closed:
                self.read(home.Directory.inspect(result))
        except (RuntimeError, OSError, ValueError, tk.TclError) as exc:
            if not h.closed:
                h.note(home.error_message(exc), home.ERROR)
        finally:
            h.choosing = False

    def read(self, folder):
        if self.busy or self.page.h.closed:
            return
        self.parent = folder
        self.chosen = None
        self.busy = True
        self.serial += 1
        self.pressed = None
        self.catalog = None
        self.rows = ()
        self.page.h.folders["open"] = None
        self.page.h.show_folder()
        self.page.h.note("Lecture des dossiers…")
        result = queue.SimpleQueue()

        def worker():
            try:
                result.put((show_catalog.scan(folder), None))
            except (ValueError, OSError, RuntimeError, NotImplementedError) as exc:
                result.put((None, home.error_message(exc)))
            except Exception:
                result.put((None, "Lecture des spectacles indisponible."))

        try:
            threading.Thread(target=worker, daemon=True, name="Lanterne Shows").start()
        except RuntimeError:
            self.busy = False
            self.page.h.note("Lecture des spectacles indisponible.", home.ERROR)
            return
        self.poll(result)

    def poll(self, result):
        self.timer = None
        h = self.page.h
        if h.closed:
            return
        try:
            catalog, error = result.get_nowait()
        except queue.Empty:
            self.timer = h.win.after(40, self.poll, result)
            return
        self.busy = False
        self.catalog = catalog
        if h.mode != "open" or h.folders["open"]:
            return
        self.page.h.show_folder()
        if error:
            h.note(error, home.ERROR)

    def filter(self, *_):
        self.serial += 1
        self.pressed = None
        self.rows = ()
        if self.catalog:
            records = tuple(
                row for e in self.catalog.entries if (row := e.filtered(self.page.accept)) is not None
            )
            self.rows = show_catalog.visible(
                replace(self.catalog, entries=records), self.page.query.get(), self.order, self.desc
            )
        elif self.parent is None:
            self.rows = self.page.recent.rows(self.page.query.get(), self.recent_order)
            if self.chosen is None and self.rows and not self.page.query.get():
                self.chosen = self.rows[0].key
        self.last_row_click = self.double_key = None
        self.offset = 0
        self.reveal()
        if self.page.h.mode == "open" and not self.page.h.folders["open"]:
            self.paint()
            self.page.ready()

    def reveal(self):
        i = show_catalog.index(self.rows, self.chosen)
        if i is None:
            return
        self.offset = max(0, min(i, max(self.offset, i - self.steps + 1)))

    def focus(self, index):
        if 0 <= index < len(self.rows):
            self.chosen = self.rows[index].key
            self.reveal()
            self.paint()
            self.page.ready()
        return "break"

    def selected(self):
        i = show_catalog.index(self.rows, self.chosen)
        return self.rows[i] if i is not None else None

    def activate(self, *, load=False):
        h = self.page.h
        row = self.selected()
        if h.mode != "open" or h.folders["open"] or h.choosing or h.closed or row is None or self.busy:
            return
        if self.parent is None:
            return self.page.recent.open(history=not load)
        try:
            folder = show_catalog.revalidate(self.parent, row, home.Directory.inspect)
            index = show_launch.show_copy.NAMES.index(row.source)
            # A refreshed list must never pick another file by accident.
            plan = show_launch.Opening.choose(folder, index)
            if plan.stamp != row.stamp:
                raise ValueError("Fichier modifié. Utilise F5 pour relire les spectacles.")
        except (ValueError, RuntimeError, OSError) as exc:
            h.note(home.error_message(exc), home.ERROR)
            return
        if load and row.primary:
            h.finish("load", plan)
        else:
            h.folders["open"] = folder
            h.show_folder()
            h.mark(index)

    def sort(self, key):
        if key not in ("date", "name", "size"):
            return
        if self.parent is None:
            old, reverse = self.recent_order or (None, False)
            self.recent_order = key, not reverse if old == key else key != "name"
        else:
            self.desc = not self.desc if self.order == key else key != "name"
            self.order = key
        self.filter()

    def wheel(self, ev):
        if ev.delta:
            self.scroll(-1 if ev.delta > 0 else 1)
        return "break"

    def scroll(self, delta):
        self.pressed = None
        self.offset = max(0, min(max(0, len(self.rows) - self.steps), self.offset + delta))
        self.paint()
        return "break"

    def key(self, ev):
        key = ev.keysym
        if key in ("Return", "KP_Enter"):
            self.activate(load=True)
            return "break"
        if key in ("Home", "End"):
            return self.focus(0 if key == "Home" else len(self.rows) - 1)
        delta = {"Down": 1, "Up": -1, "Prior": -self.steps, "Next": self.steps}.get(key)
        if delta is not None:
            i = show_catalog.index(self.rows, self.chosen)
            return self.focus(max(0, min(len(self.rows) - 1, (i + delta) if i is not None else 0)))

    def bounds(self):
        w = max(40, self.table.winfo_width() - 12)
        return (0, min(166, int(0.229 * w)), int(0.495 * w), w - min(110, int(0.14 * w)), w)

    def at(self, x, y):
        if min(x, y) < 0 or x >= self.table.winfo_width() or y >= self.table.winfo_height():
            return
        edges = self.bounds()
        if x >= edges[-1]:
            return ("scroll",)
        if y < self.head:
            col = next(i for i in range(4) if x < edges[i + 1])
            return ("sort", ("date", "name", None, "size")[col])
        i = (y - self.head) // self.rh
        if 0 <= i < self.steps and self.offset + i < len(self.rows):
            return ("row", self.offset + i)

    def double(self, ev):
        # Only a second click on the same, still-selected row may open it.
        self.press(ev)
        target = self.at(ev.x, ev.y)
        if (target and target[0] == "row" and self.rows[target[1]].key == self.chosen
                and self.last_row_click == (self.serial, self.chosen)):
            self.double_key = self.chosen
        return "break"

    def press(self, ev):
        self.double_key = None
        self.table.focus_set()
        self.pressed = (self.serial, self.at(ev.x, ev.y), ev.y, self.offset)
        if self.pressed[1] == ("scroll",):
            self.drag(ev)
        return "break"

    def drag(self, ev):
        if not self.pressed:
            return "break"
        _, target, sy, offset = self.pressed
        mx = max(0, len(self.rows) - self.steps)
        if target == ("scroll",):
            self.offset = min(mx, max(0, round((ev.y - self.head) * mx / max(1, self.steps * self.rh))))
        elif abs(ev.y - sy) > 7:
            self.pressed = (self.serial, None, sy, offset)
            self.offset = max(0, min(mx, offset + round((sy - ev.y) / self.rh)))
        self.paint()
        return "break"

    def release(self, ev):
        press, self.pressed = self.pressed, None
        if (
            not press
            or self.page.h.closed
            or self.page.h.choosing
            or self.page.h.mode != "open"
            or self.page.h.folders["open"]
        ):
            return "break"
        serial, target, _, _ = press
        if target and serial == self.serial and target == self.at(ev.x, ev.y):
            if target[0] == "row":
                launch = self.double_key is not None and self.double_key == self.rows[target[1]].key
                self.focus(target[1])
                self.last_row_click = self.serial, self.chosen
                if launch:
                    self.double_key = None
                    self.activate(load=True)
            elif target[0] == "sort":
                self.sort(target[1])
        return "break"

    def blur(self, _):
        self.pressed = None

    def paint(self, _=None):
        c = self.table
        if not c.winfo_exists():
            return
        c.delete("all")
        edges = self.bounds()
        w = edges[-1]
        h = max(0, c.winfo_height() - self.head)
        self.steps = max(1, h // self.rh)
        self.offset = min(self.offset, max(0, len(self.rows) - self.steps))
        if c.winfo_width() < 80:
            return

        def cell(y, idx, text, fill, color=TEXT, align="w", arrow=""):
            x, r = edges[idx : idx + 2]
            bottom = y + (self.head if not y else self.rh)
            c.create_rectangle(x, y, r - 1, bottom - 1, fill=fill, outline="")
            font = home.font(14)
            margin = 8
            space = max(0, r - x - 2 * margin - (16 if arrow else 0))
            value = str(text)
            measure = lambda t: int(c.tk.call("font", "measure", font, t))
            if measure(value) > space:
                i, j = 0, len(value)
                while i + 1 < j:
                    m = (i + j) // 2
                    if measure(value[:m] + "…") <= space:
                        i = m
                    else:
                        j = m
                value = value[:i] + "…" if space >= measure("…") else ""
            xx = {"w": x + margin, "center": (r + x - (14 if arrow else 0)) / 2, "e": r - margin}[align]
            c.create_text(xx, (y + bottom) / 2, text=value, fill=color, font=font, anchor=align)
            if arrow:
                c.create_text(r - 12, (y + bottom) / 2, text=arrow, font=home.font(10), fill=TEXT)

        recent = self.parent is None
        if recent and not self.rows and not self.page.h.folders["open"] and h > 84:
            pref = self.page.recent.preference
            empty = not (pref and pref.entries)
            title = "Retrouver un spectacle" if empty else "Aucun spectacle pour ce filtre"
            hint = ("Dossier… ouvre un spectacle.\nPour en ajouter plusieurs, choisis Bibliothèque… puis Ajouter aux récents."
                    if empty else "Efface la recherche ou réactive les types de sauvegarde.")
            c.create_text(w/2, h*.44, text=title, font=home.font(18, True), fill=TEXT)
            c.create_text(w/2, h*.44+36, text=hint, justify="center", width=max(1, w-20),
                          font=home.font(14), fill=MUTED)
            return
        current, desc = (self.recent_order or (None, False)) if recent else (self.order, self.desc)
        for i, (title, order) in enumerate(
            (("Enregistré le", "date"), ("Spectacle", "name"), ("Dossier" if recent else "Versions", ""),
             ("Taille", "size"))
        ):
            arrow = ("▼" if desc else "▲") if order == current else ""
            cell(0, i, title, EVEN if i % 2 == 0 else ODD, TEXT, "center", arrow)
        for i, e in enumerate(self.rows[self.offset : self.offset + self.steps]):
            fill = BLUE if e.key == self.chosen else ODD if (i + self.offset) % 2 else EVEN
            try:
                dt = datetime.fromtimestamp(e.date).strftime("%d.%m.%Y %H:%M")
            except (OSError, ValueError, OverflowError):
                dt = "—"
            label = "Manuel" if e.primary else "Reprise"
            detail = f"{label}  ·  {e.count} " + ("version" if e.count == 1 else "versions")
            if recent:
                detail = e.path.parent.name or str(e.path.parent)
                if e.key in self.page.recent.unavailable:
                    detail = "Indisponible"
                elif not e.primary:
                    detail = "Copie  ·  " + detail
            for j, t in enumerate((dt, e.name, detail, home.size_text(e.size))):
                cell(
                    self.head + i * self.rh,
                    j,
                    t,
                    fill,
                    GOLD if j == 2 and (not e.primary or (recent and e.key in self.page.recent.unavailable)) else TEXT,
                    "center" if j == 0 else "e" if j == 3 else "w",
                )
        if len(self.rows) > self.steps:
            track = self.steps * self.rh
            thumb = max(22, round(track * self.steps / len(self.rows)))
            y = self.head + round((track - thumb) * self.offset / (len(self.rows) - self.steps))
            c.create_rectangle(w + 2, self.head, w + 11, self.head + track, fill=EVEN, outline="")
            c.create_rectangle(w + 2, y, w + 11, y + thumb, fill=FACE, outline="")


class RecentBar:
    """Liste privée sur l’accueil, sans consultation des dossiers avant le choix."""

    def __init__(self, page, panel):
        self.page = page
        self.frame = tk.Frame(panel, bg=EVEN)
        self.memory = Key(self.frame, "Mémoriser", self.toggle, 138, style="check")
        self.memory.pack(side="left")
        self.resume = Key(self.frame, "Ouvrir le spectacle", self.open, 199, symbol="open", primary=True)
        self.resume.pack(side="right")
        self.forget = Key(self.frame, "Oublier", lambda: self.toggle(forget=True), 94)
        self.forget.pack(side="right", padx=(0, 4))
        info = tk.Frame(self.frame, bg=EVEN)
        info.pack(fill="x", expand=True, padx=12, pady=4)
        self.caption = home.label(info, "", TEXT, 14, True, width=1)
        self.caption.pack(fill="x")
        self.path = tk.Entry(info, width=1, fg=MUTED, readonlybackground=EVEN, font=home.font(13),
                             bd=0, highlightthickness=0, exportselection=False, selectbackground=BLUE,
                             selectforeground=TEXT)
        self.path.pack(fill="x", pady=(2, 0))
        self.read()

    def read(self):
        self.unavailable = set()
        try:
            self.preference = show_recent.Recent.read()
        except (OSError, RuntimeError, ValueError):
            self.preference = None

    @staticmethod
    def row(plan):
        """Métadonnées retenues, sans stat ni connexion à un volume absent."""
        folder, stamp = plan.folder, plan.stamp
        name = show_recent.FILES[plan.source][1]
        return show_catalog.Entry(folder.path.name, folder.path, stamp[3] / 1e9, stamp[2], name,
                                  1, (0, 0), (folder.device, folder.inode), stamp, ())

    def rows(self, query, order):
        if not self.preference:
            return ()
        items = tuple(self.row(p) for p in self.preference.entries
                      if self.page.accept(show_recent.FILES[p.source][1]))
        needle = show_catalog._fold(query.strip())
        matches = tuple(e for e in items if needle in show_catalog._fold(str(e.path)))
        if order is None:
            return matches
        return show_catalog.visible(show_catalog.Catalog(matches, 0, False, 0), "", *order)

    def selected(self):
        pref, row = self.preference, self.page.browser.selected()
        if pref and row:
            return next((p for p in pref.entries if self.row(p) == row), None)
        return None

    def refresh(self):
        pref = self.preference
        choice = self.selected()
        count = len(pref.entries) if pref else 0
        title = "Spectacles récents" + (f"   ·   {count}" if count else "")
        if pref is None:
            line = "Liste indisponible. Utilise Dossier… ou Bibliothèque…"
        elif not pref.enabled:
            line = "Active Mémoriser pour retrouver tes spectacles ici."
        elif not count:
            line = ("Enregistre un spectacle pour le retrouver ici." if pref._raw is None else
                    "Tes spectacles apparaîtront ici après ouverture ou enregistrement.")
        elif not choice:
            line = "Sélectionne un spectacle dans la liste."
        else:
            label, name = show_recent.FILES[choice.source]
            title = f"{choice.folder.path.name}   ·   {label}"
            line = str(choice.folder.path / name)
        self.caption.configure(text=title)
        self.path.configure(state="normal", takefocus=int(bool(choice)))
        self.path.delete(0, "end")
        self.path.insert(0, line)
        self.path.configure(state="readonly")
        self.path.xview_moveto(1 if choice else 0)
        for button in (self.memory, self.page.new_memory):
            button.update_state(active=bool(pref and pref.enabled), enabled=pref is not None, down=False)
        self.page.new_title.configure(text=(
            "Liste indisponible. Tu peux quand même créer ton spectacle." if pref is None else
            "Une fois enregistré, ce spectacle apparaîtra dans Mes spectacles." if pref.enabled else
            "Active Mémoriser pour retrouver ce spectacle après enregistrement."
        ))
        self.forget.update_state(enabled=bool(choice), down=False)
        available = choice is not None and self.row(choice).key not in self.unavailable
        title = "Choisir la version" if choice and choice.source != "SHOW" else "Ouvrir le spectacle"
        self.resume.update_state(title=title, enabled=available, down=False)

    def active(self):
        h = self.page.h
        return (not h.closed and not h.choosing and h.mode == "open" and not h.folders["open"]
                and not self.page.browser.parent and not self.page.browser.busy and self.preference is not None)

    def toggle(self, forget=False, *, creating=False):
        h = self.page.h
        if creating:
            if h.mode != "new" or h.closed or h.choosing or self.preference is None or forget:
                return
        elif not self.active() or (forget and self.selected() is None):
            return
        error = False
        try:
            self.preference = self.preference.forget(self.selected()) if forget else self.preference.toggle()
            self.unavailable.clear()
        except (OSError, RuntimeError, ValueError):
            self.preference = None
            error = True
        browser = self.page.browser
        if not browser.parent:
            browser.chosen = None
            browser.filter()
        self.refresh()
        if error:
            h.note("Réglage non confirmé. Reviens aux spectacles et utilise F5.", home.ERROR)

    def add_library(self):
        h, browser = self.page.h, self.page.browser
        if (h.closed or h.choosing or h.mode != "open" or h.folders["open"] or not browser.parent
                or browser.busy or not self.preference or not self.page.index_all.enabled):
            return
        count = len(self.preference.entries)
        try:
            self.preference = self.preference.add_library(browser.rows)
        except (OSError, RuntimeError, ValueError):
            self.page.index_all.update_state(enabled=False)
            h.note("Liste modifiée ou indisponible. Reviens aux spectacles puis utilise F5.", home.ERROR)
            return
        added = len(self.preference.entries) - count
        self.refresh()
        self.page.ready()
        h.note(f"Ajouts aux récents · {added}    Clique sur Retour pour voir la liste.")

    def open(self, *, history=False):
        if not self.active() or not self.resume.enabled:
            return
        h = self.page.h
        choice = self.selected()
        if choice is None:
            return
        try:
            plan = self.preference.recall(choice)
        except (OSError, RuntimeError, ValueError):
            self.unavailable.add(self.row(choice).key)
            self.page.browser.paint()
            self.page.ready()
            h.note("Spectacle indisponible. Rebranche le disque et utilise F5 ou choisis Dossier…", home.ERROR)
            return
        if plan is not None and not history:
            h.finish("load", plan)
            return
        h.folders["open"] = choice.folder
        h._journal_choice = choice.folder, None, None
        h.show_folder()
        if h.folders["open"] and h.snapshot:
            h.title.configure(text="Versions   /   " + choice.folder.path.name)
            if plan is not None:
                h.mark(0)
            else:
                why = ("La sauvegarde a changé." if choice.source == "SHOW"
                       else "Dernière ouverture · " + show_recent.FILES[choice.source][0] + ".")
                h.note(why + " Vérifie la date puis choisis la version à ouvrir.", home.GOLD)
            h.saves.focus_set()


class Backup:
    def __init__(self, h, panel):
        self.h = h
        self.query = tk.StringVar(h.win)
        self.checked = [True] * 4
        self.filtered_out = False
        self.stamps = ()
        self.named = False
        self.bar = tk.Frame(panel, bg=BLACK)
        self.bar.pack(fill="x", padx=(14, 12), pady=(1, 4))
        self.back = Key(self.bar, "Retour", self.go_back, 94, symbol="back")
        self.back.pack(side="left", padx=(0, 12))
        self.space = home.label(self.bar, "", TEXT, 13, width=25)
        self.space.configure(anchor="ne")
        self.space.pack(side="right", fill="y", pady=(2, 0))
        self.tools = tk.Frame(self.bar, bg=BLACK)
        self.tools.pack(side="left", fill="x", expand=True)
        self.clear = Key(self.tools, "Effacer", self.clear_text, 73)
        self.clear.pack(side="right")
        self.box = tk.Frame(self.tools, bg=KEY, highlightbackground="#b6b6c2", highlightthickness=2)
        self.box.pack(fill="both", expand=True)
        kb = tk.Canvas(self.box, width=43, height=38, highlightthickness=0, bd=0, bg=KEY)
        kb.pack(side="left")
        kb.create_rectangle(10, 12, 32, 25, outline=TEXT)
        for y in (14, 17, 20):
            for x in range(12, 31, 3):
                kb.create_line(x, y, x + 1, y, fill=TEXT)
        kb.create_line(15, 23, 27, 23, fill=TEXT)
        self.glass = tk.Canvas(self.box, width=32, height=38, highlightthickness=0, bd=0, bg=KEY)
        self.glass.pack(side="right")
        self.glass.create_oval(5, 10, 18, 23, outline=TEXT, width=2)
        self.glass.create_line(16, 21, 24, 29, fill=TEXT, width=3)
        h.location = home.field(self.box, h.path, True)
        h.name_entry = home.field(self.box, h.name)
        self.filter = home.field(self.box, self.query)
        for e in (h.location, h.name_entry, self.filter):
            e.configure(
                bg=KEY,
                readonlybackground=KEY,
                highlightthickness=0,
                fg=TEXT,
                exportselection=False,
                insertbackground=TEXT,
                selectbackground=BLUE,
                selectforeground=TEXT,
            )
        self.filter.bind("<Return>", lambda _: self.browser.focus(0))
        self.filter.bind("<Down>", lambda _: self.go_table())
        kb.bind("<Button-1>", lambda _: self.edit_focus())
        self.glass.bind("<Button-1>", lambda _: self.edit_focus())

        self.bottom = tk.Frame(panel, bg=BLACK)
        self.bottom.pack(side="bottom", fill="x", padx=(12, 13), pady=(0, 11))
        self.recent = RecentBar(self, panel)
        self.side = tk.Frame(panel, bg=BLACK, width=202)
        self.side.pack(side="right", fill="y", padx=(10, 13), pady=(0, 13))
        self.body = tk.Frame(panel, bg=BLACK)
        self.body.pack(fill="both", expand=True, padx=(5, 0))
        h.info = home.label(self.body, "", MUTED, 14, height=2, width=1, wraplength=530)
        h.info.pack(side="bottom", fill="x", padx=9, pady=(5, 8))
        h.info.bind("<Configure>", lambda e: h.info.configure(wraplength=max(1, e.width - 6)))
        self.browser = Browser(self, self.body)
        home.watch_write(h.win, self.query, self.browser.filter)
        self.journal_layout(self.body)
        self.form(self.body)
        h.pick = Key(self.bottom, "Dossier…", h.choose_directory, 114, symbol="open")
        h.pick.pack(side="left")
        self.collection = Key(self.bottom, "Bibliothèque…", self.browser.select_folder, 124)
        h.example_button = Key(self.bottom, "Essais…", h.example, 112, symbol="prisme")
        h.copy_button = Key(self.bottom, "Dupliquer…", h.open_copy, 136, symbol="copy")
        h.refresh_button = Key(self.bottom, "F5", lambda: h.shortcut("refresh"), 63, symbol="refresh")
        h.start_button = Key(self.bottom, "Ouvrir le pupitre", h.submit, 161)
        self.load = Key(self.bottom, "Ouvrir le spectacle", self.load_selection, 202, symbol="open", primary=True)
        self.inspect = Key(self.bottom, "Versions", self.browser.activate, 110)
        self.options = tk.Frame(self.side, bg=BLACK)
        self.tabs = []
        for i, name in enumerate(("Manuelle", "Automatique", "Secours", "Versions précédentes")):
            btn = Key(self.options, name, lambda j=i: self.toggle(j), 202, style="check")
            btn.pack(fill="x")
            self.tabs.append(btn)
        self.all = Key(self.options, "Tout afficher", self.check_all, 202)
        self.all.pack(fill="x", pady=(2, 0))
        self.index_all = Key(self.options, "Ajouter aux récents", self.recent.add_library, 202)
        self.index_all.update_state(subtitle="Sur cet ordinateur", enabled=False)
        self.fixed = tk.Frame(self.side, bg=BLACK)
        self.new_memory = Key(self.fixed, "Mémoriser", lambda: self.recent.toggle(creating=True),
                              202, style="check")
        self.new_memory.pack(fill="x")
        self.new_title = home.label(self.fixed, "", MUTED, 14, wraplength=178, width=1)
        self.new_title.pack(fill="x", padx=9, pady=10)
        h.path_title = home.label(self.body, "", TEXT, 14)
        self.path_line = home.field(self.body, h.path, True)
        self.path_line.configure(
            readonlybackground=BLACK,
            fg=MUTED,
            highlightthickness=0,
            exportselection=False,
            font=home.font(13),
        )

    def release(self):
        # Le lecteur termine dans sa file privée, sans rappel sur une fenêtre détruite.
        if self.browser.timer is not None:
            self.h.win.after_cancel(self.browser.timer)
            self.browser.timer = None
        self.browser.busy = False
        self.query = None

    def journal_layout(self, parent):
        h = self.h
        h.saves = tk.Frame(parent, bg=BLACK, takefocus=1, highlightthickness=0)
        h.rows, h.records = [], []
        h.snapshot, h.marked = (), None
        titles = ("N°", "Source", "Version", "Fichier", "Date", "Taille")
        for col, (title, minimum) in enumerate(zip(titles, (30, 95, 92, 154, 130, 83))):
            h.saves.columnconfigure(col, minsize=minimum, weight=0 if col == 0 else 1)
            item = home.label(h.saves, title, TEXT, 14, width=1)
            item.configure(bg=ODD if col % 2 else EVEN, anchor="center")
            item.grid(row=0, column=col, sticky="nsew", padx=(0, 1), ipady=8)
        for i in range(6):
            h.saves.rowconfigure(i + 1, minsize=38)
            title, stem = home.JOURNALS[i // 2]
            version = "Précédente" if i % 2 else "Courante"
            filename = stem + (".journal.bak" if i % 2 else ".journal")
            cells = []
            for j, value in enumerate((str(i + 1), title, version, filename, "", "")):
                cell = home.label(h.saves, value, TEXT, 13, width=1)
                cell.configure(anchor="center" if not j else "e" if j == 5 else "w", padx=5)
                cell.grid(row=i + 1, column=j, sticky="nsew", padx=(0, 1), pady=(1, 0))
                cell.bind("<Button-1>", lambda event, idx=i: h.mark(idx))
                cells.append(cell)
            h.rows.append(cells)
            h.records.append(tuple(cells[-2:]))
        h.detail = home.label(h.saves, "", MUTED, 13, width=1)
        h.detail.configure(bg=KEY, padx=9, pady=7)
        h.detail.grid(row=7, column=0, columnspan=6, sticky="ew", pady=(1, 0))
        for sym, step in (("Up", -1), ("Down", 1), ("Home", -7), ("End", 7)):
            h.saves.bind("<" + sym + ">", lambda _, n=step: self.next_mark(n))

    def form(self, parent):
        h = self.h
        h.form = tk.Frame(parent, bg=BLACK)
        box = tk.Frame(h.form, bg=BLACK)
        box.pack(side="bottom", fill="x", pady=(12, 4))
        tk.Frame(box, bg=KEY, height=4).pack(fill="x", pady=(0, 10))
        home.label(box, "Emplacement du nouveau spectacle", TEXT, 14).pack(fill="x", padx=6)
        h.target = home.field(box, h.destination, True)
        h.target.configure(readonlybackground=KEY, highlightthickness=0, justify="center", font=home.font(14))
        h.target.pack(fill="x", pady=(10, 4), padx=(30, 6), ipady=25)

    def edit_focus(self):
        h = self.h
        e = h.name_entry if h.mode == "new" else h.location if h.folders["open"] else self.filter
        e.focus_set()
        e.selection_range(0, "end")

    def go_table(self):
        self.browser.table.focus_set()
        return self.browser.focus(0)

    def go_back(self):
        h = self.h
        if h.closed or h.choosing:
            return
        if h.mode != "open":
            h.choose_page("open")
        elif h.folders["open"]:
            h.folders["open"] = None
            h.show_folder()
        elif self.query.get():
            self.clear_text()
        elif self.browser.parent and not self.browser.busy:
            self.browser.parent = self.browser.catalog = self.browser.chosen = None
            h.show_folder()

    def choose_device(self):
        h = self.h
        if h.mode == "open" and not h.folders["open"]:
            self.browser.select_folder()
        elif h.mode in h.folders:
            h.choose_directory()

    def clear_text(self):
        h = self.h
        if h.mode == "new":
            h.name.set("")
        elif not h.folders["open"]:
            self.query.set("")
        else:
            self.go_back()
        self.edit_focus()

    def accept(self, name):
        i = show_launch.show_copy.NAMES.index(name)
        return self.checked[i // 2] and (not i % 2 or self.checked[3])

    def toggle(self, index):
        if self.h.mode != "open" or self.h.closed or self.h.choosing:
            return
        self.checked[index] = not self.checked[index]
        self.filters()

    def check_all(self):
        if self.h.mode != "open" or self.h.closed or self.h.choosing:
            return
        self.checked[:] = [True] * 4
        self.filters()

    def filters(self):
        h = self.h
        for item, active in zip(self.tabs, self.checked):
            item.update_state(active=active)
        if h.mode != "open":
            return
        if h.folders["open"]:
            for i, items in enumerate(h.rows):
                keep = self.accept(show_launch.show_copy.NAMES[i])
                h.saves.rowconfigure(i + 1, minsize=38 if keep else 0)
                for cell in items:
                    cell.grid() if keep else cell.grid_remove()
                if i == h.marked and not keep:
                    h.marked = None
                    self.filtered_out = True
            h.paint_rows()
        else:
            self.browser.filter()

    def next_mark(self, step):
        h = self.h
        rows = [i for i, name in enumerate(show_launch.show_copy.NAMES) if self.accept(name)]
        if rows:
            if h.marked not in rows or abs(step) > 1:
                return h.mark(rows[0] if step in (1, -7) else rows[-1])
            return h.mark(rows[max(0, min(len(rows) - 1, rows.index(h.marked) + step))])
        return "break"

    def current(self):
        h = self.h
        i = h.marked
        if i is not None:
            if 0 <= i < len(self.stamps) and self.accept(show_launch.show_copy.NAMES[i]):
                return self.stamps[i]
            return None
        if not self.filtered_out and self.stamps and self.accept("show.journal"):
            return self.stamps[0]
        return None



    def load_selection(self):
        h = self.h
        if h.mode != "open" or h.closed or h.choosing:
            return
        if not h.folders["open"]:
            return self.browser.activate(load=True)
        plan = self.current()
        if plan is None:
            return
        try:
            plan.verify()
        except (RuntimeError, OSError, ValueError) as exc:
            self.load.update_state(enabled=False)
            h.note(home.error_message(exc), home.ERROR)
            return
        h.finish("load", plan)

    def ready(self):
        h = self.h
        direct = h.folders["open"]
        if h.mode != "open":
            return
        if direct:
            target = self.current()
            self.load.update_state(title="Ouvrir le spectacle", subtitle=None, enabled=bool(target))
            return
        row = self.browser.selected()
        browse = row and not row.primary
        recent = self.browser.parent is None
        if recent:
            self.recent.refresh()
        self.load.update_state(enabled=bool(row and not recent),
                               title="Choisir la version" if browse else "Ouvrir le spectacle", subtitle=None)
        self.inspect.update_state(enabled=bool(row and (not recent or self.recent.resume.enabled)), down=False)
        pref = self.recent.preference
        self.index_all.update_state(enabled=bool(not recent and pref and len(pref.entries) < show_recent.MAX_SHOWS
                                                 and any(r.primary for r in self.browser.rows)), down=False)
        h.start_button.update_state(enabled=False)
        self.back.update_state(enabled=bool(self.browser.parent or self.query.get()))
        self.clear.update_state(enabled=bool(self.query.get()))
        lib = self.browser.catalog
        if self.browser.busy:
            h.note("Lecture des dossiers…")
        elif lib:
            suffix = f"   ·   {lib.errors} non lisibles" if lib.errors else ""
            if lib.truncated:
                suffix += "   ·   liste partielle"
            h.note(
                f"{len(self.browser.rows)} / {len(lib.entries)} spectacles" + suffix,
                home.GOLD if lib.incomplete else MUTED,
            )
        else:
            pref = self.recent.preference
            if pref and pref.entries:
                count = len(self.browser.rows)
                h.note(f"{count} / {len(pref.entries)} récents   ·   Double-clic ou Entrée pour ouvrir. "
                       "Oublier retire uniquement le raccourci.")
            else:
                h.note(("Mémoriser garde les raccourcis sur cet ordinateur. Décoche pour vider la liste."
                        if pref and pref.enabled else "Choisis Nouveau pour créer un spectacle ou Essais… pour découvrir le pupitre."))

    def read_stamps(self):
        h = self.h
        records = []
        for i, item in enumerate(h.snapshot):
            try:
                op = show_launch.Opening.choose(h.folders["open"], i) if item.size else None
            except (ValueError, RuntimeError, OSError):
                op = None
            records.append(op)
        self.stamps = tuple(records)

    def refresh(self):
        h = self.h
        if h.folders["open"]:
            h.show_folder()
        elif self.browser.parent and not self.browser.busy:
            self.browser.read(self.browser.parent)
        elif not self.browser.parent:
            self.recent.read()
            self.browser.chosen = self.browser.recent_order = None
            self.browser.filter()

    def show(self):
        h = self.h
        new = h.mode == "new"
        folder = h.folders[h.mode]
        target = folder or (None if new else self.browser.parent)
        h.title.configure(text="Nouveau spectacle" if new else "Versions" if folder else
                          "Bibliothèque" if self.browser.parent else "Mes spectacles")
        h.context.configure(text=build_info.BUILD)
        h.volume.update_state(enabled=True)
        title, free = drive(target.path if target else None)
        h.volume.update_state(title=title)
        self.space.configure(text=free)
        self.back.update_state(enabled=True)
        self.clear.update_state(enabled=True)
        h.status.configure(text="Accueil   ·   État du moteur à vérifier")
        h.path.set(str(target.path) if target else "Aucun dossier choisi")
        h.location.xview_moveto(1 if folder else 0)
        h.location.configure(fg=TEXT if folder else MUTED)
        h.pick.update_state(title="Dossier…", enabled=True)
        h.start_button.update_state(title="Créer le spectacle" if new else "Ouvrir le pupitre", subtitle=None,
                                    enabled=False, command=h.submit)
        for item in (
            h.location,
            h.name_entry,
            self.recent.frame,
            self.index_all,
            self.filter,
            h.start_button,
            self.load,
            h.copy_button,
            h.refresh_button,
            h.example_button,
            self.collection,
            self.inspect,
            self.fixed,
            self.options,
            h.saves,
            h.form,
            self.browser.table,
            self.path_line,
        ):
            item.pack_forget()
        h.snapshot, h.marked, self.stamps = (), None, ()
        self.filtered_out = False
        if new:
            if not self.named and not h.name.get():
                self.named = True
                h.name.set(datetime.now(timezone.utc).strftime("NewShow_%Y.%m.%d_%H.%M.%SUTC"))
            self.glass.pack_forget()
            h.name_entry.pack(fill="both", expand=True)
            h.name_entry.selection_range(0, "end")
            h.form.pack(fill="both", expand=True)
            self.recent.refresh()
            self.fixed.pack(side="top", fill="x")
            h.start_button.update_state(symbol="new")
            h.start_button.configure(width=202)
            h.start_button.pack(side="right")
            h.example_button.pack(side="left", padx=(5, 0))
            h.changed()
            return
        if not self.glass.winfo_manager():
            self.glass.pack(side="right")
        h.start_button.configure(width=146)
        h.start_button.update_state(symbol=None)
        self.options.pack(side="bottom", fill="x")
        if folder or self.browser.parent:
            self.load.pack(side="right")
        if folder:
            h.location.pack(fill="both", expand=True)
            try:
                files = home.inventory(folder)
            except (ValueError, RuntimeError, OSError) as exc:
                h.reject_folder(exc)
                return
            h.snapshot = files
            self.read_stamps()
            h.saves.pack(fill="both", expand=True)
            h.refresh_button.pack(side="left", padx=(4, 0))
            self.filters()
            if any(item.tone == home.GOLD for item in files):
                h.note(
                    "Certains fichiers demandent vérification. Vérifie la version avant le chargement.",
                    home.GOLD,
                )
            elif any(item.size for item in files):
                h.note("Ouvrir le spectacle retrouve ton patch. Si une session est déjà en cours, elle reste prioritaire.")
            else:
                h.note("Ce dossier n’a pas de sauvegarde. Le pupitre retrouvera la session locale ou démarrera à vide.")
            if all(item.date == "Absent" for item in files):
                self.load.pack_forget()
                h.start_button.configure(width=202)
                h.start_button.update_state(enabled=True)
                h.start_button.pack(side="right", padx=(4, 0))
            if h.engine and any(item.size for item in files):
                h.copy_button.pack(side="left", padx=(4, 0))
        else:
            self.filter.pack(fill="both", expand=True)
            self.inspect.pack(side="right", padx=(3, 9))
            self.collection.pack(side="left", padx=(4, 0))
            self.collection.update_state(enabled=not self.browser.busy)
            h.example_button.pack(side="left", padx=(4, 0))
            if self.browser.parent:
                self.index_all.pack(fill="x", pady=(3, 0))
                h.refresh_button.pack(side="left", padx=(4, 0))
                self.path_line.pack(side="bottom", fill="x", padx=9)
                self.path_line.xview_moveto(1)
            else:
                self.recent.frame.pack(before=self.side, fill="x", padx=(14, 13), pady=(0, 5))
                h.refresh_button.pack(side="left", padx=(4, 0))
            h.paint_rows()
            self.browser.table.pack(fill="both", expand=True)
            self.filters()
