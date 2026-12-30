"""Relevés des exécuteurs et maintiens locaux de leurs cases."""
from dataclasses import dataclass
from itertools import count
import re
import time
from tkinter import TclError
from typing import NamedTuple

if __package__:
    from .touch import snapshot
else:
    from touch import snapshot


# Les lectures sont corrélées dans le pupitre. Les gestes, eux, reçoivent
# leurs identifiants du moteur, même après le redémarrage du seul pupitre.
_REQUESTS = count(time.monotonic_ns())
LOW = 1 << 63
LIMIT = 1 << 64
BLOCK = 65536


def request():
    return next(_REQUESTS) % (LOW-1) + 1


def pulse_busy(desk, slot):
    """Les vues locales partagent les cases de la page active."""
    # Un autre écran peut tenir la touche avant le premier reçu PLAYBACKS.
    surface = getattr(desk, "surface", None)
    displays = getattr(surface, "displays", None)
    for view in displays.all() if displays is not None else (surface,):
        held = getattr(getattr(view, "play", None), "contact", None)
        if held and held[1] == slot:
            return True
    bank = getattr(desk, "wing", None)
    if bank and slot in bank.held:
        return True
    pad = getattr(getattr(desk, "layouts", None), "held", None)
    if pad and pad.secondary == slot:
        return True
    remote = getattr(getattr(desk, "remotes", None), "held", None)
    if not remote:
        return False
    # Un geste dont l'adresse est inconnue ne prouve pas la case libre.
    return getattr(remote, "pulse_slot", None) in (None, slot)


class ButtonGesture:
    """Associer un appui ttk à la décision visible jusqu’au relâchement."""

    def __init__(self, controls, intent, interrupted=None):
        self.intent = intent
        self.interrupted = interrupted
        self.held = None
        for button in controls:
            button.bind("<ButtonPress-1>", self.begin)
            button.bind("<ButtonRelease-1>", self.end)
            button.bind("<Unmap>", self.cancel, add="+")
            for key in ("<<Invoke>>", "<space>", "<Return>", "<KP_Enter>"):
                if button.bind_class(button.winfo_class(), key):
                    button.bind(key, self.keyboard)

    def begin(self, event):
        button = event.widget
        before = None if button.instate(["disabled"]) else self.intent(button)
        self.held = (button, before) if before is not None else None

    def cancel(self, event=None):
        if event is None or self.held and self.held[0] is event.widget:
            self.held = None

    def end(self, event):
        held, self.held = self.held, None
        button = event.widget
        if (held and held[0] is button and button.instate(["!disabled"])
                and self.intent(button) == held[1]):
            return  # ttk contrôle ensuite le pointeur et l’état « pressed ».
        if self.interrupted and button.instate(["pressed", "!disabled"]):
            self.interrupted()
        button.state(["!pressed"])
        return "break"

    def keyboard(self, event):
        # L’animation native peut traiter d’autres événements avant invoke.
        self.cancel()
        button = event.widget
        if button.instate(["!disabled"]) and self.intent(button) is not None:
            button.invoke()
        return "break"


class GestureGuard:
    """Surveiller le seul geste de cette fenêtre, sans prendre de capture."""

    def __init__(self, widget, active, cancel):
        # Le pupitre retire également les rappels de la racine à la fermeture.
        # Garder en un même lieu l'inscription et la destruction des commandes Tcl.
        self.clock = widget.nametowidget(".")
        self.widget = widget
        self.top = widget.winfo_toplevel()
        self.active = active
        self.cancel = cancel
        self.timer = None
        self.visible = self.closed = False
        self.keyboard = None
        widget.bind("<Destroy>", self._destroy, add="+")

    def _destroy(self, event):
        if event.widget is self.widget:
            self.closed = True
            self.stop()

    def stop(self):
        if self.timer is not None:
            self.clock.after_cancel(self.timer)
            self.timer = None
        self.visible = False
        self.keyboard = None

    def valid(self):
        try:
            # Un dialogue Tk peut s'emparer du pointeur sans apporter le
            # focus à un widget Python. Les fenêtres natives sont opaques.
            if self.widget.grab_current() is not None:
                return False
            visible = self.widget.winfo_viewable()
            if self.visible and not visible:
                return False
            if visible:
                # Le focus clavier peut rester dans une seconde fenêtre lors
                # de l'appui à la souris. Accepter sa venue vers la nôtre,
                # jamais sa disparition ni le passage à une troisième vue.
                current = self.widget.focus_displayof()
                keyboard = current.winfo_toplevel() if current is not None else None
                if self.visible and keyboard is not self.keyboard and keyboard is not self.top:
                    return False
                self.keyboard = keyboard
            self.visible = visible
            return True
        except (TclError, KeyError):
            return False

    def allow(self):
        """Vérification immédiate, y compris avant d'exploiter un reçu tardif."""
        if self.closed:
            return False
        active = self.active()
        if not active:
            self.stop()
        if not self.valid():
            self.stop()
            if active:
                self.cancel()
            return False
        if self.timer is None:
            self.timer = self.clock.after(40, self._check)
        return True

    def _check(self):
        self.timer = None
        if not self.closed and self.active():
            self.allow()
        else:
            self.stop()


