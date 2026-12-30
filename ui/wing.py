"""Huit exécuteurs de la page active. L'état de lecture vient du moteur."""
import re
import time
import tkinter as tk
from tkinter import messagebox

if __package__:
    from . import desk_prompt as simpledialog
    from . import surface_cue_number as cues3
    from . import appearance as palette, desk_keys as keys
    from .gridview import edited
    from .touch import Contacts, Event, Queue, Tracks
    from .wing_guard import Binding, GestureGuard, KeyReleases, applied, pulse_busy, reading, receipt, request
else:
    import desk_prompt as simpledialog
    import surface_cue_number as cues3
    import appearance as palette
    import desk_keys as keys
    from gridview import edited
    from touch import Contacts, Event, Queue, Tracks
    from wing_guard import Binding, GestureGuard, KeyReleases, applied, pulse_busy, reading, receipt, request

BG, PANEL, FIELD = palette.BACKGROUND, palette.PANEL, palette.FIELD
INK, DIM, GREEN, GOLD = palette.TEXT, palette.SUBTLE, keys.GREEN, "#ffcb78"
YELLOW, BAR, KEY = palette.ACCENT, palette.HOVER, palette.BUTTON
KEYS = "asdfjklm"
CLASSIC = "Niveau de séquence en haut    ·    Flèche vers la reprise    ·    ● Fader actif"
HOTKEYS = "Lettres des pistes pour FLASH    ·    Maj + lettre pour SOLO    ·    5 s maximum"


def label(parent, text, color=INK, size=13):
    return tk.Label(parent, text=text, fg=color, bg=parent["bg"],
                    font=(keys.FAMILY, -abs(size), "bold"))


def button(parent, text, command, *, latch=None):
    return keys.Key(parent, text, command, latch=latch)


