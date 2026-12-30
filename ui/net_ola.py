"""Préparer une sortie unicast pour OLA. Calcul hors réseau, aucune émission."""

import tkinter as tk
from typing import NamedTuple

if __package__:
    from .net_dmx import OLA_TARGET, Spec, form_spec, layout
    from .surface_paint import (
        Paint,
        DARK,
        KEY,
        BLACK,
        LINE,
        EMPTY,
        YELLOW,
        SOFT,
        CYAN,
        GREEN,
        BAR,
        ORANGE,
        WHITE,
        DIM,
    )
else:
    from net_dmx import OLA_TARGET, Spec, form_spec, layout
    from surface_paint import (
        Paint,
        DARK,
        KEY,
        BLACK,
        LINE,
        EMPTY,
        YELLOW,
        SOFT,
        CYAN,
        GREEN,
        BAR,
        ORANGE,
        WHITE,
        DIM,
    )


LOOP, PORT = OLA_TARGET


class Address(NamedTuple):
    net: int
    subnet: int
    universe: int
    ola: int

    @property
    def device(self):
        # In ola_dev_info 0.10.9 the last number includes Sub-Net.
        return f"{self.net}:{self.subnet}:{16*self.subnet+self.universe}"


def ola_address(universe):
    if type(universe) is not int or not 1 <= universe <= 32768:
        raise ValueError("Saisis un univers de 1 à 32 768.")
    a = universe - 1
    return Address(a >> 8, (a >> 4) & 15, a & 15, (a & 15) or 16)


def local_artdmx(spec):
    return spec.possible_ola and spec.local == LOOP


def hint(spec):
    if spec.possible_ola:
        if spec.first != spec.last:
            return "Si OLA · vérifier le routage de chaque univers"
        addr = ola_address(spec.first)
        return f"Si OLA · Net {addr.net} / Sub-Net {addr.subnet} / univers OLA {addr.ola}"
    return "Vérification locale valide"


def plan(view, universe):
    addr = ola_address(universe)
    slot = next((n for n in range(1, 17) if n not in view.slots), None)
    if slot is None:
        raise ValueError("Les 16 lignes sont occupées. Aucune n’est remplacée.")
    specs = [f.spec for f in view.slots.values()]
    used = set()
    prefix = 8
    for spec in specs:
        if spec.local == LOOP:
            prefix = spec.prefix
            used.add(spec.local_port)
        if spec.peer == LOOP:
            used.add(spec.peer_port)
        if not local_artdmx(spec):
            continue
        if spec.first <= universe <= spec.last:
            raise ValueError(f"U{universe} est déjà dirigé vers le port {PORT} par la ligne {spec.slot}.")
        if any(ola_address(u)[:2] != addr[:2] for u in (spec.first, spec.last)):
            raise ValueError(
                f"Net ou Sub-Net différent de la ligne {spec.slot}. Un même nœud OLA les partage."
            )
    # At most 16 lines, each accounting for two ports. No probe of the host.
    port = next(p for p in range(16454, 16454 + 33) if p not in used)
    candidate = Spec(slot, "OUT", "ARTNET", LOOP, prefix, port, LOOP, PORT, universe, universe, "-", "-")
    candidate = form_spec(candidate.as_form(), view.cid)
    layout([*specs, candidate])
    return candidate


def available(parent):
    d = parent.desk
    if getattr(getattr(getattr(d, "surface", None), "guard", None), "active", False):
        return "Pupitre verrouillé."
    if (
        parent.closed
        or d.closing
        or getattr(d, "lost", False)
        or not parent.process
        or parent.process is not d.proc
        or parent.process.poll() is not None
        or not parent.ready
    ):
        return "En attente d’un relevé du moteur."
    if (
        parent.loading
        or parent.sending
        or parent.expected
        or parent.stage
        or parent.approval
        or (parent.pending and not parent.pending.passive)
        or parent.discovery_pending
        or (parent.sync.request and parent.sync.request.verify)
        or parent.sacn_sync.verifying
    ):
        return "Termine l’opération en cours dans DMX réseau."
    if parent.dirty() or parent.identity.get():
        return "Enregistre ou annule la saisie en cours dans DMX réseau."
    return ""


