"""Pages tactiles locales. Aucun texte saisi par l'opérateur ne devient une commande."""
import json
from pathlib import Path
import time
import tkinter as tk
from tkinter import font, messagebox, ttk
from typing import NamedTuple
import unicodedata

if __package__:
    from . import desk_prompt as simpledialog
    from . import surface_cue_number as cues3
    from .local_files import LocalSetting, writer
    from .touch import snapshot
    from .wing_guard import Binding, GestureGuard, applied, pulse_busy, reading, receipt, request
    from .gridview import (BG, PANEL, FIELD, INK, DIM, EDGE, LIVE, GOLD, ERROR,
                           _button, _caption, _field, _label, _row, edited, number, watch_write)
else:
    import desk_prompt as simpledialog
    import surface_cue_number as cues3
    from local_files import LocalSetting, writer
    from touch import snapshot
    from wing_guard import Binding, GestureGuard, applied, pulse_busy, reading, receipt, request
    from gridview import (BG, PANEL, FIELD, INK, DIM, EDGE, LIVE, GOLD, ERROR,
                          _button, _caption, _field, _label, _row, edited, number, watch_write)

COLUMNS, ROWS = 8, 6
MAX_PAGES, MAX_BYTES = 16, 512 * 1024
HOLD_MS = 3000
ACTIONS = {
    "GROUP": ("Sélection · Groupe", "GROUPE"),
    "CUE": ("GO · Cue précise", "GO CUE"),
    "NEXT": ("GO · Cue suivante", "GO"),
    "BACK": ("BACK · Cue précédente", "BACK"),
    "OFF": ("OFF · Séquence", "OFF"),
    "EXEC_GO": ("GO · Exécuteur", "GO EXÉC."),
    "EXEC_OFF": ("OFF · Exécuteur", "OFF EXÉC."),
    "FLASH": ("FLASH · Maintenir", "FLASH"),
    "SOLO": ("SOLO · Maintenir", "SOLO"),
}
EXEC = {"EXEC_GO": "GO", "EXEC_OFF": "STOP", "FLASH": "FLASH", "SOLO": "SOLO"}
SINGLE = {"GROUP": "GROUP", "NEXT": "NEXT", "BACK": "BACK", "OFF": "STOP"}
COLORS = {
    "Menthe": ("#1a3935", "#7deac5"),
    "Azur": ("#1e3449", "#8fcdff"),
    "Mauve": ("#332c4c", "#cdb4ff"),
    "Ambre": ("#42331e", "#ffd07d"),
    "Corail": ("#46282c", "#ffadb2"),
    "Ardoise": ("#293740", "#ccdfe9"),
}
RESET = {"LOAD", "RESTORE", "RESUME", "STANDBY", "RECOVER", "UNDO", "REDO"}
PAD_FIELDS = ("x", "y", "w", "h", "label", "color", "action", "target", "secondary")


def clean_name(text):
    name = unicodedata.normalize("NFC", text.strip())
    if not 1 <= len(name) <= 32 or not name.isprintable():
        raise ValueError("Indiquer un nom lisible de 1 à 32 caractères, sur une ligne.")
    return name


def check_name(text):
    if type(text) is not str or clean_name(text) != text:
        raise ValueError("Nom vide, ambigu ou non normalisé.")


class Pad(NamedTuple):
    x: int
    y: int
    w: int
    h: int
    label: str
    color: str
    action: str
    target: int
    secondary: cues3.CueId

    @property
    def cells(self):
        return {(x, y) for x in range(self.x, self.x+self.w) for y in range(self.y, self.y+self.h)}

    @property
    def position(self):
        return f"{self.target}:{self.secondary}"

    @property
    def address(self):
        if self.action in EXEC:
            return f"P{self.target} · E{self.secondary}"
        if self.action == "CUE":
            return self.position
        return ("G" if self.action == "GROUP" else "S") + str(self.target)

    @property
    def hold(self):
        return self.action in ("FLASH", "SOLO")

    def validate(self):
        check_name(self.label)
        if type(self.color) is not str or self.color not in COLORS:
            raise ValueError("Couleur inconnue.")
        if type(self.action) is not str or self.action not in ACTIONS:
            raise ValueError("Action inconnue.")
        if (any(type(n) is not int for n in (self.x, self.y, self.w, self.h, self.target))
                or self.action != "CUE" and type(self.secondary) is not int):
            raise ValueError("Les positions et cibles doivent être des entiers.")
        if min(self.x, self.y, self.w, self.h) < 1 or self.x+self.w > COLUMNS+1 or self.y+self.h > ROWS+1:
            raise ValueError("La touche dépasse la grille.")
        if not 1 <= self.target <= 65535:
            raise ValueError("Numéro attendu entre 1 et 65 535.")
        if self.action in EXEC:
            if not 1 <= self.secondary <= 8:
                raise ValueError("Exécuteur attendu entre 1 et 8.")
        elif self.action == "CUE":
            if not cues3.valid(self.secondary):
                raise ValueError("Numéro de cue incorrect.")
        elif self.secondary != 0:
            raise ValueError("Seconde cible inattendue.")
        return self

    def command(self):
        self.validate()
        if self.action in EXEC:
            tail = f" {HOLD_MS}" if self.hold else ""
            return f"EXEC {self.position} {EXEC[self.action]}{tail}"
        if self.action == "CUE":
            return f"GO {self.position}"
        return f"{SINGLE[self.action]} {self.target}"


