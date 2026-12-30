"""Touches communes aux exécuteurs et à la conduite temporelle."""
import sys
import tkinter as tk
from tkinter import ttk

if __package__:
    from . import appearance as palette
else:
    import appearance as palette

FAMILY = "Helvetica Neue" if sys.platform == "darwin" else "Segoe UI" if sys.platform == "win32" else "DejaVu Sans"
MONO = "Menlo" if sys.platform == "darwin" else "Consolas" if sys.platform == "win32" else "DejaVu Sans Mono"
GREEN = "#47e783"
NORMAL, ACTIVE = "DeskKey.TButton", "Active.DeskKey.TButton"
LIVE, STOP = "Live.DeskKey.TButton", "Stop.DeskKey.TButton"


def install(parent):
    """Styles locaux au thème actif. Aucun changement des classes de liaison Tk."""
    style = ttk.Style(parent)
    if style.configure(NORMAL):
        return
    style.configure(NORMAL, font=(FAMILY, -13, "bold"), padding=(6, 5))
    for name, fg, bg in ((LIVE, GREEN, "#2c4539"), (STOP, palette.TEXT, "#733338"),
                         (ACTIVE, palette.ACCENT, palette.SELECT)):
        style.configure(name, foreground=fg, background=bg, lightcolor=bg, darkcolor=bg)


class Key(ttk.Button):
    """Conserver l’activation clavier asynchrone du bouton Tk classique."""

    def __init__(self, parent, text, command, *, style=NORMAL, latch=None):
        super().__init__(parent, text=text, command=command, width=0, style=style)
        self._latch = latch
        self._pending_key = None
        # Sous Tk 8.6, ttk::button::activate bloque les autres gestes 100 ms.
        # Ne pas bloquer un UP de FLASH ou de SOLO pendant le retour visuel.
        self.bind("<KeyPress-space>", self._keyboard)
        self.bind("<<Invoke>>", self._keyboard)
        for event in ("<ButtonPress-1>", "<Unmap>", "<Destroy>"):
            self.bind(event, self._cancel_key)
        if latch:
            self.bind("<ButtonPress-1>", lambda _: latch(), add="+")
            self.bind("<KeyPress-Return>", self._return)

    def _return(self, _):
        # Un autre appui en cours garde sa cible jusqu’à son relâchement.
        if self._pending_key is not None or self.instate(("pressed",)):
            return "break"
        self._latch()

    def _keyboard(self, _):
        if self._pending_key is None and self.instate(("!disabled", "!pressed")):
            if self._latch:
                self._latch()
            # Laisser l’état pressed au seul pointeur. Un relâchement de
            # souris isolé ne doit pas valider un appui clavier en attente.
            self.state(("selected",))
            self._pending_key = self.after(100, self._finish_key)
        return "break"

    def _cancel_key(self, event):
        if self._pending_key is not None:
            self.after_cancel(self._pending_key)
            self._pending_key = None
            if event.type != tk.EventType.Destroy:
                self.state(("!selected",))

    def _finish_key(self):
        self._pending_key = None
        self.state(("!selected",))
        self.invoke()