class Ola:
    def __init__(self, parent, universe):
        self.parent = parent
        self.closed = False
        self.timer = self.contact = self.shown = None
        self.tab = ""
        self.win = tk.Toplevel(parent.win, bg=BLACK)
        self.win.title("GrandFA   /   Passerelle OLA")
        self.win.minsize(738, 476)
        w = min(950, max(738, self.win.winfo_screenwidth() - 90))
        h = min(612, max(476, self.win.winfo_screenheight() - 114))
        self.win.geometry(f"{w}x{h}")
        self.canvas = tk.Canvas(self.win, bg=BLACK, highlightthickness=0, bd=0, takefocus=True)
        self.canvas.pack(fill="both", expand=True)
        self.paint = Paint(self.canvas)
        self.win._grandfa_paint = self.paint
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self.destroyed)
        self.win.bind("<Unmap>", self.blur)
        self.win.bind("<KeyPress>", self.key)
        self.canvas.bind("<Configure>", self.resize)
        self.canvas.bind("<FocusOut>", self.blur)
        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<ButtonRelease-1>", self.release)
        self.choose(universe)
        self.canvas.focus_set()
        self.tick()

    def choose(self, universe):
        raw = str(universe)
        self.raw = (
            raw
            if raw.isascii() and raw.isdecimal() and 1 <= len(raw) <= 5 and 1 <= int(raw) <= 32768
            else "1"
        )
        self.replace = True
        self.contact = None
        self.tab = ""
        self.draw()

    def destroyed(self, event):
        if event.widget is self.win:
            self.close(False)

    def close(self, destroy=True):
        if self.closed:
            return
        self.closed = True
        if self.timer is not None:
            self.win.after_cancel(self.timer)
            self.timer = None
        if self.parent.ola is self:
            self.parent.ola = None
        if destroy:
            self.win.destroy()

    def blur(self, _event):
        self.contact = None

    def resize(self, _event):
        self.contact = None
        self.draw()

    def tick(self):
        if self.closed:
            return
        self.timer = None
        if self.shown != self.context():
            self.contact = None
            self.draw()
        self.timer = self.win.after(180, self.tick)

    def context(self):
        p = self.parent
        return self.raw, p.process, p.view.context, p.selected, available(p)

    def preview(self):
        try:
            a = ola_address(int(self.raw or "0"))
        except ValueError as e:
            return None, None, str(e)
        if issue := available(self.parent):
            return a, None, issue
        try:
            return a, plan(self.parent.view, int(self.raw)), ""
        except ValueError as e:
            return a, None, str(e)

    def press(self, event):
        self.canvas.focus_set()
        self.tab = ""
        key = self.paint.at(event.x, event.y)[0]
        self.contact = (key, self.shown) if key else None

    def release(self, event):
        contact, self.contact = self.contact, None
        key = self.paint.at(event.x, event.y)[0]
        if not self.closed and contact and key == contact[0] and contact[1] == self.shown:
            self.act(key)

    def key(self, e):
        key = e.keysym
        if key == "Escape":
            self.close()
        elif key in ("Tab", "ISO_Left_Tab"):
            keys = list(self.paint.names)
            back = key == "ISO_Left_Tab" or e.state & 1
            i = keys.index(self.tab) if self.tab in keys else (0 if back else -1)
            self.tab = keys[(i + (-1 if back else 1)) % len(keys)]
            self.draw()
        elif key in ("Return", "KP_Enter", "space"):
            if self.tab:
                self.act(self.tab)
            elif key != "space":
                self.act("draft")
        elif key in ("BackSpace", "Delete"):
            self.act("del" if key == "BackSpace" else "clear")
        elif e.char and e.char in "0123456789":
            self.act(e.char)
        else:
            return
        return "break"

    def act(self, key):
        self.contact = None
        if self.closed or self.parent.closed or key not in self.paint.names:
            return
        if key in ("close", "cancel"):
            return self.close()
        if key == "draft":
            # Read the actual model again, even if the refresh timer has not run.
            current = self.context()
            _, candidate, _ = self.preview()
            if candidate is not None and self.shown == current:
                self.parent.draft_ola(candidate)
                self.close()
                return
        elif key.startswith("u:"):
            return self.choose(key[2:])
        elif key == "clear":
            self.raw = ""
        elif key == "del":
            self.raw = self.raw[:-1]
        elif len(key) == 1 and key in "0123456789":
            if self.replace or self.raw == "0":
                self.raw = ""
            if len(self.raw) < 6:
                self.raw += key
        self.replace = False
        self.tab = ""
        self.draw()

    def draw(self):
        if self.closed:
            return
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        if w < 100 or h < 100:
            return
        self.shown = self.context()
        address, line, issue = self.preview()
        p = self.paint
        p.begin(w, h)
        k = p.scale = min(1.65, w / 900, h / 578)
        pad = 9 * k
        head = 48 * k
        foot = h - 102 * k
        split = round(w * 0.322)
        p.box(0, 0, w, head, DARK)
        p.box(0, 0, 5 * k, head, YELLOW)
        p.txt(17 * k, head / 2, "DMX", YELLOW, 17, "w", True)
        p.txt(77 * k, head / 2, "/   Passerelle OLA", WHITE, 18, "w", True)
        p.txt(w - head - 18 * k, head / 2, "Art-Net    ·    127.0.0.1:6454", SOFT, 14, "e", mono=True)
        p.button((w - head, 0, w, head), "close", "×", size=23)
        y = head + 5 * k
        p.box(0, y, split - 4, foot, EMPTY)
        p.box(0, y, split - 4, y + 35 * k, BAR)
        p.txt(14 * k, y + 17 * k, "Univers GrandFA", YELLOW, 15, "w", True)
        p.txt(split - 17 * k, y + 17 * k, "1 – 32 768", SOFT, 13, "e")
        y += 40 * k
        p.box(pad, y, split - pad - 4, y + 67 * k, BLACK, YELLOW if address else ORANGE)
        p.txt(26 * k, y + 34 * k, "U", SOFT, 21, "w", True)
        p.txt(
            split - 24 * k,
            y + 33 * k,
            self.raw or "–",
            YELLOW if address else ORANGE,
            36,
            "e",
            True,
            mono=True,
        )
        y += 74 * k
        col = (split - 4 - 2 * pad) / 3
        step = (foot - 32 * k - y) / 4
        for i, key in enumerate(("7", "8", "9", "4", "5", "6", "1", "2", "3", "clear", "0", "del")):
            x = pad + col * (i % 3)
            t = y + step * (i // 3)
            p.button(
                (x, t, x + col, t + step),
                key,
                {"clear": "C", "del": "←"}.get(key, key),
                fg=SOFT if len(key) > 1 else WHITE,
                bg=BAR if len(key) == 1 else KEY,
                size=22,
                bold=True,
            )
        p.txt((split - 4) / 2, foot - 15 * k, "Entrée   ·   Préparer la ligne", SOFT, 13)
        l = split
        r = w
        y = head + 5 * k
        p.box(l, y, r, foot, EMPTY)
        p.box(l, y, r, y + 35 * k, BAR)
        p.txt(l + 13 * k, y + 17 * k, "Entrée Art-Net  ·  Présence d’OLA non vérifiée", WHITE, 15, "w", True)
        p.txt(
            r - 13 * k,
            y + 17 * k,
            f"ArtDmx  {int(self.raw)-1}" if address else "ArtDmx  –",
            SOFT,
            14,
            "e",
            mono=True,
        )
        l += pad
        r -= pad
        y += 42 * k
        cw = (r - l) / 3
        band = foot - y - 268 * k
        for i, name in enumerate(("Net", "Sub-Net", "Univers Art-Net")):
            x = l + cw * i
            p.box(x + 1, y, x + cw - 1, y + band, DARK)
            p.txt(x + cw / 2, y + band * 0.26, name, SOFT, 15, bold=True)
            p.txt(
                x + cw / 2, y + band * 0.66, address[i] if address else "–", WHITE, 33, bold=True, mono=True
            )
        y += band + 4 * k
        p.box(l + 1, y, r - 1, y + 39 * k, KEY)
        p.txt(l + 14 * k, y + 19 * k, "Libellé dans ola_dev_info", SOFT, 14, "w")
        p.txt(r - 14 * k, y + 19 * k, address.device if address else "–", WHITE, 16, "e", True, mono=True)
        y += 44 * k
        p.box(l + 1, y, r - 1, y + 70 * k, "#142629")
        p.box(l + 1, y, l + 4 * k, y + 70 * k, CYAN)
        p.txt(l + 14 * k, y + 21 * k, "Univers interne OLA proposé", CYAN, 17, "w", True)
        p.txt(
            l + 14 * k,
            y + 47 * k,
            "À affecter à l’entrée puis à la sortie DMX dans OLA.",
            SOFT,
            14,
            "w",
            width=r - l - 116 * k,
        )
        p.txt(r - 19 * k, y + 35 * k, address.ola if address else "–", CYAN, 35, "e", True, mono=True)
        y += 75 * k
        p.txt(l + 3 * k, y + 15 * k, "Exemples d’adresses", SOFT, 14, "w", True)
        cw = (r - l) / 5
        y += 30 * k
        for i, u in enumerate((1, 2, 17, 4661, 32768)):
            x = l + cw * i
            on = address and int(self.raw) == u
            p.button(
                (x, y, x + cw, y + 43 * k), f"u:{u}", f"U{u}", active=on, edge=YELLOW if on else "", size=15
            )
        y += 56 * k
        p.txt(
            l + 3 * k,
            y,
            "Net et Sub-Net sont communs aux entrées du même nœud.",
            SOFT,
            14,
            "w",
            width=r - l - 6 * k,
        )
        p.txt(
            l + 3 * k,
            y + 23 * k,
            "Armer peut piloter une sortie physique reliée à OLA.",
            ORANGE,
            14,
            "w",
            width=r - l - 6 * k,
        )
        p.txt(
            l + 3 * k, y + 46 * k,
            "Après l’arrêt réseau, OLA peut maintenir le dernier niveau.",
            ORANGE, 14, "w", True, width=r - l - 6 * k,
        )
        p.box(0, foot + 4 * k, w, h, DARK)
        p.txt(
            14 * k,
            foot + 26 * k,
            issue if issue else f"Ligne {line.slot}    ·    U{line.first}    ·    {line.path}",
            ORANGE if issue else GREEN,
            15,
            "w",
            True,
            width=w - 28 * k,
        )
        p.txt(
            14 * k, foot + 57 * k, "Brouillon local   ·   Aucune activation",
            SOFT, 14, "w", width=w - 431 * k,
        )
        p.txt(14 * k, foot + 80 * k, "L’arrêt réseau ne garantit pas le noir.",
              ORANGE, 15, "w", True, width=w - 431 * k)
        p.button((w - 409 * k, foot + 46 * k, w - 253 * k, h - 5 * k), "cancel", "Annuler", size=16)
        p.button(
            (w - 250 * k, foot + 46 * k, w - 5 * k, h - 5 * k),
            "draft" if line else None,
            "Préparer la ligne",
            size=17,
            fg=BLACK if line else DIM,
            bg=YELLOW if line else KEY,
            bold=True,
        )
        if self.tab in p.names:
            p.box(*p.names[self.tab], "", CYAN, 2)
        p.end()
