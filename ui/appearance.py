"""Palette de régie limitée à l’interpréteur Tk du pupitre."""
from tkinter import TclError, ttk


THEME = "lanterne"
# Les sélections partagent le jaune et le gris lavande du pupitre.
# Les couleurs de retour moteur restent indépendantes des états Tk.
BACKGROUND, PANEL, FIELD = "#050506", "#19191e", "#101013"
TEXT, SUBTLE, BORDER = "#f2f2f6", "#c7c7cf", "#474752"
ACCENT, INK, BUTTON = "#ffdb19", BACKGROUND, "#27272e"
SELECT, HOVER = "#565663", "#36363f"
MUTED, DISABLED = PANEL, "#85858f"


def text_on_swatch(fill):
    """Contraste du numéro sur l’aplat DMX, sans modifier le niveau affiché."""
    def linear(channel):
        x = channel/255
        return x/12.92 if x <= .04045 else ((x+.055)/1.055)**2.4
    r, g, b = bytes.fromhex(fill.removeprefix("#"))
    light = .2126*linear(r) + .7152*linear(g) + .0722*linear(b)
    # Le contraste du noir vaut (L + 0,05) / 0,05 et celui du blanc son inverse × 21.
    return "#000000" if (light+.05)/.05 >= 1.05/(light+.05) else "#ffffff"


def _settings():
    """Conserver les polices et les hauteurs spécifiques de chaque feuille."""
    edge = [("disabled", HOVER), ("focus", ACCENT), ("active", SUBTLE)]
    foreground = [("disabled", DISABLED), ("pressed", INK), ("selected", ACCENT)]
    surface = [("disabled", MUTED), ("pressed", ACCENT), ("selected", SELECT),
               ("active", HOVER)]
    settings = {
        ".": {
            "configure": dict(background=PANEL, foreground=TEXT, fieldbackground=FIELD,
                              troughcolor=FIELD, selectbackground=SELECT, selectforeground=ACCENT,
                              bordercolor=BORDER, lightcolor=PANEL, darkcolor=PANEL,
                              focuscolor=ACCENT, insertcolor=ACCENT, arrowcolor=TEXT),
            "map": dict(foreground=[("disabled", DISABLED)],
                        background=[("disabled", PANEL), ("active", BUTTON)]),
        },
        "TNotebook": {"configure": dict(background=BACKGROUND, tabmargins=0, borderwidth=1)},
        "TNotebook.Tab": {
            "configure": dict(background=MUTED, foreground=SUBTLE, padding=(8, 4)),
            "map": dict(background=[("disabled", MUTED), ("selected", SELECT), ("active", BUTTON)],
                        foreground=[("disabled", DISABLED), ("selected", ACCENT), ("active", TEXT)],
                        lightcolor=[("disabled", BORDER), ("selected", ACCENT), ("active", BORDER)],
                        padding=[("selected", (8, 4))]),
        },
        "Treeview": {
            "configure": dict(background=FIELD, fieldbackground=FIELD, foreground=TEXT,
                              bordercolor=BORDER, borderwidth=1, rowheight=23),
            "map": dict(background=[("selected", SELECT)], foreground=[("selected", ACCENT)],
                        bordercolor=edge),
        },
        "Treeview.Heading": {
            "configure": dict(background=BUTTON, foreground=TEXT, padding=(2, 3),
                              relief="flat", lightcolor=BUTTON, darkcolor=PANEL),
            "map": dict(background=surface, foreground=foreground),
        },
        "TSeparator": {"configure": dict(background=BORDER)},
        "TPanedwindow": {"configure": dict(background=BORDER)},
        "Sash": {"configure": dict(sashthickness=5, gripcount=0)},
        "TProgressbar": {"configure": dict(background=ACCENT, troughcolor=FIELD)},
    }
    for name in ("TButton", "Toolbutton", "TMenubutton"):
        settings[name] = {
            "configure": dict(background=BUTTON, foreground=TEXT, padding=(6, 3),
                              relief="flat", borderwidth=1, lightcolor=BUTTON, darkcolor=BUTTON),
            "map": dict(background=surface, bordercolor=edge, foreground=foreground, arrowcolor=foreground,
                        lightcolor=surface, darkcolor=surface, relief=[("pressed", "flat")]),
        }
    for name in ("TCheckbutton", "TRadiobutton"):
        settings[name] = {
            "configure": dict(background=PANEL, foreground=TEXT, indicatorbackground=FIELD,
                              indicatorforeground=INK, indicatormargin=(1, 1, 5, 1)),
            "map": dict(background=[("disabled", PANEL), ("active", BUTTON)],
                        foreground=[("disabled", DISABLED), ("selected", ACCENT)],
                        indicatorbackground=[("disabled", "selected", SUBTLE), ("selected", ACCENT),
                                             ("active", BORDER)],
                        indicatorforeground=[("selected", INK)]),
        }
    for name in ("TEntry", "TSpinbox", "TCombobox"):
        settings[name] = {
            "configure": dict(background=BUTTON, foreground=TEXT, fieldbackground=FIELD,
                              selectbackground=SELECT, selectforeground=ACCENT, padding=(4, 3),
                              borderwidth=1, lightcolor=FIELD, darkcolor=FIELD, arrowcolor=TEXT),
            "map": dict(background=[("disabled", MUTED), ("active", HOVER), ("readonly", BUTTON)],
                        fieldbackground=[("disabled", MUTED), ("readonly", FIELD)],
                        foreground=[("disabled", DISABLED), ("readonly", TEXT)],
                        arrowcolor=[("disabled", DISABLED), ("active", ACCENT)],
                        bordercolor=edge, lightcolor=[("focus", FIELD)],
                        darkcolor=[("focus", FIELD)],
                        selectbackground=[("disabled", MUTED), ("!focus", FIELD), ("focus", SELECT)],
                        selectforeground=[("disabled", DISABLED), ("!focus", TEXT), ("focus", ACCENT)]),
        }
    for name in ("TScrollbar", "TScale"):
        settings[name] = {
            "configure": dict(arrowcolor=SUBTLE, background=BORDER, troughcolor=FIELD,
                              lightcolor=BORDER, darkcolor=BORDER, bordercolor=FIELD,
                              arrowsize=13),
            "map": dict(background=surface, arrowcolor=[("disabled", DISABLED), ("pressed", INK), ("active", TEXT)]),
        }
    return settings


def install(root):
    """Un seul thème par interpréteur. Les menus système gardent leur apparence native."""
    if __package__:
        from . import desk_chrome
    else:
        import desk_chrome
    desk_chrome.install(root)
    style = ttk.Style(root)
    if THEME not in style.theme_names():
        if "clam" not in style.theme_names():
            return False
        try:
            style.theme_create(THEME, parent="clam", settings=_settings())
        except TclError:
            # Un port Tk minimal peut ne pas proposer tous les éléments de clam.
            return False
    if style.theme_use() != THEME:
        style.theme_use(THEME)
    for option, color in (("background", FIELD), ("foreground", TEXT),
                          ("selectBackground", SELECT), ("selectForeground", ACCENT),
                          ("highlightBackground", BORDER), ("highlightColor", ACCENT)):
        root.option_add("*TCombobox*Listbox." + option, color, "widgetDefault")
    return True