class Strip:
    def __init__(self, wing, bank, slot):
        self.wing, self.slot = wing, slot
        self.target = None
        self.level = None
        self.captured = False
        self.buttons_down = {}
        self.drag = self.inflight = self.queued = self.finish = None
        self.pickup = self.origin = None
        self.contact_block = None
        self.resample = False
        self.blocked = set()
        self.latest = None
        self.value = tk.IntVar(bank, value=0)
        body = tk.Frame(bank, bg=PANEL, padx=3, pady=3)
        body.grid(row=0, column=slot-1, sticky="nsew", padx=2)
        self.header = tk.Frame(body, bg=FIELD)
        self.header.pack(fill="x")
        self.stripe = tk.Frame(self.header, height=3, bg=palette.BORDER)
        self.stripe.pack(fill="x")
        self.shortcut = label(self.header, f"{slot:02}    ·    {KEYS[slot-1].upper()}", DIM, 12)
        self.shortcut.pack(pady=(4, 0))
        # Réserver dès l’ouverture la place de la plus longue cible. Une
        # mise à jour ne doit pas déplacer les autres faders sous la main.
        self.name = label(self.header, "65535:65535", size=13)
        required = self.name.winfo_reqwidth() + 2*(3+2)  # Marges du corps et de la grille.
        bank.columnconfigure(slot-1, minsize=max(108, required), weight=1, uniform="strip")
        self.name.configure(text="Libre")
        self.name.pack(pady=(2, 5))
        self.meter = label(body, "—", size=15)
        self.meter.pack(pady=(3, 0))
        self.ruler = tk.Canvas(body, width=92, height=170, bg=PANEL, bd=0, highlightthickness=0)
        self.ruler.pack(fill="both", expand=True, pady=4)
        self.fader = tk.Scale(self.ruler, from_=65535, to=0, resolution=1, showvalue=False,
                              length=170, width=20, bg=PANEL, troughcolor=BG,
                              fg=INK, activebackground=YELLOW, highlightthickness=0,
                              variable=self.value, command=self.sample)
        self.fader.pack(fill="y", expand=True)
        self.fader.bind("<Configure>", self.graduations)
        self.ruler.bind("<Configure>", self.graduations)
        # Le précédent échantillon du moteur peut venir d’une autre surface,
        # y compris des rails tactiles. Vérifier le franchissement par geste.
        for key in (1, 2):
            self.fader.bind(f"<ButtonPress-{key}>", self.start_move)
            self.fader.bind(f"<ButtonRelease-{key}>", self.end_move)
        self.releases = KeyReleases(self.fader, self.end_move)
        self.fader.bind("<KeyPress>", self.start_key_move)
        self.fader.bind("<KeyRelease>", self.releases.up)
        for event in ("<FocusOut>", "<Unmap>"):
            self.fader.bind(event, lambda _: self.abort_move() if self.moving else None)
        self.readout = label(body, "0", DIM)
        self.readout.pack()
        self.buttons = []
        for action in ("GO", "STOP"):
            b = self.trigger(body, action)
            b.pack(fill="x", pady=2)
            self.buttons.append(b)
        self.pads = {}
        for action, color in (("FLASH", YELLOW), ("SOLO", GREEN)):
            pad = label(body, action, color)
            pad.configure(bg=KEY, pady=7, cursor="hand2")
            pad.pack(fill="x", pady=3)
            pad.bind("<ButtonPress-1>", lambda e, a=action: wing.press(self.slot, a))
            for event in ("<ButtonRelease-1>", "<Leave>", "<Unmap>"):
                pad.bind(event, lambda e, a=action: wing.release(self.slot, owner=a))
            self.pads[action] = pad
        self.edit = self.trigger(body, "Affecter")
        self.edit.pack(fill="x", pady=(7, 0))

    def graduations(self, event):
        # Chaque port Tk dessine sa propre glissière. Aligner les repères
        # sur les coordonnées du Scale sans déplacer sa zone de contact.
        c, f = self.ruler, self.fader
        c.delete("scale")
        x, right = f.winfo_x(), f.winfo_x()+f.winfo_width()
        if x < 8 or f.winfo_height() <= 1:
            return
        for j in range(11):
            y = f.winfo_y() + f.coords(round(65535*j/10))[1]
            major = j % 5 == 0
            span = min(x-2, 12 if major else 6)
            color = DIM if major else palette.BORDER
            c.create_line(x-span, y, x-1, y, fill=color, tags="scale")
            c.create_line(right+1, y, right+span, y, fill=color, tags="scale")

    def scope(self):
        return self.wing.binding(self.slot)

    def trigger(self, body, action):
        # Lier la cible dès l’appui, avant toute actualisation intercalée.
        widget = button(body, action, lambda: self.invoke(action), latch=lambda: self.latch(action))
        for event in ("<Leave>", "<Unmap>"):
            widget.bind(event, lambda _, a=action: self.cancel_button(a), add="+")
        return widget

    def cancel_button(self, action):
        if action in self.buttons_down:
            self.buttons_down[action] = None

    def latch(self, action):
        self.buttons_down[action] = self.scope() if self.wing.focus.allow() else None

    def invoke(self, action):
        current = self.scope() if self.wing.focus.allow() else None
        if self.buttons_down.pop(action, current) != current or current is None:
            self.wing.stale()
            return
        if action == "Affecter":
            self.assign()
        else:
            self.fire(action)

    def assign(self):
        original = self.scope()
        if original is None:
            return
        # Une boîte native peut suspendre les rappels Tcl avant FocusOut.
        self.wing.lose_contact()
        title = f"Page {original.page}   /   Exécuteur {self.slot}"
        address = simpledialog.askstring(
            title, f"Affectation actuelle   ·   {original.target or 'Libre'}\n"
            "Séquence et cue (ex. 2:1) ou « - » pour libérer la case.",
            initialvalue=original.target or "1:1", parent=self.wing.win)
        if address is None:
            return
        if self.scope() != original:
            self.wing.stale()
            return
        address = address.strip()
        if address == (original.target or "-"):
            self.wing.notice.configure(text="Affectation inchangée.", fg=INK)
            return
        if address == "-":
            if not messagebox.askyesno(title, f"Retirer la cue {original.target} de cette touche ?",
                                       parent=self.wing.win, default="no"):
                return
        else:
            try:
                cues3.parse_address(address)
            except ValueError:
                self.wing.notice.configure(text="Adresse séquence:cue attendue (ex. 2:1.125) ou « - ».", fg=GOLD)
                return
        if self.scope() != original:
            self.wing.stale()
            return
        self.wing.act(original, "EDIT", address)

    def fire(self, action):
        original = self.scope()
        if original and original.target and action in ("GO", "STOP"):
            self.wing.act(original, action)

    def start_key_move(self, event):
        self.releases.press(event)
        if event.keysym in ("Up", "Down", "Left", "Right", "Home", "End"):
            return self.start_move(event)

    @staticmethod
    def source(event):
        symbol = getattr(event, "keysym", None)
        return symbol if symbol and symbol != "??" else getattr(event, "num", 1)

    @property
    def moving(self):
        return self.drag is not None or self.inflight is not None

    def start_move(self, event=None):
        source = self.source(event)
        if source in self.blocked or not self.wing.focus.allow():
            return "break"
        if self.drag is not None and not self.finish:
            # Autoriser la répétition de la même touche sans réinitialiser
            # le geste ni transférer sa capture à une autre commande.
            if self.origin == source:
                return
            if isinstance(source, str):
                self.blocked.add(source)
            return "break"
        scope = self.scope()
        if not scope or not scope.target or self.inflight is not None:
            return "break"
        seq = self.wing.rails[self.slot].sequence
        if any(i != self.slot and rail.sequence == seq and self.wing.strips[i].moving
               for i, rail in self.wing.rails.items()):
            return "break"
        self.abort_move()
        self.drag, self.origin, self.pickup = scope, source, self.value.get()
        self.contact_block = self.wing.block

    def end_move(self, event=None):
        self.blocked.discard(self.source(event))
        # La dernière notification de Scale peut arriver à l’inactivité de Tk.
        if self.drag and not self.finish and (event is None or self.origin == self.source(event)):
            self.finish = self.wing.win.after_idle(self.end_drag)

    def settle(self):
        if self.drag or self.inflight:
            return
        self.contact_block = None
        if self.resample:
            self.resample = False
            self.wing.refresh()

    def end_drag(self):
        self.drag = self.origin = self.pickup = self.finish = None
        self.settle()

    def abort_move(self):
        # Une flèche maintenue ne doit pas reprendre une autre affectation.
        if isinstance(self.origin, str) and not self.finish:
            self.blocked.add(self.origin)
        if self.finish:
            self.wing.win.after_cancel(self.finish)
        self.contact_block = None
        self.resample = False
        self.end_drag()
        if self.inflight is not None:
            self.wing.actions.pop(self.inflight, None)
        self.inflight = self.queued = None
        if self.captured:
            self.captured = False
            if not self.wing.closed:
                self.indication()

    def reset(self):
        self.abort_move()
        self.latest = None
        for action in self.buttons_down:
            self.buttons_down[action] = None

    def sample(self, value):
        if not self.drag or not self.wing.focus.allow():
            return
        if self.drag != self.scope():
            self.abort_move()
            self.wing.stale()
            return
        level = int(value)
        if not 0 <= level <= 65535:
            return
        if self.pickup is not None:
            previous, self.pickup = self.pickup, level
            self.indication()
            if level == previous or not min(previous, level) <= self.level <= max(previous, level):
                return
            # Présenter au moteur le niveau exact sur 16 bits. Attendre son
            # accord avant de transmettre la dernière position de ce geste.
            self.pickup = None
            if level != self.level:
                self.queued = self.drag, level, time.monotonic()
            level = self.level
        self.move(level)
        if self.inflight is None:
            self.abort_move()

    def move(self, value):
        original = self.scope()
        if not original or not original.target:
            return
        level = int(value)
        if not 0 <= level <= 65535:
            return
        if self.inflight:
            # Au plus un envoi et un dernier échantillon par piste.
            self.queued = original, level, time.monotonic()
        else:
            self.wing.act(original, "MOVE", level)

    def moved(self, tag, scope, value, captured):
        if tag != self.inflight or scope != self.scope() or not self.wing.focus.allow():
            return
        queued, self.queued, self.inflight = self.queued, None, None
        if not captured:
            self.abort_move()
            self.wing.stale()
            return
        self.resample = self.wing.level(scope.slot, value)
        self.captured = value == self.value.get()
        self.indication()
        if queued and queued[1] != value:
            if queued[0] != scope or not 0 <= time.monotonic()-queued[2] < .250:
                self.abort_move()
            else:
                self.move(queued[1])
                if self.inflight is None:
                    self.abort_move()
        self.settle()

    def indication(self):
        pos = self.value.get()
        if self.level is None:
            text = "—"
        elif self.captured:
            text = f"●  {pos}"
        else:
            arrow = "↑" if pos < self.level else "↓" if pos > self.level else "·"
            text = f"{arrow}  {pos}"
        self.readout.configure(text=text, fg=GREEN if self.captured else GOLD)

    def update(self, target=None, level=None, live=False):
        if target != self.target or level != self.value.get():
            self.captured = False
        self.target, self.level = target, level
        # La couleur indique la lecture du moteur, jamais une prise locale.
        cap = palette.SELECT if live else BAR if target else FIELD
        self.header.configure(bg=cap)
        self.stripe.configure(bg=GREEN if live else palette.DISABLED if target else palette.BORDER)
        self.shortcut.configure(bg=cap, fg=INK if target else palette.DISABLED)
        self.name.configure(text=target or "Libre", bg=cap, fg=INK if target else DIM)
        self.meter.configure(text=f"{level / 655.35:.1f} %" if target else "—",
                             fg=GREEN if live else INK if target else palette.DISABLED)
        self.buttons[0].configure(style=keys.LIVE if live else keys.NORMAL)
        if self.slot not in self.wing.held:
            for action, pad in self.pads.items():
                color = YELLOW if action == "FLASH" else GREEN
                pad.configure(bg=KEY if target else FIELD, fg=color if target else palette.DISABLED)
        for widget in [self.fader, *self.buttons]:
            widget.configure(state="normal" if target else "disabled")
        self.indication()


