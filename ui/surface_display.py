"""Local display arrangement on the programming surface."""

from dataclasses import replace
import time

if __package__:
    from . import brand, build_info
    from .live_save import SaveConfirmation
    from .surface_display_state import DisplaySettings, DisplayState, SCALES
    from .surface_paint import (
        BLACK,
        DARK,
        EMPTY,
        KEY,
        BAR,
        SELECT,
        LINE,
        WHITE,
        SOFT,
        DIM,
        YELLOW,
        GREEN,
        RED,
        CYAN,
    )
    from .surface_menu import caption
else:
    import brand, build_info
    from live_save import SaveConfirmation
    from surface_display_state import DisplaySettings, DisplayState, SCALES
    from surface_paint import (
        BLACK,
        DARK,
        EMPTY,
        KEY,
        BAR,
        SELECT,
        LINE,
        WHITE,
        SOFT,
        DIM,
        YELLOW,
        GREEN,
        RED,
        CYAN,
    )
    from surface_menu import caption

BACKGROUNDS = (
    (BLACK, "None"),
    ("#242531", "Graphite"),
    ("#181e2d", "Minuit"),
    ("#182620", "Sapin"),
    ("#2f2329", "Prune"),
)
FIELDS = (
    "title",
    "control",
    "views",
    "top",
    "columns",
    "command",
    "encoders",
    "screen_encoder",
    "feedback",
    "scale",
    "width",
    "height",
    "appearance",
    "wing",
)
MINIMUM = {"width": 6, "height": 4, "wing": 1}
MAXIMUM = {"width": 48, "height": 32, "wing": 65535 // 15}


class Display:
    def __init__(self, v):
        self.v = v
        self.store = None
        self.state = self.draft = DisplayState()
        self.error = ""
        self.popup = ""
        self.digits = ""
        self.focus = ""
        self.restore_line = False
        self.head = 0
        self.notice = self.notice_timer = None
        self.saved_revision = None
        self.optimum = (12, 8)
        self.background = BLACK
        try:
            self.store = DisplaySettings(v.screen.views.path, v.number)
            self._install(self.store.load())
        except (ValueError, OSError) as exc:
            self._failed(exc)
            if not v.screen.alert:
                v.screen.alert = self.error

    def _failed(self, exc):
        self.error = "Écran local · " + str(exc)

    def _install(self, state):
        if hasattr(self.v,"align") and (self.state.screen_encoder != state.screen_encoder or self.v.encoders != state.encoders):
            self.v.align.reset()
            self.v.link_values = False
            if hasattr(self.v, "timing"):
                self.v.timing.reset()
        self.state = state
        self.restore_line = False
        self.v.rail = state.control
        self.v.encoders = state.encoders
        if hasattr(self.v, "cursor"):
            self.v.cursor.cancel(clear=True)
            self.v.bank = 0
        if self.v.play.wing != state.wing:
            self.v.play.editor.cancel()
            self.v.play.reset()
            self.v.play.wing = state.wing

    def toggle_views(self):
        if self.v.screen.editing:
            self.v.reject("Terminer l’édition des vues avant de masquer la barre.")
            return
        self.state = replace(self.state, views=not self.state.views)
        self.v.cursor.cancel(clear=True)
        self.v.request()

    def actual(self):
        return replace(
            self.state,
            control=self.v.rail,
            encoders=self.v.encoders,
            command=self.state.command or self.restore_line,
            wing=self.v.play.wing,
        )

    def open(self):
        v = self.v
        if v.guard.active or not v.active or v.modal not in (None, "menu"):
            return
        v.blur()
        self.draft = self.actual()
        self.popup = self.digits = self.focus = ""
        if self.store and self.store.ready:
            self.error = ""
        v.modal = "display"
        v.canvas.focus_set()
        v.request()

    def close(self):
        v = self.v
        self.popup = self.digits = self.focus = ""
        v.modal = None
        v.request()
        return "break"

    def back(self):
        if self.popup:
            self.popup = self.digits = ""
            self.v.request()
            return "break"
        return self.close()

    def _apply(self):
        v = self.v
        try:
            if self.store is None:
                raise ValueError("Emplacement des préférences indisponible.")
            if not self.draft.command and v.entry.get().strip():
                raise ValueError("Vide la ligne avant de la masquer.")
            if self.draft != self.state or not self.store.ready:
                self.store.save(self.draft)
        except (ValueError, OSError) as exc:
            self._failed(exc)
            v.request()
            return
        v.blur()
        self._install(self.draft)
        self.error = ""
        v.shade = GREEN
        v.feedback = f"Display {v.screen.views.screen}   ·   " + str(self.state.scale) + " %"
        self.close()

    def _set(self, **opts):
        self.draft = replace(self.draft, **opts)
        self.error = ""
        self.v.request()

    def _adjust(self, name, sign):
        d = self.draft
        if name == "columns":
            self._set(columns=max(1, min(3, d.columns + sign)), views=True)
        elif name == "scale":
            self._set(scale=SCALES[max(0, min(len(SCALES) - 1, SCALES.index(d.scale) + sign))])
        elif name == "appearance":
            self._set(appearance=(d.appearance + sign) % len(BACKGROUNDS))
        elif name in MINIMUM:
            value = getattr(d, name) or self.optimum[int(name == "height")]
            self._set(**{name: max(MINIMUM[name], min(MAXIMUM[name], value + sign))})

    def _edit(self, token):
        if token == "cancel":
            return self.back()
        if token == "back":
            self.digits = self.digits[:-1]
        elif token == "clear":
            self.digits = ""
        elif len(token) == 1 and token in "0123456789":
            if len(self.digits) < len(str(MAXIMUM[self.popup])):
                self.digits += token
        elif token in ("auto", "enter"):
            value = (1 if self.popup == "wing" else 0) if token == "auto" else int(self.digits or "0")
            if token == "enter" and not MINIMUM[self.popup] <= value <= MAXIMUM[self.popup]:
                self.error = (
                    "Wing ID de 1 à 4 369 attendu."
                    if self.popup == "wing"
                    else f"Choisis de {MINIMUM[self.popup]} à {MAXIMUM[self.popup]} cases, ou Auto."
                )
                self.v.request()
                return
            self._set(**{self.popup: value})
            return self.back()
        self.error = ""
        self.v.request()

    def action(self, key):
        if not key.startswith("display:"):
            return
        token = key[8:]
        if token == "cancel":
            return self.back()
        if self.popup in MINIMUM:
            return self._edit(token)
        if self.popup:
            field, value = token.split(".", 1) if "." in token else ("", "")
            if field == self.popup and value.isascii() and value.isdigit() and len(value) <= 3:
                n = int(value)
                if (field == "scale" and n in SCALES) or (field == "appearance" and n < len(BACKGROUNDS)):
                    self._set(**{field: n})
                    self.back()
            return
        if token == "ack":
            self.error = ""
        elif token == "apply":
            self._apply()
        elif token == "reload" and self.store is not None:
            try:
                self.draft = self.store.load()
                self.error = ""
            except (ValueError, OSError) as exc:
                self._failed(exc)
        elif token == "defaults":
            self.draft = DisplayState()
            self.error = ""
        elif token == "columns":
            self._set(columns=self.draft.columns % 3 + 1, views=True)
        elif token == "reset":
            self._set(width=0, height=0)
        elif token == "screens":
            self.close()
            self.v.windows.display()
        elif token == "spaces":
            self.close()
            self.v.desk.workspaces.organize()
        elif token in ("views", "encoders", "screen_encoder", "title", "command", "feedback", "control"):
            self._set(**{token: not getattr(self.draft, token)})
        elif token == "top":
            self._set(top=not self.draft.top, views=True)
        elif token in ("scale", "appearance", "width", "height", "wing"):
            self.popup = token
            self.digits = self.error = ""
        elif token[:-1] in FIELDS and token[-1:] in ("+", "-"):
            self._adjust(token[:-1], 1 if token[-1] == "+" else -1)
        self.v.request()

    def key(self, event):
        k = event.keysym.lower()
        if k in ("escape", "f2", "f12"):
            return self.back()
        if self.popup in MINIMUM:
            if k.startswith("kp_"):
                k = k[3:]
            self._edit({"return": "enter", "backspace": "back", "delete": "clear"}.get(k, k))
        elif self.popup:
            if k in ("up", "left", "down", "right"):
                self._adjust(self.popup, -1 if k in ("up", "left") else 1)
            elif k in ("return", "kp_enter", "space"):
                self.back()
        elif k in ("tab", "down", "up"):
            order = (*FIELDS, "reset", "defaults", "reload", "apply")
            move = -1 if k == "up" or (k == "tab" and getattr(event, "state", 0) & 1) else 1
            self.focus = (
                order[(order.index(self.focus) + move) % len(order)]
                if self.focus in order
                else order[0 if move == 1 else -1]
            )
            self.v.request()
        elif k in ("return", "kp_enter", "space"):
            self.action("display:" + (self.focus or "apply"))
        elif k in ("left", "right"):
            self._adjust(self.focus or "scale", 1 if k == "right" else -1)
        return "break"

    def cancel_notice(self):
        if self.notice_timer is not None:
            self.v.root.after_cancel(self.notice_timer)
        self.notice = self.notice_timer = None

    def _expired(self):
        self.notice_timer = None
        self.v.request()

    def saved(self, line):
        # A status check can mention an unrelated writer or a previous
        # revision. Only a correlated completion may show a green notice.
        if self.state.feedback and (isinstance(line, SaveConfirmation)
                                    or line.startswith("OK SAVE revision=")):
            self.cancel_notice()
            self.saved_revision = line.revision if isinstance(line, SaveConfirmation) else None
            self.notice = time.monotonic() + 1.65
            self.notice_timer = self.v.root.after(1680, self._expired)

    def message(self, p, box):
        if self.notice is None or not self.state.feedback or self.v.modal:
            return
        if self.notice <= time.monotonic():
            self.notice = None
            return
        title = "Show saved"
        if self.saved_revision is not None:
            v = self.v
            feed = v.desk.readout.feed
            if (v.desk.lost or v.process is not v.desk.proc or feed.process is not v.process
                    or self.saved_revision < feed.floor
                    or (v.data is not None and self.saved_revision < v.data.revision)):
                self.cancel_notice()
                return
            title += f"  ·  {self.saved_revision}"
        x, y, r, b = box
        s = p.scale
        center = (x + r) / 2
        p.bevel(center - 112 * s, b - 44 * s, center + 112 * s, b - 4 * s, KEY, 5, GREEN)
        p.txt(center, b - 24 * s, title, GREEN, 15, bold=True, width=212 * s)
        # A click on the notice cannot trigger a hidden control.
        p.region("blank", (center - 112 * s, b - 44 * s, center + 112 * s, b - 4 * s))

    def layout(self, p, w, h):
        v = self.v
        d = self.state
        self.background = BACKGROUNDS[d.appearance][0]
        # Small windows must retain usable input and a way out of every dialog.
        fit = min(w / 982, h / 576)
        p.scale = s = max(0.59, min(fit, p.scale * d.scale / 100))
        left = round((36 if d.screen_encoder else 41) * s) if v.rail else 0
        limit = 177 if d.screen_encoder else 203
        strip = round(max(128 * s, min(h * 0.25, limit * s))) if v.encoders else 0
        bottom = h - strip
        has_line = bool(d.command or self.restore_line or v.keys or v.entry.get().strip())
        above = bottom - round(39 * s) if has_line else bottom
        self.head = head = round(31 * s) if d.title or not has_line else 0
        # These configuration pages occupy the desk up to the right edge.
        # Keep the user's view column settings intact for the return.
        modal = getattr(v, "modal", None)
        settings = modal == "patch" or (
            modal == "menu" and getattr(getattr(v, "main_menu", None), "page", "") == "network")
        show_views = (d.views or v.screen.editing) and not settings
        across = show_views and d.top
        view_width = 77 if d.screen_encoder else 92
        right = w - round(min(w * 0.245, view_width * s * d.columns)) if show_views and not across else w
        top = min(round((above - head) * 0.26), round(72 * s * d.columns)) if across else 0
        if head:
            p.box(left, 0, w, head, KEY)
            p.button((left, 0, left + 92 * s, head), "rail:Menu", "Menu", size=13, tip="Menu · F2")
            menu = left + 92 * s
            p.button(
                (menu, 0, menu + 108 * s, head),
                "rail:Configure",
                f"Display {v.screen.views.screen}",
                True,
                size=13,
                tip="Configure Display",
            )
            label = menu + 120 * s
            if d.title:
                stamp = brand.draw(p, brand.WORD, label + 48*s, head / 2, 96*s, head-1)
                pad = 104*s if stamp else 0
                prefix = build_info.RELEASE if stamp else build_info.VERSION
                label_text = f"{prefix}      {caption(v.desk.directory)}"
                p.txt(label + pad, head / 2, label_text, SOFT, 13, "w", width=334*s - pad)
                label += 346 * s
            end = w
            if not has_line:
                p.button(
                    (w - 95 * s, 0, w, head),
                    "stop:all",
                    "Stop All",
                    fg=WHITE,
                    bg="#723337",
                    bold=True,
                    size=13,
                )
                p.button(
                    (w - 220 * s, 0, w - 95 * s, head),
                    "display:line",
                    "Command Line",
                    size=12,
                    tip="Rouvrir la ligne de commande",
                )
                end = w - 220 * s
            p.txt(
                end - 10 * s,
                head / 2,
                v.warning or v.tip or v.feedback,
                RED if v.warning else SOFT if v.tip else v.shade,
                12,
                "e",
                width=end - label - 15 * s,
            )
        if show_views:
            bar = (left, head, w, head + top) if across else (right, head, w, above)
            v.screen.bar(p, *bar, across, d.columns)
        return left, head + top, right, above, bottom, has_line

    def viewport(self, p, box):
        x, y, r, b = box
        d = self.state
        self.optimum = max(6, min(48, round((r - x) / (86 * p.scale)))), max(
            4, min(32, round((b - y) / (76 * p.scale)))
        )
        if self.v.screen.editing or self.v.screen.quick or self.v.screen.history or not (d.width or d.height):
            return box
        wanted_w = (r - x) * d.width / self.optimum[0] if d.width else r - x
        wanted_h = (b - y) * d.height / self.optimum[1] if d.height else b - y
        # Fit the whole saved view even when a physical display is small.
        wide = wanted_w > r - x + 1 or wanted_h > b - y + 1
        w = min(r - x, max(720 * p.scale, round(wanted_w)))
        h = min(b - y, max(263 * p.scale, round(wanted_h)))
        if w < r - x or h < b - y:
            p.box(x, y, r, b, "#34353e" if not d.appearance else self.background)
            p.region("rail:Configure", box, "Configurer la zone de travail")
        if wide:
            p.box(x, y, x + w, y + h, "", "#8f5c31", 4)
            return x + 3, y + 3, x + w - 3, y + h - 3
        return x, y, x + w, y + h

    def draw(self, p, box):
        a, t, c, b = box
        natural = p.scale
        p.scale = m = max(0.49, min(natural, (c - a - 12) / 434, (b - t - 10) / 434))
        try:
            x = (c + a - 434 * m) / 2
            y = (t + b - 434 * m) / 2

            def rect(l, u, r, d):
                return (x + l * m, y + u * m, x + r * m, y + d * m)

            def txt(l, u, label, color=WHITE, size=16, width=140, anchor="center", bold=False):
                p.txt(x + l * m, y + u * m, label, color, size, anchor, bold, width * m)

            def button(name, l, u, r, d, label="", on=False, tip="", bg=None, sz=17):
                hit = rect(l, u, r, d)
                p.rounded(
                    *hit,
                    bg or (SELECT if on else KEY),
                    min(7 * m, 4) if self.popup else 2 * m,
                    WHITE if name and name == self.focus else "#0a0a0d",
                    max(1, m),
                )
                if label:
                    lines = label.split("\n")
                    for i, line in enumerate(lines):
                        txt(
                            (l + r) / 2,
                            (u + d) / 2 + (i - (len(lines) - 1) / 2) * sz,
                            line,
                            YELLOW if on else WHITE,
                            sz,
                            r - l - 5,
                        )
                if name:
                    p.region("display:" + name, hit, tip or label)

            d = self.draft
            trim = "#999aac"
            p.region("display:cancel", box, "Fermer sans modifier l’écran")
            p.box(*rect(-2, -2, 436, 436), BLACK)
            p.rounded(*rect(0, 0, 434, 434), trim, 10 * m)
            p.box(*rect(5, 52, 429, 429), BLACK)
            p.region("blank", rect(0, 0, 434, 434))
            txt(14, 26, f"Configure Display {self.v.screen.views.screen}", BLACK, 19, 195, "w", True)
            for name, l, r, label, tip in (
                ("defaults", 208, 265, "Default", "Remettre les réglages de départ"),
                ("reload", 265, 322, "Reload", "Relire les réglages de ce poste"),
                ("apply", 322, 381, "Apply", "Appliquer et enregistrer les préférences sur ce poste"),
                ("cancel", 381, 434, "×", "Fermer"),
            ):
                chosen = self.focus == name
                if chosen:
                    p.box(*rect(l + 1, 1, r - 1, 51), SELECT)
                p.line(*rect(l, 0, l, 52), color=BLACK)
                txt(
                    (l + r) / 2,
                    26,
                    label,
                    WHITE if chosen or name == "cancel" else BLACK,
                    33 if name == "cancel" else 13,
                    r - l - 4,
                    bold=name in ("apply", "cancel"),
                )
                p.region("display:" + name, rect(l, 0, r, 52), tip)
            button("title", 5, 52, 429, 102, "Show Title Bar", d.title)
            button("control", 5, 112, 107, 307, "Show\nControl\nBar", d.control)
            button("appearance", 117, 112, 319, 161, tip="Fond de la zone de travail")
            txt(122, 126, "Appearance", DIM, 14, 175, "w")
            if d.appearance:
                txt(215, 146, BACKGROUNDS[d.appearance][1], WHITE, 15, 125)
            p.box(*rect(288, 126, 313, 151), BACKGROUNDS[d.appearance][0], LINE)
            button("reset", 117, 161, 319, 211, "Reset Size")
            for i, (name, n) in enumerate((("width", d.width), ("height", d.height), ("scale", d.scale))):
                lo = 117 + 67 * i
                button(
                    name,
                    lo,
                    211,
                    lo + 67,
                    261,
                    on=i == 2,
                    tip={"width": "Largeur", "height": "Hauteur", "scale": "Échelle"}[name],
                )
                value = f"{n/100:g}x" if i == 2 else str(n) if n else f"<{self.optimum[i]}>"
                txt(lo + 4, 222, name.title(), SOFT, 14, 59, "w")
                txt(lo + 33, 246, value, YELLOW if i == 2 else WHITE, 16, 61)
            txt(310, 221, "▾", YELLOW, 13, 15)
            button("feedback", 117, 261, 319, 307, "Show Feedback", d.feedback)
            button("top", 329, 112, 429, 166, tip="Afficher les vues en haut ou à droite")
            p.icon("▶" if d.top else "▲", x + 377 * m, y + 138 * m, 16 * m, SOFT)
            for i in range(3):
                if d.top:
                    p.line(*rect(359, 141 + 4 * i, 373, 141 + 4 * i), color=SOFT, w=1.7 * m)
                else:
                    p.line(*rect(381 + 4 * i, 141, 381 + 4 * i, 151), color=SOFT, w=1.7 * m)
            button("views", 329, 166, 429, 237, "Show\nView\nBar", d.views, sz=16)
            button("columns-", 329, 237, 362, 272, "−", tip="Réduire le nombre de rangées ou de colonnes")
            button("columns", 362, 237, 396, 272, str(d.columns), tip="Rangées" if d.top else "Colonnes")
            button("columns+", 396, 237, 429, 272, "+", tip="Ajouter une rangée ou une colonne")
            button(
                "screens",
                329,
                272,
                395,
                307,
                f"D{self.v.screen.views.screen} ▼",
                tip="Choisir un des sept écrans locaux",
                sz=14,
            )
            button("spaces", 395, 272, 429, 307, "↗", tip="Fenêtres et espaces de travail")
            button("command", 5, 317, 429, 367, "Show Command Line", d.command)
            button("encoders", 5, 377, 185, 429, "Show Encoder Bar", d.encoders, sz=15)
            button("screen_encoder", 185, 377, 319, 429, "Screen\nEncoder", d.screen_encoder, sz=15,
                   tip="Quatre réglages et navigation X/Y dans la feuille, ou cinq roues de réglage")
            button("wing", 329, 377, 429, 429, tip="Wing ID · banque de quinze exécuteurs de F5")
            txt(335, 389, "WingID", SOFT, 14, 77, "w")
            txt(420, 388, "▾", SOFT, 13, 15)
            txt(379, 415, "Wing" + str(d.wing), WHITE, 16, 94)
            if self.error and not self.popup:
                p.box(*rect(5, 52, 429, 102), "#53292e")
                txt(217, 77, self.error, WHITE, 14, 414)
                p.region("display:ack", rect(5, 52, 429, 102), self.error)
            if self.popup:
                x -= 117 * m
                y -= 70 * m
                p.region("display:cancel", box, "Retour")
                p.bevel(*rect(160, 91, 508, 484), BLACK, 7, trim)
                p.region("blank", rect(160, 91, 508, 484))
                field = self.popup
                p.box(*rect(162, 93, 506, 141), trim)
                txt(178, 117, "Wing ID" if field == "wing" else field.title(), BLACK, 18, 230, "w", True)
                txt(480, 116, "×", WHITE, 28, 44, bold=True)
                p.region("display:cancel", rect(455, 92, 507, 141), "Fermer")
                if field in MINIMUM:
                    txt(330, 166, self.digits or "–", YELLOW, 20, 285)
                    lo, hi = MINIMUM[field], MAXIMUM[field]
                    txt(334, 194, self.error or f"{lo} – {hi}", RED if self.error else SOFT, 13, 324)
                    for i, key in enumerate(
                        (
                            "7",
                            "8",
                            "9",
                            "4",
                            "5",
                            "6",
                            "1",
                            "2",
                            "3",
                            "back",
                            "0",
                            "clear",
                            "auto",
                            "cancel",
                            "enter",
                        )
                    ):
                        row, col = divmod(i, 3)
                        l, u = 166 + 112 * col, 211 + 53 * row
                        label = {
                            "back": "⌫",
                            "clear": "Clear",
                            "auto": ("Wing1" if field == "wing" else "Auto"),
                            "cancel": "Cancel",
                            "enter": "Please",
                        }.get(key, key)
                        button(
                            key,
                            l,
                            u,
                            l + 111,
                            u + 53,
                            label,
                            key == "enter",
                            bg=BAR if key.isdecimal() else KEY,
                        )
                elif field == "scale":
                    for i, number in enumerate(SCALES):
                        l, u = 166 + (i % 3) * 112, 147 + (i // 3) * 110
                        button(
                            "scale." + str(number),
                            l,
                            u,
                            l + 111,
                            u + 109,
                            str(number) + "%",
                            number == d.scale,
                        )
                else:
                    for i, (color, name) in enumerate(BACKGROUNDS):
                        u = 147 + i * 66
                        button("appearance." + str(i), 166, u, 502, u + 65, name, i == d.appearance)
                        p.box(*rect(175, u + 5, 231, u + 60), color, LINE)
        finally:
            p.scale = natural
