"""Saisies courtes du pupitre. Conserver l'annulation et la modalité natives."""
import re
import tkinter as tk
from tkinter import ttk

if __package__:
    from . import appearance as theme, desk_chrome as chrome
else:
    import appearance as theme
    import desk_chrome as chrome


def number(text, minimum=None, maximum=None):
    raw = text.strip()
    if not re.fullmatch(r"[+-]?[0-9]{1,16}", raw):
        raise ValueError("Entre un nombre entier.")
    value = int(raw, 10)
    if minimum is not None and value < minimum:
        raise ValueError(f"Le minimum est {minimum}.")
    if maximum is not None and value > maximum:
        raise ValueError(f"Le maximum est {maximum}.")
    return value


def _ask(title, prompt, parent, initial, convert):
    # Construire uniquement sur demande, dans le même interpréteur que le parent.
    from tkinter.simpledialog import Dialog

    class Prompt(Dialog):
        def body(self, master):
            self.configure(background=theme.BACKGROUND)
            master.configure(bg=theme.PANEL, padx=14, pady=9)
            self.minsize(340, 142)
            tk.Label(master, text=prompt, wraplength=415, justify="left",
                     fg=theme.TEXT, bg=theme.PANEL, font=(chrome.FAMILY, -15, "bold"),
                     anchor="w").pack(fill="x", pady=(0, 8))
            self.field = ttk.Entry(master, font=(chrome.FAMILY, -17), width=34)
            self.field.pack(fill="x", ipady=3)
            if initial is not None:
                self.field.insert(0, str(initial))
                self.field.selection_range(0, "end")
                self.field.icursor("end")
            self.message = tk.Label(master, bg=theme.PANEL, fg=theme.ACCENT,
                                    text="", anchor="w", font=(chrome.FAMILY, -13))
            self.message.pack(fill="x", pady=(4, 0))
            return self.field

        def buttonbox(self):
            footer = tk.Frame(self, bg=theme.PANEL, padx=10, pady=7)
            footer.pack(fill="x", side="bottom", padx=5, pady=(0, 5))
            ttk.Button(footer, text="Valider", width=12, command=self.ok).pack(side="right")
            ttk.Button(footer, text="Annuler", width=12, command=self.cancel).pack(side="right", padx=6)
            self.bind("<Return>", self.ok)
            self.bind("<Escape>", self.cancel)
            chrome.attach(self)

        def validate(self):
            try:
                self.value = convert(self.field.get())
            except ValueError as error:
                self.message.configure(text=str(error))
                self.field.selection_range(0, "end")
                return False
            return True

        def apply(self):
            self.result = self.value

    return Prompt(parent, "GrandFA   /   " + title).result


def askstring(title, prompt, *, parent, initialvalue=None):
    # Les identifiants à retaper et les textes de macros sont comparés à l'identique.
    return _ask(title, prompt, parent, initialvalue, str)


def askinteger(title, prompt, *, parent, minvalue=None, maxvalue=None, initialvalue=None):
    return _ask(title, prompt, parent, initialvalue, lambda s: number(s, minvalue, maxvalue))