class Wing:
    def __init__(self, desk):
        self.desk = desk
        self.win = tk.Toplevel(desk.root, bg=BG, padx=10, pady=10)
        keys.install(self.win)
        self.win.title("GrandFA   /   Exécuteurs")
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.page = None
        self.expected_page = None
        self.process = self.query = self.block = None
        self.base = self.epoch = 0
        self.actions = {}
        self.held = {}
        self.keys = set()
        self.blocked = set()
        self.timer = None
        self.pending = None
        self.panel = None
        self.closed = False
        self.stamp = None
        self.rails = {}
        self.position = None
        bar = tk.Frame(self.win, bg=BAR, padx=4, pady=4)
        bar.pack(fill="x", pady=(0, 9))
        tk.Frame(bar, bg=YELLOW, width=3).pack(side="left", fill="y")
        label(bar, "EXÉCUTEURS", INK, 15).pack(side="left", padx=8)
        button(bar, "‹", lambda: self.turn(-1)).pack(side="left")
        self.title = label(bar, "Page —", YELLOW)
        self.title.pack(side="left", padx=10)
        button(bar, "›", lambda: self.turn(1)).pack(side="left")
        button(bar, "Aller…", self.select_page).pack(side="left", padx=6)
        self.release_button = button(bar, "Relâcher les touches", self.release_control)
        self.release_button.pack(side="right")
        self.touch_button = button(bar, "Faders tactiles", self.toggle_touch)
        self.touch_button.pack(side="right", padx=6)
        bank = self.bank = tk.Frame(self.win, bg=BG)
        bank.pack(fill="both", expand=True)
        bank.rowconfigure(0, weight=1)
        self.strips = {i: Strip(self, bank, i) for i in range(1, 9)}
        for strip in self.strips.values():
            strip.update()
        self.hint = label(self.win, CLASSIC, DIM)
        self.hint.pack(pady=(9, 0))
        self.notice = label(self.win, HOTKEYS)
        self.notice.configure(width=1, bg=KEY, pady=4)
        self.notice.pack(fill="x", pady=(4, 0))
        self.win.bind("<KeyPress>", self.key_down)
        self.win.bind("<FocusOut>", self.on_blur)
        self.win.bind("<Deactivate>", self.on_blur)
        self.win.bind("<Unmap>", self.on_blur)
        self.win.bind("<Configure>", self.on_configure)
        self.win.bind("<Destroy>", self.on_destroy)
        self.focus = GestureGuard(self.win, self.gesturing, self.lose_contact)
        self.releases = KeyReleases(self.win, self.key_up)
        self.win.bind("<KeyRelease>", self.releases.up)
        self.poll()

    @property
    def touch_active(self):
        return self.panel is not None

    def release_control(self):
        if self.panel:
            self.panel.arm()
        else:
            self.release_all()

    def toggle_touch(self):
        if self.panel:
            if self.panel.core.enabled:
                self.panel.pause("Rails suspendus. Appuyer à nouveau pour revenir aux touches.")
                return
            self.panel.close()
            self.panel = None
            self.bank.pack(fill="both", expand=True, before=self.hint)
            self.release_button.configure(text="Relâcher les touches")
            self.touch_button.configure(text="Faders tactiles")
            self.hint.configure(text=CLASSIC)
            self.notice.configure(text=HOTKEYS, fg=INK)
            self.clear()
            self.refresh()
            return
        if self.keys or self.held:
            self.notice.configure(text="Relâcher les touches avant d’ouvrir les rails.", fg=GOLD)
            return
        self.cancel_input()
        self.panel = Rails(self)
        self.bank.pack_forget()
        self.panel.canvas.pack(fill="both", expand=True, before=self.hint)
        self.release_button.configure(text="Activer les rails")
        self.touch_button.configure(text="Retour aux touches")
        self.hint.configure(text=self.panel.hint)
        self.panel.draw()

    @property
    def moving(self):
        return any(strip.moving for strip in self.strips.values())

    def gesturing(self):
        return bool(self.keys or self.held or self.moving or any(
            any(strip.buttons_down.values()) for strip in self.strips.values()))

    def interrupt(self, reason):
        if self.closed:
            return
        if self.panel:
            self.panel.pause(reason)
        self.blocked.update(self.keys)
        self.keys.clear()
        self.cancel_input()
        self.release_all()
        self.notice.configure(text=reason, fg=GOLD)

    def on_configure(self, event):
        if self.closed:
            return
        if self.panel and (self.panel.core.enabled or self.panel.arming is not None):
            if event.widget in (self.win, self.panel.canvas) and self.panel.geometry() != self.panel.bounds:
                self.panel.pause("Fenêtre déplacée ou redimensionnée.")
        if event.widget == self.win:
            old = self.position
            self.position = tuple(getattr(event, key, None) for key in ("x", "y", "width", "height"))
            if old != self.position and not self.panel and self.gesturing():
                self.interrupt("Fenêtre déplacée ou redimensionnée. Relâcher les commandes.")

    def on_destroy(self, event):
        if event.widget == self.win and not self.closed:
            self.closed = True
            if self.timer:
                self.win.after_cancel(self.timer)
            self.release_all(destroyed=True)
            self.cancel_input()
            if self.panel:
                self.panel.close(destroyed=True)
                self.panel = None
            self.desk.wing = None

    def connected(self):
        return (self.process is not None and self.desk.proc is self.process
                and not getattr(self.desk, "lost", False) and self.process.poll() is None
                and not getattr(self.desk, "closing", False))

    def send(self, cmd):
        if self.connected():
            self.desk.dispatch(cmd)

    def stale(self):
        if not self.closed:
            self.notice.configure(text="Affectation ou liaison modifiée. Vérifier la case avant de reprendre.", fg=GOLD)

    def binding(self, slot):
        if (not self.closed and self.connected() and self.page and self.block
                and self.stamp is not None and 0 <= time.monotonic()-self.stamp < 2
                and not self.touch_active):
            return Binding(self.epoch, self.page, slot, self.strips[slot].target, self.block.revision)

    def act(self, scope, action, value=None, owner=None):
        if self.binding(scope.slot) != scope or len(self.actions) >= 64:
            self.stale()
            return
        # Le geste continue avec sa lecture initiale, même après un WING
        # périodique. Seul le moteur peut lui confirmer la prise suivante.
        strip = self.strips[scope.slot]
        block = strip.contact_block if action == "MOVE" else None
        tag = (block or self.block).take()
        if not tag:
            self.stale()
            return
        if action == "EDIT":
            cmd = scope.edit(value, tag)
        elif action == "MOVE":
            cmd = f"EXEC {scope.page}:{scope.slot} MOVE {value} {scope.target} {strip.level} {scope.revision} {tag}"
            strip.inflight = tag
        elif action in ("FLASH", "SOLO"):
            cmd = scope.order(action+" 5000", tag)
            pad = strip.pads[action]
            pad.configure(bg=pad["fg"], fg=FIELD)
            timer = self.win.after(5000, lambda: self.release(scope.slot, tag=tag))
            self.held[scope.slot] = scope.page, pad, timer, tag, owner
        else:
            cmd = scope.order(action, tag)
        strip.latest = tag
        self.actions[tag] = time.monotonic(), scope, action, value, cmd
        self.send(cmd)

    def level(self, slot, value):
        seq = self.rails[slot].sequence
        alias = False
        for i, rail in self.rails.items():
            if rail.sequence == seq:
                if i != slot:
                    alias = True
                    self.strips[i].abort_move()
                self.rails[i] = rail._replace(level=value)
                self.strips[i].update(*self.rails[i])
        # Les autres cases ont perdu le droit de reprise à la capture.
        return alias or self.strips[slot].contact_block is not self.block

    def refresh(self):
        if self.process is not self.desk.proc or not self.connected():
            self.clear()
            self.process = self.desk.proc
            self.base = 0
            self.expected_page = None
        if not self.connected():
            self.title.configure(text="Hors ligne")
            return
        if self.pending is None:
            self.pending = time.monotonic()
            self.query = request()
            self.send(f"WING {self.query}")

    def poll(self):
        for tag, (stamp, scope, action, *_) in list(self.actions.items()):
            if time.monotonic()-stamp >= (.5 if action == "MOVE" else 2):
                self.actions.pop(tag, None)
                self.reject(tag, scope, "Réponse absente. Vérifier la case avant de reprendre.")
        if self.pending is not None and time.monotonic()-self.pending >= 2:
            self.pending = None
            self.clear()
            self.title.configure(text="Hors ligne")
        self.refresh()
        self.timer = self.win.after(500, self.poll)

    def cancel_input(self, invalidate=True):
        if invalidate:
            self.epoch += 1
        self.actions.clear()
        for strip in self.strips.values():
            strip.reset()

    def clear(self):
        if self.panel:
            self.panel.reset()
        self.stamp = self.pending = self.block = self.query = None
        self.cancel_input()
        self.rails.clear()
        self.page = None
        self.release_all()
        for strip in self.strips.values():
            strip.update()

    def turn(self, delta):
        if self.page:
            self.change_page(self.page+delta)

    def change_page(self, page):
        if self.connected() and 1 <= page <= 65535 and self.page != page:
            self.clear()
            self.title.configure(text="Page …")
            self.expected_page = page
            self.send(f"PAGE {page}")

    def select_page(self):
        if self.panel:
            self.panel.pause("Vérifier la page avant de reprendre.")
        else:
            self.lose_contact()
        page = simpledialog.askinteger("Page", "Numéro de page", minvalue=1, maxvalue=65535,
                                       parent=self.win, initialvalue=self.page or 1)
        if page:
            self.change_page(page)

    def press(self, slot, action, owner=None):
        scope = self.binding(slot)
        if not scope or not scope.target or slot in self.held or action not in ("FLASH", "SOLO"):
            return
        if not self.focus.allow():
            return
        if pulse_busy(self.desk, slot):
            self.notice.configure(text=f"Case {slot} maintenue dans une autre fenêtre. Relâcher d’abord.", fg=GOLD)
            return
        self.act(scope, action, owner=owner or action)

    def release(self, slot, transmit=True, destroyed=False, *, owner=None, tag=None):
        held = self.held.get(slot)
        if held and (tag is None or held[3] == tag) and (owner is None or held[4] == owner):
            page, pad, timer, tag, _ = self.held.pop(slot)
            self.win.after_cancel(timer)
            if not destroyed:
                pad.configure(fg=pad["bg"], bg=KEY)
            if transmit:
                self.send(f"EXEC {page}:{slot} UP {tag}")

    def release_all(self, destroyed=False):
        for slot in tuple(self.held):
            self.release(slot, destroyed=destroyed)

    def on_blur(self, event):
        if not self.closed and event.widget == self.win:
            self.lose_contact()

    def lose_contact(self):
        self.focus.stop()
        if self.panel:
            self.panel.pause("Fenêtre inactive. Relâcher les contacts.")
        self.blocked.update(self.keys)
        self.keys.clear()
        self.cancel_input(invalidate=False)
        self.release_all()

    def key_down(self, event):
        self.releases.press(event)
        key = event.keysym.lower()
        if key in self.blocked:
            return "break"
        if self.panel:
            if key == "escape":
                self.panel.pause("Rails suspendus.")
                return "break"
            if key in KEYS:
                return "break"
            return
        if len(key) == 1 and key in KEYS and key not in self.keys and not event.state & 0x1c:
            self.keys.add(key)
            self.press(KEYS.index(key)+1, "SOLO" if event.state & 1 else "FLASH", owner=key)
            return "break"

    def key_up(self, event):
        key = event.keysym.lower()
        self.blocked.discard(key)
        if key in self.keys:
            self.keys.remove(key)
            self.release(KEYS.index(key)+1, owner=key)
            return "break"

    def reject(self, tag, scope, reason):
        strip = self.strips[scope.slot]
        hold = self.held.get(scope.slot)
        if hold and hold[3] == tag:
            self.release(scope.slot)
        if strip.inflight == tag:
            strip.abort_move()
        if strip.latest == tag and not self.closed:
            self.notice.configure(text=reason[:78], fg=GOLD)

    def read(self, msg):
        if self.query is None or msg.split()[2:3] != [f"#{self.query}"]:
            return False
        sent, tag = self.pending, self.query
        self.pending = self.query = None
        try:
            if not self.connected() or not 0 <= time.monotonic()-sent < 2:
                raise ValueError("Relevé des exécuteurs périmé.")
            page, data, block = reading(msg, tag, self.base)
            if self.block and block.revision < self.block.revision:
                raise ValueError("Ancienne révision des exécuteurs.")
        except ValueError as e:
            self.clear()
            self.title.configure(text="Indisponible")
            self.notice.configure(text=str(e), fg=GOLD)
            return True
        self.base = block.base
        if self.expected_page is not None and page != self.expected_page:
            return True
        self.expected_page = None
        if page != self.page:
            self.clear()
        elif self.stamp is not None and not 0 <= time.monotonic()-self.stamp < 2:
            self.interrupt("Relevé interrompu. Vérifier les niveaux avant de reprendre.")
        elif (self.block.revision != block.revision
              or {k: v.target for k, v in data.items()} != {k: v.target for k, v in self.rails.items()}):
            self.cancel_input()
            if self.panel:
                self.panel.pause("Affectations ou révision modifiées.")
        self.page, self.block, self.rails, self.stamp = page, block, data, sent
        self.title.configure(text=f"Page {page}")
        for slot, strip in self.strips.items():
            if slot in self.held and strip.target != data.get(slot, (None,))[0]:
                self.release(slot)
            if slot in data and data[slot].level != strip.level and (strip.drag or strip.inflight):
                strip.reset()
                strip.captured = False
            strip.update(*data.get(slot, ()))
        if self.panel:
            self.panel.update(page, data)
        return True

    def receive(self, msg):
        if self.closed:
            return False
        if msg.startswith(("OK WING ", "ERR WING ")):
            return self.read(msg)
        if self.process is not self.desk.proc or not self.connected():
            self.clear()
            return False
        if applied(msg, self.block):
            return False
        if self.panel and self.panel.receive(msg):
            return True
        tag = receipt(msg)
        note = self.actions.pop(tag, None)
        if note:
            stamp, scope, action, value, cmd = note
            if msg.startswith("ERR "):
                reason = msg.split(" ", 3)[-1] if msg.startswith(("ERR EXEC ", "ERR WINGEDIT ")) else msg
                self.reject(tag, scope, reason)
                if self.strips[scope.slot].latest == tag:
                    self.refresh()
            elif action == "MOVE":
                ok = "OK " + cmd + " captured="
                if (msg in (ok+"true", ok+"false") and self.binding(scope.slot) == scope
                        and 0 <= time.monotonic()-stamp < .5):
                    self.strips[scope.slot].moved(tag, scope, value, msg.endswith("=true"))
                else:
                    self.reject(tag, scope, "Réponse de fader périmée. Vérifier le niveau.")
                return True
            elif action != "EDIT" and not (msg == "OK "+cmd or
                                            action == "GO" and msg.startswith("OK "+cmd+" event=")):
                self.reject(tag, scope, "Accusé incomplet. Vérifier la case.")
        if msg.startswith(("ERR EXEC #", "ERR WINGEDIT #")):
            return False
        if msg.startswith("ERR page exécuteur périmée"):
            self.expected_page = None
            self.clear()
            self.refresh()
            self.notice.configure(text="Changement de page · commande refusée", fg=GOLD)
        elif msg.startswith(("OK ASSIGN ", "OK UNASSIGN ")):
            # L’affectation du moteur a déjà relâché cette case. Conserver
            # les autres maintiens, même en cas de réaffectation simultanée.
            pos = msg.split()[2]
            if re.fullmatch(r"(?:[0-9]{1,5}:)?[0-9]{1,5}", pos):
                page, slot = map(int, (pos if ":" in pos else "1:"+pos).split(":"))
                if page == self.page and slot in self.strips:
                    self.release(slot, transmit=False)
                    self.strips[slot].update()
                    self.notice.configure(text=f"Affectation modifiée · page {page}, case {slot}. Vérifier la cible.", fg=GOLD)
            self.cancel_input()
            self.pending = self.query = self.stamp = None
            self.refresh()
        elif msg == "OK RELEASE" or msg.startswith((
                "OK PAGE ", "OK MOVECUE ", "OK RENUMEDIT", "OK RUN ", "OK BATCH ", "OK UNDO", "OK REDO", "OK LOAD ",
                "OK RESTORE", "OK RESUME", "OK STANDBY", "OK RECOVER", "OK STOP ALL",
                "ERR commande appliquée ")):
            self.expected_page = None
            self.clear()
            self.refresh()
        elif edited(msg.split()):
            self.refresh()
        elif msg.startswith("ERR "):
            self.expected_page = None
            if not self.panel:
                self.notice.configure(text=msg[:78], fg=GOLD)
        return False

    def close(self):
        if self.closed:
            return
        self.closed = True
        if self.timer:
            self.win.after_cancel(self.timer)
        if self.panel:
            self.panel.close()
            self.panel = None
        self.cancel_input()
        self.release_all()
        self.desk.wing = None
        self.win.destroy()