class KeyReleases:
    """Un couple de répétition X11 de même date ne termine pas le geste."""

    def __init__(self, widget, release):
        self.clock, self.release = widget.nametowidget("."), release
        self.widget = widget
        self.waiting = {}
        widget.bind("<Destroy>", self._destroy, add="+")

    def _destroy(self, event):
        if event.widget is self.widget:
            for _, job in self.waiting.values():
                self.clock.after_cancel(job)
            self.waiting.clear()

    def press(self, event):
        previous = self.waiting.pop(event.keysym.lower(), None)
        if previous:
            released, job = previous
            self.clock.after_cancel(job)
            if released.time != getattr(event, "time", None):
                self.release(released)

    def up(self, event):
        if not getattr(event, "time", 0):
            return self.release(event)
        key = event.keysym.lower()
        if key not in self.waiting:
            self.waiting[key] = event, self.clock.after_idle(self._end, key)

    def _end(self, key):
        event, _ = self.waiting.pop(key)
        self.release(event)


@dataclass
class Block:
    base: int
    revision: int
    used: int = 0

    def take(self):
        if self.used >= BLOCK-1:
            return None
        self.used += 1
        return self.base + self.used


class Binding(NamedTuple):
    epoch: int
    page: int
    slot: int
    target: str | None
    revision: int

    def order(self, action, tag):
        return f"EXEC {self.page}:{self.slot} {action} {self.target} {self.revision} {tag}"

    def edit(self, target, tag):
        return f"WINGEDIT {self.revision} {tag} {self.page}:{self.slot} {self.target or '-'} {target}"


def reading(msg, tag, last):
    """Aucune version partielle ou non étiquetée n’est utilisable."""
    fields = msg.split()
    if (len(msg) > 512 or not 6 <= len(fields) <= 14
            or fields[:3] != ["OK", "WING", f"#{tag}"]
            or not re.fullmatch(r"base=[1-9][0-9]{0,19}", fields[-2])
            or not re.fullmatch(r"revision=(0|[1-9][0-9]{0,19})", fields[-1])):
        raise ValueError("Relevé des exécuteurs incomplet.")
    base, revision = int(fields[-2][5:]), int(fields[-1][9:])
    if (not LOW <= base < LIMIT or base % BLOCK or base <= last
            or revision >= LIMIT):
        raise ValueError("Relevé des exécuteurs périmé.")
    page, rails = snapshot("OK WING " + " ".join(fields[3:-2]))
    if list(rails) != sorted(rails):
        raise ValueError("Ordre des cases ambigu.")
    live, seen = {}, {}
    for rail in rails.values():
        if (seen.setdefault(rail.target, rail.live) != rail.live
                or rail.live and live.setdefault(rail.sequence, rail.target) != rail.target):
            raise ValueError("Lectures de séquence incompatibles.")
    return page, rails, Block(base, revision)


def receipt(msg):
    """Extraire uniquement l'identifiant d’un retour de conduite protégé."""
    words = msg.split()
    if len(words) < 3:
        return None
    if words[:2] in (["ERR", "EXEC"], ["ERR", "WINGEDIT"]):
        raw = words[2].removeprefix("#")
    elif msg.startswith(("OK ASSIGN ", "OK UNASSIGN ", "ERR commande appliquée ")) and words[-1].startswith("#"):
        raw = words[-1][1:]
    elif words[:2] == ["OK", "EXEC"] and len(words) >= 6:
        index = {"GO": 6, "STOP": 6, "FLASH": 7, "SOLO": 7, "TEMP": 9, "MOVE": 8,
                 "NEXT": 8, "BACK": 8, "HOLD": 8, "RESUME": 8}.get(words[3])
        if index is None or index >= len(words):
            return None
        raw = words[index]
    else:
        return None
    if re.fullmatch(r"[1-9][0-9]{18,19}", raw) and LOW < int(raw) < LIMIT:
        return int(raw)
    return None


def applied(msg, block):
    """Un reçu d'affectation retardé ne doit pas libérer un nouveau maintien."""
    if block and msg.startswith(("OK ASSIGN ", "OK UNASSIGN ")):
        result = re.search(r" revision=([0-9]{1,20}) #[0-9]{1,20}$", msg)
        if result and int(result[1]) <= block.revision:
            return True
    return False