class Page(NamedTuple):
    name: str
    pads: tuple

    def validate(self):
        check_name(self.name)
        if len(self.pads) > COLUMNS*ROWS:
            raise ValueError("Trop de touches sur la page.")
        occupied = set()
        for pad in self.pads:
            cells = pad.validate().cells
            if occupied.intersection(cells):
                raise ValueError("Emplacement occupé. Déplacer ou réduire la touche.")
            occupied.update(cells)
        return self

    def replace(self, index, pad):
        pads = list(self.pads)
        if index is None:
            pads.append(pad)
        elif pad is None:
            del pads[index]
        else:
            pads[index] = pad
        return Page(self.name, tuple(pads)).validate()

    def free(self, w=1, h=1):
        occupied = {cell for pad in self.pads for cell in pad.cells}
        for y in range(1, ROWS+2-h):
            for x in range(1, COLUMNS+2-w):
                if all((cx, cy) not in occupied for cx in range(x, x+w) for cy in range(y, y+h)):
                    return x, y
        return None


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Clé JSON répétée.")
    return obj


def decode(raw):
    if len(raw) > MAX_BYTES:
        raise ValueError("Fichier d’agencements trop volumineux.")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    if (not isinstance(data, dict) or set(data) != {"version", "pages"}
            or type(data["version"]) is not int or data["version"] not in (1, 2)
            or not isinstance(data["pages"], list) or not 1 <= len(data["pages"]) <= MAX_PAGES):
        raise ValueError("Format ou nombre de pages incorrect.")
    result, names, fractional = [], set(), False
    for row in data["pages"]:
        if (not isinstance(row, dict) or set(row) != {"name", "pads"}
                or not isinstance(row["pads"], list) or len(row["pads"]) > COLUMNS*ROWS):
            raise ValueError("Page tactile incomplète ou surchargée.")
        pads = []
        for item in row["pads"]:
            if not isinstance(item, dict) or item.keys() != set(PAD_FIELDS):
                raise ValueError("Champs de touche incorrects.")
            if data["version"] == 2 and item["action"] == "CUE":
                item["secondary"] = cues3.parse_wire(item["secondary"])
                fractional |= type(item["secondary"]) is cues3.CueNumber
            pads.append(Pad(**item))
        page = Page(row["name"], tuple(pads)).validate()
        if page.name.casefold() in names:
            raise ValueError("Ce nom de page existe déjà.")
        names.add(page.name.casefold())
        result.append(page)
    if data["version"] == 2 and not fractional:
        raise ValueError("La version 2 requiert au moins une cue fractionnaire.")
    return tuple(result)


def encode(pages):
    pages = tuple(pages)
    version = 2 if any(type(p.secondary) is cues3.CueNumber for page in pages for p in page.pads) else 1

    def dump(pad):
        row = pad._asdict()
        if version == 2 and pad.action == "CUE":
            pad.validate()
            row["secondary"] = str(pad.secondary)
        return row

    return (json.dumps({"version": version, "pages": [
        {"name": page.name, "pads": [dump(p) for p in page.pads]} for page in pages]},
        ensure_ascii=False, indent=2) + "\n").encode("utf-8")


class Store:
    def __init__(self, directory):
        self.path = Path(directory) / "lanterne-layouts.json"
        self._setting = LocalSetting(self.path, MAX_BYTES)
        self.reload()

    def reload(self):
        self.error = ""
        self.original = None
        self.pages = (Page("Page 1", ()),)
        try:
            self.original = self._setting.read()
            if self.original is not None:
                self.pages = decode(self.original)
        except (ValueError, RecursionError, OSError):
            self.error = "Agencements illisibles. Écriture et conduite désactivées. Vérifier le fichier puis le relire."

    def check(self):
        if self.error:
            raise ValueError(self.error)
        if self._setting.read() != self.original:
            raise ValueError("Agencements modifiés ailleurs. Relire avant de continuer.")

    def save(self, pages):
        if self.error:
            raise ValueError(self.error)
        raw = encode(pages)
        verified = decode(raw)
        self._setting.publish(raw, self.original)
        self.pages, self.original = verified, raw


def assignments(rails):
    return {slot: (cues3.parse_address(rail.target), rail.live)
            for slot, rail in rails.items()}


def parse_wing(parts):
    """Relevé CLI simple. La conduite attend toujours une réponse étiquetée."""
    page, rails = snapshot("OK WING " + " ".join(parts))
    return page, assignments(rails)