class Rails:
    """Surface réservée au niveau. La conduite classique est masquée et inhibée."""
    def __init__(self, wing):
        self.wing, self.desk = wing, wing.desk
        self.core, self.queue = Contacts(), Queue()
        self.native = self.process = self.timer = self.bounds = None
        self.arming = None
        self.before_arm = False
        self.closed = False
        self.cache = {}
        self.canvas = tk.Canvas(wing.win, bg=BG, highlightthickness=0, borderwidth=0,
                                width=max(790, min(936, wing.bank.winfo_reqwidth())),
                                height=max(340, wing.bank.winfo_reqheight()), takefocus=1)
        self.windows = self.canvas.tk.call("tk", "windowingsystem") == "win32"
        platform = "Windows · deux doigts" if self.windows else "Tk · un pointeur"
        self.hint = platform+"    /    Glisser jusqu’au niveau, puis le déplacer.    /    Échap pour suspendre."
        if not self.windows:
            # Sur Windows aucune liaison souris sur le Canvas. Un événement
            # promu par le système ne doit jamais doubler une commande.
            for name, kind in (("<ButtonPress-1>", "down"), ("<B1-Motion>", "move"),
                               ("<ButtonRelease-1>", "up"), ("<Leave>", "cancel")):
                self.canvas.bind(name, lambda ev, k=kind: self.mouse(ev, k))
        self.canvas.bind("<Configure>", lambda _: self.draw())
        if wing.stamp is not None:
            self.core.update(wing.page, wing.rails, wing.stamp)

    def geometry(self):
        return (Tracks(self.canvas.winfo_width(), self.canvas.winfo_height()),
                self.canvas.winfo_rootx(), self.canvas.winfo_rooty())

    def front(self):
        try:
            focus = self.canvas.focus_displayof()
            return (self.canvas.winfo_viewable() and focus and focus.winfo_toplevel() == self.wing.win
                    and self.canvas.grab_current() is None and (not self.native or self.native.current()))
        except (KeyError, tk.TclError, OSError):
            return False

    def connected(self):
        return (self.process is not None and self.process is self.desk.proc
                and not getattr(self.desk, "lost", False) and not self.desk.closing
                and self.process.poll() is None)

    def mouse(self, event, kind):
        if self.core.enabled and not self.windows:
            self.queue.put(Event(kind, 1, event.x, event.y, time.monotonic()))
        return "break"

    def arm(self):
        if self.closed:
            return
        if self.core.enabled or self.arming is not None:
            self.pause("Rails suspendus.")
            return
        self.process = self.desk.proc
        if not self.connected() or not self.wing.page or not self.core.rails:
            self.pause("Vérifier le moteur, la page et ses affectations.")
            return
        self.canvas.focus_set()
        if not self.front():
            self.pause("Remettre les faders au premier plan.")
            return
        self.bounds = self.geometry()
        self.arming = time.monotonic()
        self.before_arm = self.wing.pending is not None
        self.core.note = "Vérification des niveaux…"
        self.draw()
        self.wing.refresh()
        self.schedule()

    def update(self, page, rails):
        initial = {i: rail.target for i, rail in self.core.rails.items()}
        self.core.update(page, rails, self.wing.stamp)
        if self.arming is not None:
            now = time.monotonic()
            if (not self.connected() or not self.front() or self.geometry() != self.bounds
                    or now-self.arming >= 2 or initial != {i: r.target for i, r in rails.items()}):
                self.pause("Page ou fenêtre modifiée. Relâcher les contacts.")
                return
            if self.before_arm:
                # Une lecture de fond était déjà en vol lors de l'appui.
                self.before_arm = False
                self.wing.refresh()
                return
            self.arming = None
            self.queue.drain()
            if self.core.start(self.bounds[0], now) and self.windows:
                if __package__:
                    from .touch_win import PointerWindow
                else:
                    from touch_win import PointerWindow
                try:
                    self.native = PointerWindow(self.canvas.winfo_id(), self.queue)
                    if not self.native.current():
                        self.pause("Fenêtre de faders inactive.")
                        return
                except (OSError, AttributeError, tk.TclError):
                    self.pause("Contacts Windows indisponibles. Revenir aux touches.")
                    return
        if self.process is not None and not self.core.enabled:
            self.pause(self.core.note)
            return
        self.draw()

    def schedule(self):
        if self.timer is None and not self.closed and (self.core.enabled or self.arming is not None):
            self.timer = self.canvas.after(12, self.tick)

    def tick(self):
        self.timer = None
        if self.closed or not self.process:
            return
        if not self.connected() or not self.front() or self.geometry() != self.bounds:
            self.pause("Fenêtre, liaison ou géométrie modifiée.")
            return
        now = time.monotonic()
        if self.arming is not None:
            if now-self.arming >= 2:
                self.pause("Le moteur ne confirme pas la page.")
                return
        else:
            if self.wing.block is None:
                self.pause("Relire les exécuteurs.")
                return
            for line in self.core.tick(self.queue.drain(), now, self.wing.block):
                if self.closed or not self.core.enabled or not self.connected() or self.queue.lost:
                    break
                self.wing.send(line)
            if not self.core.enabled:
                self.pause(self.core.note)
                return
            self.draw()
        self.schedule()

    def receive(self, msg):
        if msg.startswith("ERR WINGEDIT #"):
            return False
        if msg.startswith(("OK EXEC ", "ERR EXEC ")):
            if self.core.reply(msg, time.monotonic()):
                if not self.core.enabled:
                    self.pause(self.core.note)
                    self.wing.refresh()
                else:
                    self.draw()
                return True
            if self.process is not None and self.arming is None and not self.core.enabled:
                self.pause(self.core.note)
            parts = msg.split()
            if msg.startswith("ERR EXEC #") or (len(parts) in (9, 10) and parts[3] == "MOVE"):
                return False  # autre geste ou ancien accusé
            if " MOVE " in msg and self.core.enabled:
                self.pause("Fader manipulé ailleurs.")
        if msg.startswith(("OK ASSIGN ", "OK UNASSIGN ", "OK RELEASE", "OK FADER ", "ERR ")):
            if self.process is not None:
                self.pause("État modifié. Vérifier la page avant de reprendre.")
        return False

    def reset(self):
        self.core.page = None
        self.core.rails.clear()
        self.pause("Vérifier la nouvelle page avant de reprendre.")

    def pause(self, reason):
        if self.closed:
            return
        self.disarm()
        self.core.stop(reason)
        self.draw()

    def disarm(self):
        self.arming = self.process = None
        if self.native:
            self.native.close()
            self.native = None
        if self.timer:
            self.canvas.after_cancel(self.timer)
            self.timer = None
        self.queue.drain()

    def close(self, destroyed=False):
        self.closed = True
        self.core.stop("")
        self.disarm()
        if not destroyed:
            self.canvas.destroy()

    def draw(self):
        if self.closed:
            return
        tracks = self.geometry()[0]
        enabled = self.core.enabled
        gripping = {g.slot: g for g in self.core.active.values()}
        note = self.core.note
        if not tracks.ready:
            note = "Agrandir la fenêtre pour dégager les rails."
        elif not note:
            note = "Glisser sur deux séquences distinctes." if self.windows else "Glisser sur un rail."
        prefix = "EN DIRECT" if enabled else "VÉRIFICATION" if self.arming is not None else "EN PAUSE"
        header = (prefix, note)
        if self.cache.get(0) != header:
            self.cache[0] = header
            self.wing.release_button.configure(
                text="Suspendre" if enabled or self.arming is not None else "Activer les rails")
            self.wing.notice.configure(text=f"{prefix}   /   {note}", fg=GREEN if enabled else GOLD)
        for i in range(1, 9):
            rail, grip = self.core.rails.get(i), gripping.get(i)
            state = (tracks, enabled, rail, (grip.y, grip.reached, grip.captured) if grip else None)
            if self.cache.get(i) != state:
                self.cache[i] = state
                self.draw_track(i, tracks, enabled, rail, grip)

    def draw_track(self, i, tracks, enabled, rail, grip):
        c, tag = self.canvas, f"rail{i}"
        c.delete(tag)
        if not tracks.ready:
            return
        left, right = tracks.band(i)
        mid = (left+right)//2
        top, end = tracks.top, tracks.bottom
        ink = INK if rail and enabled else DIM
        accent = (GREEN if grip.captured else YELLOW) if grip else palette.BORDER
        c.create_rectangle(left, 2, right, tracks.height-3, fill=PANEL if rail else FIELD,
                           outline=accent, width=2, tags=tag)
        cap = palette.SELECT if rail and rail.live else BAR if rail else PANEL
        c.create_rectangle(left+1, 3, right-1, 49, fill=cap, outline="", tags=tag)
        c.create_rectangle(left+2, 3, right-2, 6, fill=GREEN if rail and rail.live else palette.DISABLED,
                           outline="", tags=tag)

        def text(y, value, color=ink, px=13):
            # Deux identifiants de cinq chiffres doivent tenir dans la bande
            # minimale, y compris avec les polices de remplacement sous X11.
            font = (keys.FAMILY, -px, "bold")
            while px > 8 and c.tk.call("font", "measure", font, value) > right-left-6:
                px -= 1
                font = (keys.FAMILY, -px, "bold")
            c.create_text(mid, y, text=value, fill=color, font=font, tags=tag)

        text(18, f"{i:02}", INK if rail else DIM, 14)
        if not rail:
            text(37, "Libre", DIM)
            return
        text(37, rail.target, INK, px=13)
        text(64, f"{rail.level/655.35:.1f} %", GREEN if enabled and rail.live else ink, 15)
        level = tracks.y(rail.level)
        c.create_rectangle(mid-7, top-2, mid+7, end+2, fill=BG, outline=palette.BORDER, tags=tag)
        c.create_rectangle(mid-3, level, mid+3, end+1, fill=GREEN if enabled else palette.DISABLED,
                           outline="", tags=tag)
        for step in range(11):
            y = top+(end-top)*step//10
            major = step % 5 == 0
            size = 13 if major else 7
            for side in (-1, 1):
                c.create_line(mid+side*11, y, mid+side*(11+size), y,
                              fill=DIM if major else palette.BORDER, tags=tag)
        c.create_rectangle(mid-24, level-10, mid+24, level+10, fill="#93939d" if enabled else BAR,
                           outline=BG, tags=tag)
        c.create_rectangle(mid-22, level-7, mid+22, level+7, fill="#444450", outline="", tags=tag)
        c.create_line(mid-19, level, mid+19, level, fill=YELLOW if grip else INK, width=2, tags=tag)
        if grip:
            y = max(top, min(end, grip.y))
            c.create_rectangle(left+3, y-11, right-3, y+11, outline=accent, width=2, tags=tag)
            status = "PRIS" if grip.captured else "PRISE" if grip.reached else ("↑" if y > level else "↓")
            text(end+26, status, accent, 15)
        elif rail.live:
            text(end+26, "LECTURE", GREEN, 11)
        text(end+45, str(rail.level), DIM, 12)