class Layouts:
    def __init__(self, desk):
        self.desk = desk
        self.store = Store(desk.directory)
        self.win = tk.Toplevel(desk.root, bg=BG, padx=12, pady=3)
        self.win.title("GrandFA   /   Pages tactiles")
        self.win.geometry("1100x700")
        self.win.minsize(930, 640)
        self.win.protocol("WM_DELETE_WINDOW", self.request_close)
        self.closed = self.live = self.syncing = False
        self.process = self.held = self.guard = self.timer = None
        self.contact = self.drag = self.preview = None
        self.sent_at = self.wing_page = None
        self.query = self.block = self.finger = self.hold_tag = self.latest = None
        self.epoch = self.base = 0
        self.actions = {}
        self.wing_stamp = 0
        self.bindings = {}
        self.history, self.future = [], []
        self.page_id, self.selected = 0, None
        self.baseline = {}
        self.form = {key: tk.StringVar(self.win) for key in PAD_FIELDS}
        self.title = tk.StringVar(self.win)
        self.fonts = {n: font.Font(self.win, family="Helvetica", size=-n, weight="bold")
                      for n in (10, 11, 12, 14, 16, 18, 21)}
        self.build()
        for variable in self.form.values():
            watch_write(self.win, variable, self.changed)
        self.win.bind("<Escape>", self.escape)
        self.position = None
        self.win.bind("<Configure>", self.relocated, add="+")
        self.win.bind("<FocusOut>", self.blur)
        self.win.bind("<Deactivate>", self.blur)
        self.win.bind("<Unmap>", self.unmap)
        self.win.bind("<Destroy>", self.destroyed, add="+")
        self.win.bind("<ButtonRelease-1>", self.lost, add="+")
        self.focus = GestureGuard(self.canvas, lambda: self.contact is not None, self.cancel_contact)
        self.show_page(0)
        self.welcome()
        self.win.update_idletasks()
        self.win.minsize(max(930, self.win.winfo_reqwidth()), max(640, self.win.winfo_reqheight()))

    @property
    def page(self):
        return self.store.pages[self.page_id]

    def build(self):
        bar = _row(self.win)
        self.mode = _label(bar, "ÉDITION", LIVE, 15, width=11)
        self.mode.pack(side="left", padx=(0, 6))
        self.prev = _button(bar, "   ‹   ", lambda: self.switch(self.page_id-1))
        self.name = _field(bar, self.title, 16, ("Page 1",), False, True)
        self.name.bind("<<ComboboxSelected>>", lambda _: self.switch(self.name.current()))
        self.next = _button(bar, "   ›   ", lambda: self.switch(self.page_id+1))
        self.indicator = _label(bar, color=DIM, size=12)
        self.indicator.pack(side="left", padx=8)
        self.toggle = _button(bar, "Passer en conduite", self.toggle_mode)
        for widget in (self.prev, self.next, self.toggle):
            widget.pack_configure(ipady=12, ipadx=5)
        self.name.pack_configure(ipady=10)
        self.tools = _row(self.win)
        _button(self.tools, "Ajouter une page", lambda: self.page_edit("add"))
        _button(self.tools, "Renommer", lambda: self.page_edit("rename"))
        _button(self.tools, "Copier la page", lambda: self.page_edit("copy"))
        self.remove_page = _button(self.tools, "Retirer la page", lambda: self.page_edit("drop"))
        self.undo = _button(self.tools, "Annuler", self.restore)
        self.redo = _button(self.tools, "Rétablir", lambda: self.restore(True))
        _button(self.tools, "Relire", self.reload).pack_configure(side="right")
        self.band = tk.Frame(self.win, bg="#43361d", padx=9, pady=5)
        self.wing_label = _label(self.band, color=GOLD, size=13)
        self.wing_label.pack(side="left")
        _label(self.band, "FLASH et SOLO   ·   maintien 3 s maximum", GOLD, 12).pack(side="right")
        self.body = tk.Frame(self.win, bg=BG)
        self.body.pack(fill="both", expand=True, pady=2)
        self.side = tk.Frame(self.body, bg=PANEL, padx=10, pady=3)
        self.side.pack(side="right", fill="y", padx=(10, 0))
        self.canvas = tk.Canvas(self.body, bg=FIELD, width=600, height=366, highlightthickness=0,
                                borderwidth=0, cursor="hand2")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self.resized)
        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.motion)
        self.canvas.bind("<ButtonRelease-1>", self.lift)
        self.canvas.bind("<Leave>", self.leave)
        self.heading = _label(self.side, color=LIVE, size=14)
        self.heading.pack(anchor="w", pady=(0, 4))
        for key, title, choices in (("label", "Nom", ()), ("action", "Action", tuple(v[0] for v in ACTIONS.values()))):
            row = _row(self.side)
            _caption(row, title)
            _field(row, self.form[key], 19, choices, False, True)
        row = _row(self.side)
        self.primary_label = _label(row, color=DIM, size=12)
        self.primary_label.pack(side="left")
        _field(row, self.form["target"], 5, stretch=True)
        self.secondary_label = _label(row, color=DIM, size=12)
        self.secondary_label.pack(side="left")
        self.secondary = _field(row, self.form["secondary"], 8, stretch=True)
        row = _row(self.side)
        _caption(row, "Couleur")
        self.sample = tk.Frame(row, width=24, height=22)
        self.sample.pack(side="right", padx=4)
        _field(row, self.form["color"], 9, tuple(COLORS), False, True)
        for left, right in ((("x", "Colonne"), ("y", "Rangée")), (("w", "Largeur"), ("h", "Hauteur"))):
            row = _row(self.side)
            for (key, text), limit in zip((left, right), (COLUMNS, ROWS)):
                _caption(row, text)
                _field(row, self.form[key], 2, tuple(range(1, limit+1)), False, True)
        self.hint = _label(self.side, size=12, justify="left", wraplength=246, anchor="w", height=2)
        self.hint.pack(fill="x", pady=2)
        row = _row(self.side)
        self.apply_btn = _button(row, "Ajouter", self.apply, True)
        _button(row, "Réinitialiser", self.discard, True)
        row = _row(self.side)
        self.copy_btn = _button(row, "Dupliquer", self.duplicate, True)
        self.delete_btn = _button(row, "Retirer", self.delete, True)
        self.footer = _label(self.win, size=13, justify="left", anchor="w", height=2, wraplength=890)
        self.footer.pack(fill="x")
        for row in self.side.winfo_children():
            if isinstance(row, tk.Frame):
                row.pack_configure(pady=1)
        self.touch(self.win)

    @staticmethod
    def touch(parent):
        """Conserver 48 pixels par cible même lorsque le thème change la taille native."""
        for item in parent.winfo_children():
            if isinstance(item, (ttk.Button, ttk.Combobox, ttk.Entry)):
                info = item.pack_info()
                item.pack_configure(ipadx=max(int(info["ipadx"]), (49-item.winfo_reqwidth())//2),
                                    ipady=max(int(info["ipady"]), (49-item.winfo_reqheight())//2))
            elif isinstance(item, tk.Frame):
                Layouts.touch(item)

    def say(self, text, fg=DIM):
        if not self.closed:
            self.footer.configure(text=text, fg=fg)

    def welcome(self):
        if self.store.error:
            self.say(self.store.error, ERROR)
        else:
            self.say("Édition locale. Choisir une case vide pour créer une touche ou faire glisser une touche existante.")

    def values(self):
        return {key: var.get() for key, var in self.form.items()}

    def dirty(self):
        return self.values() != self.baseline

    def proposal(self):
        data = self.values()
        action = next((k for k, item in ACTIONS.items() if item[0] == data["action"]), None)
        if not action:
            raise ValueError("Choisir une action de la liste.")
        x, y, w, h = (number(data[k], "Position ou taille", 1, limit)
                      for k, limit in zip("xywh", (COLUMNS, ROWS, COLUMNS, ROWS)))
        target = number(data["target"], "Cible", 1)
        if action in EXEC:
            secondary = number(data["secondary"], "Exécuteur", 1, 8)
        elif action == "CUE":
            secondary = cues3.parse_input(data["secondary"])
        else:
            secondary = 0
        pad = Pad(x, y, w, h, clean_name(data["label"]), data["color"], action, target, secondary)
        self.page.replace(self.selected, pad)
        return pad

    def changed(self, *_):
        if self.syncing or self.closed or self.live:
            return
        action = next((k for k, item in ACTIONS.items() if item[0] == self.form["action"].get()), "")
        first = "Page " if action in EXEC else "Groupe " if action == "GROUP" else "Séq. "
        self.primary_label.configure(text=first)
        self.secondary_label.configure(text="Case " if action in EXEC else "Cue " if action == "CUE" else "— ")
        self.secondary.configure(state="normal" if action in EXEC or action == "CUE" else "disabled")
        self.sample.configure(bg=COLORS.get(self.form["color"].get(), (DIM, ERROR))[1])
        self.preview = None
        edit = self.selected is not None
        try:
            candidate = self.proposal()
            if self.dirty():
                self.preview = candidate
            valid = not edit or self.dirty()
            detail = "Maintien limité à 3 s." if candidate.hold else "Relâcher sur la même touche."
            text = f"{ACTIONS[action][1]}   ·   {candidate.address}\n{detail}"
            color = LIVE
        except ValueError as exc:
            valid = False
            text, color = str(exc), GOLD
            if not self.dirty() and not edit:
                text, color = "Donner un nom à la touche puis choisir une action.", DIM
        self.hint.configure(text=text, fg=color)
        self.heading.configure(text="MODIFIER LA TOUCHE" if edit else "NOUVELLE TOUCHE")
        self.apply_btn.configure(text="Enregistrer" if edit else "Ajouter")
        self.set_state(self.apply_btn, valid and not self.store.error)
        for button in (self.copy_btn, self.delete_btn):
            self.set_state(button, edit and not self.dirty() and not self.store.error)
        self.set_state(self.toggle, bool(self.page.pads) and not self.store.error and not self.dirty())
        self.draw()

    @staticmethod
    def set_state(widget, enabled):
        widget.configure(state="normal" if enabled else "disabled")

    def select(self, index=None, cell=None):
        self.selected = index
        if index is None:
            x, y = cell or self.page.free() or (1, 1)
            values = Pad(x, y, 1, 1, "", "Menthe", "GROUP", 1, 1)
        else:
            values = self.page.pads[index]
        self.syncing = True
        for key, val in zip(PAD_FIELDS, values):
            if key == "action":
                val = ACTIONS[val][0]
            self.form[key].set(val if key != "secondary" or val else 1)
        self.baseline = self.values()
        self.syncing = False
        self.changed()

    def show_page(self, index, selected=None):
        self.page_id = index
        self.name.configure(values=[p.name for p in self.store.pages])
        self.title.set(self.page.name)
        self.indicator.configure(text=f"{index+1} / {len(self.store.pages)}   ·   {len(self.page.pads)} touches")
        self.set_state(self.prev, index > 0)
        self.set_state(self.next, index+1 < len(self.store.pages))
        self.set_state(self.remove_page, len(self.store.pages) > 1)
        self.set_state(self.undo, bool(self.history))
        self.set_state(self.redo, bool(self.future))
        if self.live:
            self.selected = self.drag = self.preview = None
            self.update_wing()
            self.draw()
        else:
            self.select(selected)

    def discard(self):
        if not self.live:
            self.select(self.selected)
            self.welcome()

    def editable(self):
        if self.live or self.closed:
            return False
        if self.store.error or self.dirty():
            self.say(self.store.error or "Enregistrer la touche ou réinitialiser sa saisie avant de continuer.", GOLD)
            return False
        return True

    def switch(self, index):
        self.cancel_contact()
        self.title.set(self.page.name)
        if not 0 <= index < len(self.store.pages) or index == self.page_id:
            return
        if self.live or self.editable():
            self.show_page(index)
            if self.live:
                self.warn_live()
            else:
                self.welcome()

    def page_edit(self, operation):
        if not self.editable():
            return
        pages, i = list(self.store.pages), self.page_id
        if operation in ("add", "copy") and len(pages) >= MAX_PAGES:
            self.say("Limite de 16 pages atteinte.", GOLD)
            return
        if operation == "drop":
            if len(pages) > 1 and messagebox.askyesno(
                    "Retirer cette page", f"Retirer « {self.page.name} » et ses {len(self.page.pads)} touches ?",
                    parent=self.win, default="no"):
                del pages[i]
                self.write(tuple(pages), min(i, len(pages)-1))
            return
        if operation not in ("rename", "add", "copy"):
            return
        initial = self.page.name if operation == "rename" else ""
        raw = simpledialog.askstring("Pages tactiles", "Nom de la page", initialvalue=initial, parent=self.win)
        if raw is None:
            return
        try:
            name = clean_name(raw)
            page = Page(name, () if operation == "add" else self.page.pads)
            if operation == "rename":
                pages[i] = page
            else:
                pages.append(page)
                i = len(pages)-1
            self.write(tuple(pages), i)
        except ValueError as exc:
            self.say(str(exc), GOLD)

    def write(self, pages, index, selected=None, source=None):
        if self.live or self.closed:
            return
        previous = self.store.pages, self.page_id
        try:
            self.store.save(pages)
        except (ValueError, OSError) as exc:
            self.say(str(exc) if isinstance(exc, ValueError) else "Écriture locale impossible. Vérifier le dossier.", ERROR)
            return
        if source is not None:
            source.pop()
        else:
            self.future.clear()
        target = self.future if source is self.history else self.history
        target.append(previous)
        del target[:-30]
        self.show_page(index, selected)
        self.say("Agencement enregistré dans le dossier du spectacle. Aucune commande de conduite envoyée.", LIVE)

    def restore(self, redo=False):
        source = self.future if redo else self.history
        if source and self.editable():
            self.write(*source[-1], source=source)

    def apply(self):
        if self.closed or self.live:
            return
        try:
            pad = self.proposal()
            if self.selected is None or self.dirty():
                index = len(self.page.pads) if self.selected is None else self.selected
                self.replace_page(self.page.replace(self.selected, pad), index)
        except ValueError as exc:
            self.say(str(exc), GOLD)

    def replace_page(self, page, selected):
        pages = list(self.store.pages)
        pages[self.page_id] = page
        self.write(tuple(pages), self.page_id, selected)

    def duplicate(self):
        if self.selected is not None and self.editable():
            pad = self.page.pads[self.selected]
            empty = self.page.free(pad.w, pad.h)
            if empty:
                self.replace_page(self.page.replace(None, pad._replace(x=empty[0], y=empty[1])), len(self.page.pads))
            else:
                self.say("Aucun emplacement libre pour cette taille de touche.", GOLD)

    def delete(self):
        if self.selected is not None and self.editable():
            self.replace_page(self.page.replace(self.selected, None), None)

    def reload(self):
        if self.closed:
            return
        self.edit_mode()
        if self.dirty() and not messagebox.askyesno(
                "Relire les pages", "Abandonner la saisie en cours et relire le fichier ?", parent=self.win, default="no"):
            return
        self.history.clear()
        self.future.clear()
        self.store.reload()
        self.show_page(0)
        self.welcome()

    # Les dimensions de la fenêtre ne sont jamais des coordonnées du fichier.
    def area(self):
        width, height = self.canvas.winfo_width(), self.canvas.winfo_height()
        return max(width, COLUMNS*75), max(height, ROWS*60)

    def bounds(self, x, y, w=1, h=1):
        width, height = self.area()
        return ((x-1)*width//COLUMNS+3, (y-1)*height//ROWS+3,
                (x+w-1)*width//COLUMNS-3, (y+h-1)*height//ROWS-3)

    def rect(self, pad):
        return self.bounds(*pad[:4])

    def cell(self, event):
        width, height = self.area()
        if 0 <= event.x < width and 0 <= event.y < height:
            return (((event.x+1)*COLUMNS + width-1)//width, ((event.y+1)*ROWS + height-1)//height)
        return None

    def hit(self, event):
        for i, pad in enumerate(self.page.pads):
            x, y, ex, ey = self.rect(pad)
            if x <= event.x < ex and y <= event.y < ey:
                return i
        return None

    def relocated(self, event):
        # A move to another display can leave the canvas size unchanged.
        if event.widget == self.win and not self.closed:
            old = self.position
            self.position = event.x, event.y, event.width, event.height
            if old != self.position:
                self.cancel_contact()

    def resized(self, _):
        if self.contact is not None or self.held or self.drag:
            self.cancel_contact()
        self.draw()

    def text(self, x, y, raw, width, sizes, color):
        for size in sizes:
            face = self.fonts[size]
            if face.measure(raw) <= width:
                break
        else:
            low, high = 0, len(raw)
            while high-low > 1:
                middle = (low+high)//2
                if face.measure(raw[:middle] + "…") <= width:
                    low = middle
                else:
                    high = middle
            raw = raw[:low] + "…"
        self.canvas.create_text(x, y, text=raw, font=face, fill=color)

    def draw_pad(self, index, pad):
        x, y, ex, ey = self.rect(pad)
        fill, accent = COLORS[pad.color]
        active = self.live and (self.held is pad or self.contact == index)
        selected = index == self.selected and not self.live
        muted = self.live and pad.action in EXEC and not self.available(pad)
        ink, border = INK, INK if active or selected else accent
        if muted:
            fill, ink, accent, border = PANEL, DIM, DIM, EDGE
        elif active:
            fill, ink, accent = accent, FIELD, FIELD
        self.canvas.create_rectangle(x, y, ex, ey, fill=fill, outline=border, width=3 if active or selected else 1)
        self.canvas.create_rectangle(x+4, y+5, x+7, ey-5, fill=accent, outline="")
        cx, cy, width, height = (x+ex)//2+2, (y+ey)//2, ex-x-12, ey-y
        action = ACTIONS[pad.action][1]
        address = pad.address
        if self.live and pad.action in EXEC:
            if muted:
                action = "INACTIF"
            else:
                (sid, cue), playing = self.bindings[pad.secondary]
                if playing:
                    action = "● " + action
                resolved = f"{address} → {sid}:{cue}"
                if self.fonts[10].measure(resolved) <= width:
                    address = resolved
                else:
                    address = f"{sid}:{cue}"
        if height < 74:
            spacing, large, small = 16, (14, 12, 11), (11, 10)
        else:
            spacing, large, small = min(31, height//4+2), (21, 18, 16, 14, 12), (14, 12, 11, 10)
        self.text(cx, cy-spacing, action, width, small, accent)
        self.text(cx, cy, pad.label, width, large, ink)
        self.text(cx, cy+spacing, address, width, small, accent)

    def draw(self):
        if self.closed:
            return
        self.canvas.delete("all")
        if not self.live:
            occupied = {cell for pad in self.page.pads for cell in pad.cells}
            for y in range(1, ROWS+1):
                for x in range(1, COLUMNS+1):
                    if (x, y) not in occupied:
                        box = self.bounds(x, y)
                        self.canvas.create_rectangle(*box, outline=EDGE, fill=BG)
                        self.canvas.create_text(box[0]+7, box[1]+6, text=f"{x} · {y}", anchor="nw",
                                                fill=DIM, font=self.fonts[10])
            if self.selected is None:
                try:
                    x = number(self.form["x"].get(), "Colonne", 1, COLUMNS)
                    y = number(self.form["y"].get(), "Rangée", 1, ROWS)
                    if (x, y) not in occupied:
                        a, b, c, d = self.bounds(x, y)
                        self.canvas.create_rectangle(a, b, c, d, outline=LIVE, width=2)
                        self.canvas.create_text((a+c)//2, (b+d)//2, text="+", font=self.fonts[21], fill=LIVE)
                except ValueError:
                    pass
        for index, pad in enumerate(self.page.pads):
            self.draw_pad(index, pad)
        if self.live and not self.page.pads:
            w, h = self.area()
            self.canvas.create_text(w//2, h//2, text="Page vide", fill=DIM, font=self.fonts[18])
        if self.preview and not self.live:
            self.canvas.create_rectangle(*self.rect(self.preview), outline=LIVE, width=3, dash=(6, 4))
        if self.drag and self.drag[2] is not None:
            _, _, pad, valid = self.drag
            self.canvas.create_rectangle(*self.rect(pad), outline=LIVE if valid else ERROR, width=4)

    def press(self, event):
        if self.closed:
            return "break"
        if self.live and self.contact is not None:
            # Un second départ sans relâchement ne renouvelle pas un maintien.
            if self.contact != self.hit(event):
                self.cancel_contact()
            return "break"
        self.cancel_contact()
        index = self.hit(event)
        cell = self.cell(event)
        if self.live:
            if index is not None:
                self.down(index)
        elif cell and self.editable():
            if index is None:
                if any(cell in p.cells for p in self.page.pads):
                    return "break"
                self.select(None, cell)
            else:
                self.select(index)
                self.drag = index, cell, None, False
            self.welcome()
        return "break"

    def motion(self, event):
        if self.live:
            if self.contact is not None and self.hit(event) != self.contact:
                self.cancel_contact()
        elif self.drag:
            index, start, _, _ = self.drag
            cell = self.cell(event)
            pad = self.page.pads[index]
            candidate, valid = None, False
            if cell and cell != start:
                candidate = pad._replace(x=pad.x+cell[0]-start[0], y=pad.y+cell[1]-start[1])
                try:
                    self.page.replace(index, candidate)
                    valid = True
                except ValueError:
                    pass
            self.drag = index, start, candidate, valid
            self.draw()
        return "break"

    def lift(self, event):
        if self.closed:
            return "break"
        if self.live:
            index = self.hit(event)
            if not self.focus.allow() or self.held or self.contact is None or self.contact != index:
                self.cancel_contact()
            else:
                self.contact = None
                self.fire(self.page.pads[index])
                self.finger = None
                self.draw()
        elif self.drag:
            self.motion(event)
            index, _, candidate, valid = self.drag
            self.drag = None
            if candidate and valid and self.editable():
                self.replace_page(self.page.replace(index, candidate), index)
            elif candidate:
                self.say("Déplacement refusé. Vérifier les limites et les cases occupées.", GOLD)
            self.draw()
        return "break"

    def lost(self, event):
        if event.widget != self.canvas:
            self.cancel_contact()

    def leave(self, _=None):
        self.cancel_contact()

    def blur(self, _):
        # Le clavier peut être resté sur le sélecteur de page pendant un appui.
        self.cancel_contact()

    def unmap(self, event):
        if not self.closed and event.widget == self.win:
            self.edit_mode()
        elif not self.closed and event.widget == self.canvas:
            self.cancel_contact()

    def escape(self, _=None):
        if self.live:
            self.edit_mode()
        else:
            self.cancel_contact()
        return "break"

    def toggle_mode(self):
        if self.live:
            self.edit_mode()
        else:
            self.drive()

    def warn_live(self):
        self.say("Conduite active. Une touche peut lancer une cue et ses liaisons vidéo. Échap revient à l’édition.", GOLD)

    def drive(self):
        if not self.editable() or not self.page.pads:
            return
        try:
            self.store.check()
            self.page.validate()
        except (OSError, ValueError) as exc:
            self.say(str(exc) if isinstance(exc, ValueError) else "Fichier d’agencements inaccessible.", ERROR)
            return
        if (self.desk.closing or getattr(self.desk, "lost", False)
                or self.desk.proc is None or self.desk.proc.poll() is not None):
            self.say("Moteur hors ligne. La conduite reste désactivée.", ERROR)
            return
        self.cancel_contact()
        self.process, self.live = self.desk.proc, True
        self.base = 0
        self.tools.pack_forget()
        self.side.pack_forget()
        self.band.pack(fill="x", before=self.body, pady=3)
        self.mode.configure(text="CONDUITE", fg=GOLD)
        self.toggle.configure(text="Retour à l’édition")
        self.warn_live()
        self.show_page(self.page_id)
        if self.live:
            self.tick()

    def edit_mode(self, reason=None):
        if self.closed:
            return
        self.cancel_contact()
        if self.timer:
            self.win.after_cancel(self.timer)
            self.timer = None
        if self.live:
            self.live = False
            self.process = self.sent_at = self.wing_page = None
            self.query = self.latest = self.block = None
            self.actions.clear()
            self.bindings.clear()
            self.band.pack_forget()
            self.tools.pack(fill="x", before=self.body, pady=3)
            self.side.pack(side="right", fill="y", padx=(10, 0), before=self.canvas)
            self.mode.configure(text="ÉDITION", fg=LIVE)
            self.toggle.configure(text="Passer en conduite")
            self.show_page(self.page_id)
            self.welcome()
        if reason:
            self.say(reason, GOLD)

    def connected(self):
        return (self.live and not self.closed and not self.desk.closing
                and not getattr(self.desk, "lost", False) and self.process is not None
                and self.process is self.desk.proc and self.process.poll() is None)

    def require_connection(self):
        if self.connected():
            return True
        if self.live:
            self.edit_mode("Liaison au moteur perdue ou remplacée. Vérifier les sorties avant toute reprise.")
        return False

    def needs_wing(self):
        return self.live and any(p.action in EXEC for p in self.page.pads)

    def update_wing(self):
        self.wing_page = self.sent_at = None
        self.query = self.block = None
        self.epoch += 1
        self.bindings.clear()
        if self.needs_wing() and self.require_connection():
            self.wing_label.configure(text="Vérification de la page des exécuteurs…")
            self.refresh()
        else:
            self.wing_label.configure(text="Appuyer et relâcher sur la même touche.")

    def refresh(self):
        if self.needs_wing() and self.sent_at is None and self.connected():
            self.sent_at = time.monotonic()
            self.query = request()
            self.desk.dispatch(f"WING {self.query}")

    def tick(self):
        self.timer = None
        if not self.require_connection():
            return
        now = time.monotonic()
        for tag, (stamp, _) in tuple(self.actions.items()):
            if now-stamp >= 2:
                self.actions.pop(tag)
                if tag == self.hold_tag:
                    self.cancel_contact()
                if tag == self.latest:
                    self.say("Réponse absente. Vérifier la case avant de reprendre.", GOLD)
        if self.needs_wing():
            if self.sent_at is not None:
                if now-self.sent_at >= 2:
                    self.edit_mode("État des exécuteurs indisponible. Vérifier la liaison.")
                    return
            elif now-self.wing_stamp >= .5:
                self.refresh()
        if self.live and not self.closed:
            self.timer = self.win.after(120, self.tick)

    def available(self, pad):
        return (pad.action not in EXEC or
                self.wing_page == pad.target and pad.secondary in self.bindings and self.block is not None
                and 0 <= time.monotonic()-self.wing_stamp < 2)

    def binding(self, pad):
        if pad.action in EXEC and self.available(pad):
            (sid, cue), _ = self.bindings[pad.secondary]
            return Binding(self.epoch, self.wing_page, pad.secondary, f"{sid}:{cue}", self.block.revision)

    def down(self, index):
        if self.contact is not None or not self.require_connection() or not self.focus.allow():
            return
        pad = self.page.pads[index]
        if not self.available(pad):
            self.say("Exécuteur indisponible. Vérifier la page active et son affectation.", GOLD)
            return
        self.contact = index
        self.finger = self.binding(pad)
        if pad.hold:
            if pulse_busy(self.desk, pad.secondary):
                self.contact = self.finger = None
                self.say(f"Case {pad.secondary} maintenue dans une autre fenêtre. Relâcher d’abord.", GOLD)
                return
            self.held = pad
            self.guard = self.win.after(HOLD_MS, self.timeout)
            self.fire(pad)
        self.draw()

    def fire(self, pad):
        if not self.require_connection() or not self.available(pad) or pad not in self.page.pads:
            return
        if pad.hold and self.held is not pad:
            return
        if pad.action in EXEC:
            tag = self.block.take()
            if not self.finger or self.finger != self.binding(pad) or not tag or len(self.actions) >= 64:
                self.cancel_contact()
                self.say("Exécuteur modifié. Vérifier sa cible avant de reprendre.", GOLD)
                return
            tail = f" {HOLD_MS}" if pad.hold else ""
            command = self.finger.order(EXEC[pad.action]+tail, tag)
            self.latest = tag
            self.actions[tag] = time.monotonic(), command
            if pad.hold:
                self.hold_tag = tag
            address = f"{pad.address} → {self.finger.target}"
        else:
            command, address = pad.command(), pad.address
        self.say(f"Demande envoyée   ·   {pad.label}   /   {ACTIONS[pad.action][1]}   /   {address}", GOLD)
        self.desk.dispatch(command)

    def timeout(self):
        self.guard = None
        self.cancel_contact()
        if self.live:
            self.say("Maintien terminé après 3 secondes. Relâcher puis appuyer pour recommencer.", GOLD)

    def cancel_contact(self, transmit=True, draw=True):
        self.focus.stop()
        active = self.contact is not None or self.drag or self.held
        pad, self.held = self.held, None
        tag, self.hold_tag = self.hold_tag, None
        self.finger = None
        self.contact = self.drag = None
        if self.guard is not None:
            self.win.after_cancel(self.guard)
            self.guard = None
        if pad and tag and transmit and self.connected():
            self.desk.dispatch(f"EXEC {pad.position} UP {tag}")
        if active and draw:
            self.draw()

    def receive(self, msg):
        if self.closed:
            return False
        parts = msg.split()
        if len(parts) < 2:
            return False
        prefix, verb = parts[:2]
        if verb == "WING":
            if self.query is None or parts[2:3] != [f"#{self.query}"]:
                return False
            if not self.needs_wing() or not self.require_connection():
                return True
            sent, tag = self.sent_at, self.query
            self.sent_at = self.query = None
            try:
                page, rails, block = reading(msg, tag, self.base)
                if (not 0 <= time.monotonic()-sent < 2
                        or self.block and block.revision < self.block.revision):
                    raise ValueError("Relevé trop ancien.")
            except ValueError:
                self.edit_mode("Relevé des exécuteurs incomplet ou périmé. Conduite interrompue.")
                return True
            bindings = assignments(rails)
            changed = (page, bindings) != (self.wing_page, self.bindings)
            if self.contact is not None and self.finger:
                intent = self.finger
                if (intent.page != page or intent.slot not in rails
                        or intent.target != rails[intent.slot].target
                        or (not self.held and intent.revision != block.revision)):
                    self.cancel_contact()
            self.base, self.block, self.wing_stamp = block.base, block, sent
            self.wing_page, self.bindings = page, bindings
            self.wing_label.configure(text=f"Exécuteurs   ·   Page active {page}    /    ● Cue en lecture")
            if changed:
                self.draw()
            return True
        if not self.live or not self.require_connection():
            return False
        if applied(msg, self.block):
            return False
        if verb == "EXEC":
            tag = receipt(msg)
            note = self.actions.pop(tag, None)
            if note:
                _, cmd = note
                if not (msg == "OK "+cmd or " GO " in cmd and msg.startswith("OK "+cmd+" event=")):
                    if tag == self.hold_tag:
                        self.cancel_contact()
                    if tag == self.latest:
                        self.say("Retour du moteur   ·   " + " ".join(parts[3:])[:94], ERROR)
                        self.refresh()
            # Ni un accusé du geste précédent, ni le refus d’une autre vue
            # ne peuvent relâcher ou activer la touche courante.
            return False
        if prefix == "OK" and verb == "RENUMEDIT":
            self.edit_mode("Cues renumérotées. Vérifier les touches GO à numéro fixe avant la conduite.")
        elif prefix == "OK" and verb in RESET:
            self.cancel_contact(transmit=False)
            self.edit_mode("Spectacle modifié ou remplacé. Vérifier les affectations avant la reprise.")
        elif (msg == "OK RELEASE" or msg.startswith("ERR commande appliquée ")
              or prefix == "OK" and (verb in ("PAGE", "ASSIGN", "UNASSIGN", "MOVECUE", "BATCH", "RUN")
                                      or parts[1:3] == ["STOP", "ALL"])):
            if not (verb in ("ASSIGN", "UNASSIGN") and self.held and len(parts) >= 3
                    and parts[2] != self.held.position):
                self.cancel_contact()
            if self.needs_wing():
                self.update_wing()
                self.draw()
        elif edited(parts):
            self.refresh()
        elif prefix == "ERR" and verb != "WINGEDIT":
            self.cancel_contact()
            if msg.startswith("ERR page exécuteur périmée") and self.needs_wing():
                self.update_wing()
                self.draw()
            self.say("Retour du moteur   ·   " + " ".join(parts[1:])[:120], ERROR)
        return False

    def destroyed(self, event):
        if event.widget == self.win:
            self.close(destroy=False)

    def request_close(self):
        if not self.live and self.dirty() and not messagebox.askyesno(
                "Fermer le plan", "Abandonner la saisie non enregistrée ?", parent=self.win, default="no"):
            return
        self.close()

    def close(self, destroy=True):
        if self.closed:
            return
        self.cancel_contact(draw=False)
        self.closed = True
        self.live = False
        self.process = None
        if self.timer:
            self.win.after_cancel(self.timer)
            self.timer = None
        if self.desk.layouts is self:
            self.desk.layouts = None
        if destroy:
            self.win.destroy()
