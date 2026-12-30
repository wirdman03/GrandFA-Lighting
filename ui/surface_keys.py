"""Command Section. Keys in the command line and pointer gestures share a single route."""

import sys
import time

if __package__:
    from .surface_paint import BLACK, WHITE, YELLOW, SOFT, KEY, RED, LINE, DIM, CYAN, SELECT
    from .wing_guard import KeyReleases
    from .surface_individual import individual_key
else:
    from surface_paint import BLACK, WHITE, YELLOW, SOFT, KEY, RED, LINE, DIM, CYAN, SELECT
    from wing_guard import KeyReleases
    from surface_individual import individual_key

LILAC = "#b5acf0"
# Labels and actions are distinct. "Clear" is never sent through the raw console.
SHORTCUTS = {
    "Set": "N",
    "Previous": "Left",
    "Next": "Right",
    "Up": "Up",
    "Down": "Down",
    "SelFix": "Ctrl+Alt+F",
    "Highlt": "H",
    "Solo": "Ctrl+Alt+S",
    "Freeze": "Alt+F",
    "Prvw": "Ctrl+Alt+P",
    "Blind": "B",
    "Xkeys": "Comma",
    "Page+": "PageUp",
    "Page-": "PageDown",
    "List": "L",
    "Pause": "Ctrl+P",
    "Go-": "Ctrl+Alt+G",
    "Go+": "Ctrl+G",
    "<<<": "[",
    ">>>": "]",
    "On": "Ctrl+O",
    "Off": "O",
    "Move": "Ctrl+M",
    "Copy": "Ctrl+C",
    "Delete": "Ctrl+D",
    "Align": "Ctrl+A",
    "Stomp": "Alt+T",
    "Help": "Ctrl+Alt+H",
    "Select": "Ctrl+S",
    "Goto": "Alt+G",
    "Fixture": "F",
    "Channel": "C",
    "Group": "G",
    "Preset": "P",
    "Sequence": "Alt+S",
    "Cue": "Alt+C",
    "Edit": "E",
    "Assign": "Alt+A",
    "Time": "Ctrl+T",
    "Update": "U",
    "Store": "S",
    "+": "Equal",
    "Thru": "T",
    "-": "Minus",
    ".": "Period",
    "If": "I",
    "At": "A",
    "/": "Slash",
    "Please": "Enter",
    "Oops": "Ctrl+Z",
    "Esc": "Esc",
    "Clear": "Delete",
    "Full": "Ctrl+F",
    "Menu": "F2",
    "ShCuts": "F10",
    "⌫": "Backspace",
    **{str(i): str(i) for i in range(10)},
    **{str(291 + i): f"F{i+1}" for i in range(8)},
}
KEYS = {key.lower(): label for label, key in SHORTCUTS.items()}
KEYS.update({"kp_" + str(i): str(i) for i in range(10)})
KEYS.update(
    {
        "kp_add": "+",
        "kp_subtract": "-",
        "kp_decimal": ".",
        "kp_divide": "/",
        "plus": "+",
        "return": "Please",
        "kp_enter": "Please",
        "escape": "Esc",
        "prior": "Page+",
        "next": "Page-",
        "bracketleft": "<<<",
        "bracketright": ">>>",
    }
)
COMPACT = {
    "Previous": "Prev", "Previous Step": "Prev\nStep", "Sequence": "Seq",
    "Deactivate": "Deact.", "Integrate": "Int.", "Timecode": "TC",
    "Executor": "Exec", "Transition": "Trans", "Programmer": "Prog",
    "Feature Group": "Feat.\nGroup", "Fixture Type": "Fix.\nType",
    "Lowlight": "Low", "Channel": "Chan", "Highlight": "High",
}

# Only these tokens can be inserted. Controls that have no equivalent remain inert.
LITERAL = frozenset("Fixture Group Preset Sequence Cue Store + - Thru . At Full Off Goto".split()) | set(
    "0123456789"
)
PANELS = {
    "Highlt": ("overrides", "Repérage et maintiens"),
    "Edit": ("cues", "Éditer les cues"),
    "Update": ("cues", "Mettre à jour des cues"),
    "Copy": ("cues", "Copie dans la feuille des cues"),
    "Assign": ("wing", "Attribution des exécuteurs"),
    "Time": ("parts", "Temps par attribut"),
    "Learn": ("tempo", "Tempo"),
    "Channel": ("dmx_wall", "Feuille DMX"),
    "Prvw": ("scene", "Visualiseur 3D"),
    "Xkeys": ("action_editor", "Macros"),
    "List": ("wing", "Exécuteurs"),
}
TIPS = {
    "Previous": "Rang précédent",
    "Next": "Rang suivant",
    "Set": "Sélection complète ou dernier rang",
    "Go+": "Cue suivante de la séquence sélectionnée",
    "Go-": "Cue précédente de la séquence sélectionnée",
    "Pause": "Pause ou reprise de la séquence sélectionnée",
    "Blind": "Changer le programmeur actif",
    "Align": "Mode suivant · maintenir pour désactiver Align",
    "Align Transition": "Courbe suivante · maintenir pour revenir à Linear",
    "Delete": "Retirer un bouton de vue de cet écran · confirmation obligatoire",
    "Clear": "Effacer par étapes · maintenir pour tout effacer",
    "Page+": "Page d’exécuteurs suivante",
    "Page-": "Page d’exécuteurs précédente",
    "Oops": "Annuler la dernière édition",
    "Please": "Exécuter la ligne de commande",
    "Esc": "Fermer ou effacer",
    "Select": "Sélectionner une séquence",
    "Help": "Aide du pupitre",
    "Menu": "Menu",
    "⌫": "Dernier caractère",
    "/": "Option de remplacement pour Store Preset",
    "ShCuts": "Raccourcis clavier",
    "Lanterne": "Ligne de commande",
    "On": "Reprendre la séquence en pause",
    "<<<": "Préparer le saut sans fondu vers la cue précédente · valider par Please",
    ">>>": "Préparer le saut sans fondu vers la cue suivante · valider par Please",
}
ALT_KEYS = {
    "Align": "Align Transition",
    "Previous": "Previous Step",
    "Next": "Next Step",
    "Set": "Step Toggle",
    "Highlt": "Lowlight",
    "Off": "Deactivate",
    "Copy": "Cut",
    "Stomp": "Transition",
    "Fixture": "Fixture Type",
    "Group": "Tag",
    "Preset": "Feature Group",
    "Cue": "Programmer",
    "Edit": "Edit Recipe",
    "Assign": "Set",
    "Time": "Time",
    "Update": "Cook",
    "Store": "Record",
    "8": "Up",
    "4": "Left",
    "5": "Enter",
    "6": "Right",
    "2": "Down",
    "If": "Default",
    "Thru": "Hold",
    "At": "Integrate",
    "+": "Next",
    "-": "Previous",
    **{
        str(291 + i): x
        for i, x in enumerate(("Clone", "", "Grid", "Layout", "Step", "Timecode", "View", "DMX"))
    },
    **{str(191 + i): x for i, x in enumerate(("", "", "", "", "Phaser", "Macro", "Page", "Executor"))},
}
PANELS.update(
    {
        "Fixture Type": ("gdtf", "Types de projecteur"),
        "Programmer": ("programmer", "Programmeur"),
        "Edit Recipe": ("recipes", "Éditer les recettes"),
        "Cook": ("recipes", "Calcul des recettes"),
        "Grid": ("gridview", "Grille de sélection"),
        "Layout": ("layouts", "Disposition des appareils"),
        "Timecode": ("timeline", "Feuille de temps"),
        "DMX": ("dmx_wall", "Feuille DMX"),
        "Macro": ("action_editor", "Atelier de macros"),
        "Page": ("wing", "Pages des exécuteurs"),
        "Executor": ("wing", "Exécuteurs"),
        "Transition": ("pattern", "Courbes de transition"),
    }
)
TIPS.update(
    {
        "Previous Step": "Pas précédent du brouillon",
        "Next Step": "Pas suivant du brouillon",
        "Step": "Éditeur de pas",
        "Phaser": "Éditeur de phasers",
        "View": "Fenêtres de la vue",
        "Enter": "Valider la commande",
        "Lanterne": "Faire glisser pour verrouiller les fonctions secondaires",
    }
)
ACTIONS = set(TIPS) | LITERAL | set(PANELS)
DIRECT = {
    "Go+": "cue:go",
    "Go-": "cue:back",
    "Blind": "bar:blind",
    "Help": "rail:Help",
    "Menu": "rail:Menu",
    "Lanterne": "history:focus",
}


def symbol(event, platform=sys.platform):
    name = event.keysym.lower()
    mask = int(event.state)
    # Command is Mod1 in Aqua. Leave host commands and system modifiers alone.
    if mask & (0x08 if platform == "darwin" else 0x40):
        return ""
    alt = bool(mask & (0x10 if platform == "darwin" else 0x20008))
    ctrl = bool(mask & 4)
    if mask & 1 and name not in ("plus", "equal", "minus", "period") and not name.isdigit():
        return ""
    return ("ctrl+" if ctrl else "") + ("alt+" if alt else "") + name


def _touch_in_progress(v):
    return (v.focused or v.calc.drag or v.color.drag
            or getattr(getattr(v, "preset_console", None), "drag", None)
            or v.masters.drag or v.play.moving() or v.screen.gesture)


class CommandSection:
    def __init__(self, v):
        self.v = v
        self.enabled = False
        self.held = {}
        self.flash = {}
        # Focus can move (or a display can close) between two repeats.
        # Only interrupted keys are shared, never their playback contacts.
        main = v.displays.main
        self.blocked = {} if main is v else main.section.blocked
        self.align_press = None
        self.latched = False
        self.touch = self.scroll = None
        self.amount = 0
        self.releases = KeyReleases(v.frame, self.up)
        for widget in (v.entry, v.canvas):
            widget.bind("<KeyPress>", self.down)
            widget.bind("<KeyRelease>", self.releases.up)

    def cancel(self, lost=False):
        self.align_press = None
        self.touch = None
        if self.scroll is not None:
            self.v.root.after_cancel(self.scroll)
        self.scroll = None
        self.amount = 0
        if lost:
            self.latched = False
            for key in self.held:
                self.blocked.setdefault(key, False)
            self.held.clear()
            self.flash.clear()

    def flash_key(self, contact):
        return next((key for key, held in self.flash.items() if held is contact), None)

    def interrupted(self, contact):
        # A real key-up has already taken its own contact out of flash.
        key = self.flash_key(contact)
        if key is not None:
            del self.flash[key]
            self.held.pop(key, None)
            self.blocked.setdefault(key, False)

    def start(self, key, x, y):
        if key == "key:Lanterne":
            self.touch = (x, y)

    def finish(self, x, y):
        touch, self.touch = self.touch, None
        if not touch:
            return False
        v = self.v
        if (
            not v.active
            or not v.keys
            or v.modal
            or not v.focused
            or v.focused[0] != "key:Lanterne"
            or not 0 <= x < v.canvas.winfo_width()
            or not 0 <= y < v.canvas.winfo_height()
        ):
            v.focused = None
            return True
        moved = (x - touch[0]) ** 2 + (y - touch[1]) ** 2 >= (12 * v.paint.scale) ** 2
        if moved or self.latched:
            self.latched = moved and not self.latched
            v.focused = None
            v.request()
            return True
        return False

    def wheel(self, event, up):
        v = self.v
        if not v.live or not v.data.selected or v.entry.get().strip() or v.relative:
            v.reject("Molette · sélectionne des appareils, avec ligne vide et Absolute.")
            return
        ref = (v.process, v.context(), v.data.revision, v.data.blind, v.data.first, v.data.selected)
        if self.scroll is None:
            self.scroll = v.root.after(52, lambda: self._adjust(ref))
        amount = 65 if getattr(event, "state", 0) & 1 else 655
        self.amount = max(-65535, min(65535, self.amount + (amount if up else -amount)))
        v.tip = f"Dimmer    {self.amount*100/65535:+.1f}%"
        v.request()

    def _adjust(self, ref):
        self.scroll = None
        delta, self.amount = self.amount, 0
        v = self.v
        v.tip = ""
        if (
            delta
            and v.active
            and v.live
            and v.keys
            and not v.relative
            and not v.modal
            and not v.focused
            and not v.entry.get().strip()
            and ref == (v.process, v.context(), v.data.revision, v.data.blind, v.data.first, v.data.selected)
        ):
            v.send(f"PROGEDIT {ref[2]} DIRECT SET DIM BY {delta}")
        v.request()

    def reset(self):
        self.cancel(True)
        self.enabled = False

    def align_state(self):
        v = self.v
        if (not self.enabled or not v.active or not v.live or v.modal or v.guard.active
                or v.focused or v.screen.editing or v.desk.closing or v.desk.lost):
            return None
        return (v.process, v.data.revision, v.screen.views.screen, v.keys,
                self.latched, v.align.state(), v.timing.layer)

    def up(self, event):
        key = event.keysym.lower()
        self.blocked.pop(key, None)
        if self.align_press and self.align_press[0] == key:
            _, started, state = self.align_press
            self.align_press = None
            if state is not None and state == self.align_state():
                self.v.align.control(transition=self.latched,reset=time.monotonic()-started>=0.55)
        contact = self.flash.pop(key, None)
        if contact is not None and self.v.play.contact is contact:
            self.v.play.release_contact()
        if self.held.pop(key, None) is not None:
            self.v.request()

    def framework(self, key, code):
        v = self.v
        if code in v.guard.KEYS:
            self.held[key] = "Desk Lock"
            v.guard.toggle()
            return True
        if v.guard.active:
            return True
        if code in ("f2", "f12", "f3", "f4", "f5", "f7", "f8", "f1"):
            if self.enabled and (v.keys or v.screen.uses("macro")) and key != "f12":
                return False
            self.held[key] = code
            if _touch_in_progress(v):
                return True
            v.blur()
            if code in ("f2", "f12"):
                v.menu()
            elif code == "f3":
                v.keyboard()
            elif code == "f5":
                v.action("rail:Playbacks")
            elif code == "f8":
                v.action("rail:Encoders")
            elif code == "f1":
                v.action("rail:Filter")
            else:
                v.action("rail:Mix" if code == "f4" else "rail:Custom")
            v.request()
            return True
        # The compact pads on Preset do not turn on playback hotkeys.
        if self.enabled and (v.keys or v.screen.uses("playbacks")) and key in {f"f{i}" for i in range(1, 9)}:
            mode = {"ctrl+": "go", "alt+": "flash", "ctrl+alt+": "off"}.get(code.removesuffix(key))
            if mode:
                self.held[key] = mode
                if _touch_in_progress(v):
                    return True
                if v.play.editor.marking:
                    return True
                if not v.play.allowed():
                    v.reject("Exécuteurs en attente de confirmation.")
                    return True
                slot = str(v.play.bank.first_slot + int(key[1:]) - 1)
                if mode == "flash":
                    v.play.press("flash:" + slot, 0, 0)
                    if v.play.contact is not None:
                        self.flash[key] = v.play.contact
                else:
                    v.play.action("exec:" + mode + ":" + slot)
                return True
        return False

    def down(self, event):
        v = self.v
        if not v.active or v.desk.closing:
            return
        self.releases.press(event)
        key = event.keysym.lower()
        if key in self.blocked:
            # An X11 release/press pair may straddle two displays.
            for view in v.displays.all():
                if view is not v and key in view.section.releases.waiting:
                    view.section.releases.press(event)
            if key in self.blocked:
                if not self.blocked[key]:
                    self.blocked[key] = True
                    v.reject(f"Relâcher {key.upper()} puis appuyer à nouveau.")
                return "break"
        if key in self.held:
            return "break"
        code = symbol(event)
        if v.guard.active:
            self.framework(key, code)
            return "break"
        if v.modal=="timecontrol":
            return v.times.down(event,code)
        if v.modal=="fast":
            return v.fast.down(event)
        if v.modal=="recent":
            if code in v.guard.KEYS or key in ("escape","f12"):
                v.recent.close()
                if key!="escape":
                    self.framework(key,code)
            self.held[key]="recent"
            return "break"
        if v.modal == "typing":
            if code in v.guard.KEYS:
                v.typing.close()
                self.framework(key,code)
                return "break"
            return v.typing.down(event)
        if v.modal in ("creategroups", "createpresets") and key != "f12":
            self.held[key] = "creator"
            if key == "f2":
                v.close_creator()
                v.menu()
                return "break"
            return getattr(v, v.modal).key(event) or v.escape()
        if v.modal == "quickey":
            self.held[key] = "quickey"
            return v.quickeys.key(event)
        if v.modal == "poolcase":
            self.held[key] = "poolcase"
            return v.cases.key(event)
        if v.modal == "phasepreset":
            self.held[key] = "phasepreset"
            return v.phase.preset.key(event)
        if v.modal == "windows":
            self.held[key] = "windows"
            return v.windows.key(event)
        if v.modal == "fixture_settings":
            self.held[key] = "fixture_settings"
            return v.sheet_settings.key(event)
        if v.modal == "display":
            self.held[key] = "display"
            return v.display.key(event)
        if v.modal == "assign":
            self.held[key] = "assign"
            return v.play.editor.key(event)
        if v.modal == "operator":
            self.held[key] = "operator"
            return v.operator.key(event)
        if v.modal == "timing":
            self.held[key] = "timing"
            if key=="f12":
                v.timing.cancel()
                self.framework(key, code)
                return "break"
            return v.timing.key(event)
        if v.modal == "calc":
            if key in ("return", "kp_enter", "escape"):
                self.held[key] = "calc"
            return v.calc.type_key(event)
        if v.modal == "clock":
            self.held[key] = "clock"
            return v.audition.key(event)
        if v.modal == "filter":
            if key in ("return", "kp_enter", "escape", "t", "n", "i", "a", "c", "p", "space"):
                self.held[key] = "filter"
            return v.at_filter.key(event)
        if v.modal == "patch" and key not in ("escape", "f12") and v.patch.keyboard(event.keysym):
            self.held[key] = "patch"
            return "break"
        if v.modal == "menu" and key not in ("f2", "f12"):
            if code:
                self.held[key] = "menu"
                return v.main_menu.key(key)
            return "break"
        if v.modal:
            if key in ("escape", "f12") or key == "f2" and v.modal in ("menu", "help"):
                self.held[key] = "Esc"
                v.escape()
            return "break"
        token = KEYS.get(code)
        numbers = v.cues.renumber
        if (key != "f12" and not v.keys and v.cues._visible()
                and (numbers.entry or numbers.selection and self.enabled and code == "e" and not v.cues.menu)):
            self.held[key] = "Renumber"
            numbers.key(code)
            return "break"
        if v.cues.form and v.cues._visible() and not v.keys:
            token = {
                "return": f"apply:{v.cues.form.serial}",
                "kp_enter": f"apply:{v.cues.form.serial}",
                "backspace": "erase",
                "delete": "clear",
                "escape": "close",
            }.get(code, token)
            if v.cues.form.field != "tracking":
                if code in ("period", "comma", "kp_decimal", "kp_separator"):
                    token = "."
                elif code in ("left", "right", "home", "end"):
                    token = code
                elif code in ("j", "d", "h", "m", "i", "n", "s"):
                    token = "unit:" + ("j" if code == "d" else code)
                elif code.startswith("kp_") and len(code) == 4 and code[3] in "0123456789":
                    token = code[3]
            if token and (
                token in ("close", "erase", "clear", ".", "left", "right", "home", "end")
                or token.startswith("unit:")
                or token.isdecimal()
                and len(token) == 1
                or token.startswith("apply:")
            ):
                self.held[key] = token
                v.cues.action("seqsheet:" + token)
            return "break"
        if self.framework(key, code):
            return "break"
        if self.enabled and not v.screen.editing:
            token = v.operator.keys.get(code)
        if token in ("ShCuts", "Menu", "Esc", "Please"):
            pass
        elif not self.enabled or v.screen.editing:
            if event.widget is v.entry and code in ("up", "down"):
                return v.recall(-1 if code == "up" else 1)
            return
        elif code == "ctrl+l":
            return
        elif token is None:
            # Suppress ordinary text input while ShCuts has the keyboard.
            return "break" if code and code != "tab" else None
        self.held[key] = token
        if _touch_in_progress(v):
            if token == "Esc":
                v.escape()
            return "break"
        if token == "Align":
            self.align_press = (key, time.monotonic(), self.align_state())
        else:
            self.align_press = None
            self.action(token)
        return "break"

    def action(self, token):
        v = self.v
        if token in ("Align", "Align Transition"):
            v.align.control(transition=token=="Align Transition")
        elif token in ("Previous Step", "Next Step", "Phaser", "Step"):
            if v.recall_panel("phaser") and v.screen.uses("phaser") and not v.keys:
                if token in ("Previous Step", "Next Step"):
                    v.phase.action("phase:" + ("prev" if token == "Previous Step" else "next"))
            elif not v.keys:
                v.desk.open_pattern()
        elif token == "Macro":
            v.action("bar:macros")
        elif token == "View":
            if v.entry.get().strip().lower() in ("store", "delete", "call", "go+"):
                v.insert("View")
            else:
                v.action("view:views")
        elif token == "Enter":
            v.execute()
        elif is_xkey(token):
            shortcut = v.macros.shortcut(int(token))
            if shortcut.enabled:
                v.macros.action(shortcut.key)
            elif not v.keys and not v.screen.uses("macro"):
                v.keyboard()
            else:
                v.reject(shortcut.tip)
        elif token == "ShCuts":
            self.enabled = not self.enabled
            v.entry.focus_set()
        elif token == "Esc":
            v.escape()
        elif token == "Please":
            v.execute()
        elif token == "⌫":
            v.entry.delete(max(0, len(v.entry.get()) - 1), "end")
        elif token == "Oops":
            v.send("UNDO")
        elif token == "Delete":
            v.windows.arm_delete()
        elif token == "Clear":
            v.clear()
        elif token in ("Previous", "Next", "Set"):
            if v.live:
                v.send(individual_key(token, v.data.revision))
            else:
                v.reject("Attendre la lecture de la sélection.")
        elif token == "Assign":
            v.play.editor.arm()
        elif token in DIRECT:
            v.action(DIRECT[token])
        elif token in PANELS:
            getattr(v.desk, "open_" + PANELS[token][0])()
        elif token == "/":
            v.insert("/Overwrite")
        elif token == "Select":
            v.insert("Select Sequence")
        elif token in ("Pause", "On"):
            if v.live:
                v.send(f"HOLDSEQ {v.sequence} " + ("TOGGLE" if token == "Pause" else "OFF"))
            else:
                v.reject("Séquence en attente de lecture.")
        elif token in ("Page-", "Page+"):
            v.play.action("exec:page:" + ("1" if token == "Page+" else "-1"))
        elif token in LITERAL or token in (">>>","<<<"):
            v.insert(token)
        else:
            v.reject(token + " indisponible sur ce pupitre.")
        v.request()

    def draw(self, p, box):
        v = self.v
        a, t, c, d = box
        s = p.scale
        p.box(*box, BLACK, LINE)
        p.region("blank", box)
        header = max(25, round(36 * s))
        lit = self.latched or self.enabled
        back = "#9998a9" if lit else "#36363d"
        ink = BLACK if lit else WHITE
        p.box(a + 1, t + 1, c - 1, t + header, back)
        p.icon("kbd", a + 19 * s, t + header / 2, 22 * s, ink)
        p.txt(a + 39 * s, t + header / 2, "Command Section", ink, 15, "w", True)
        if self.latched:
            p.icon("logo", a + 223 * s, t + header / 2, 20 * s, YELLOW)
        p.icon("display", c - 59 * s, t + header / 2, 18 * s, ink)
        p.region("rail:Displays", (c - 78 * s, t, c - 42 * s, t + header), "Écrans et espaces")
        p.button(
            (c - 42 * s, t, c, t + header),
            "rail:Keys",
            "×",
            size=20,
            fg=WHITE,
            bg="#575764" if lit else "#33333a",
        )
        t += header
        sx = (c - a) / 1436
        sy = (d - t) / 536

        def coords(x, y, w, h):
            return (a + x * sx, t + y * sy, a + (x + w) * sx, t + (y + h) * sy)

        def cap(x, y, w, h, token, led=False):
            rect = coords(x, y, w, h)
            l, b, r, z = rect
            mid = (l + r) / 2
            if self.latched:
                token = ALT_KEYS.get(token, token)
            if not token:
                p.bevel(l + 1, b + 1, r - 1, z - 1, "#121215", 3)
                p.region("blank", rect)
                return
            if is_xkey(token):
                shortcut = v.macros.shortcut(int(token))
                high = token in self.held.values() or bool(
                    shortcut.key and v.focused and v.focused[0] == shortcut.key
                )
                p.bevel(
                    l + 1,
                    b + 1,
                    r - 1,
                    z - 1,
                    SELECT if high or shortcut.selected else KEY if shortcut.caption else "#18181d",
                    3,
                )
                p.txt(
                    l + 5 * s,
                    b + 9 * s,
                    token,
                    WHITE if shortcut.caption else DIM,
                    11,
                    "w",
                    width=r - l - 8 * s,
                )
                if self.enabled and token in SHORTCUTS:
                    p.txt(r - 5 * s, b + 9 * s, SHORTCUTS[token], LILAC, 11, "e")
                if shortcut.caption:
                    caption = shortcut.caption
                    if caption == f"Macro {shortcut.number}" and p.face(12).measure(caption) > r-l-4:
                        caption = f"M{shortcut.number}"
                    p.txt(
                        mid,
                        b + (z - b) * 0.68,
                        caption,
                        YELLOW if shortcut.selected else WHITE,
                        12,
                        width=r - l - 4,
                    )
                p.region(shortcut.key if shortcut.enabled else "blank", rect, shortcut.tip)
                return
            available = token in ACTIONS
            high = token in self.held.values() or v.focused and v.focused[0] == "key:" + token
            on = (token == "Blind" and v.data and (v.data.blind or getattr(v.data, "muted", False))
                  or token == "Lanterne" and self.latched)
            if token=="Align":
                on=bool(v.align.mode)
            elif token=="Align Transition":
                on=v.align.curve!="Linear"
            title = PANELS[token][1] if token in PANELS else TIPS.get(token, token)
            hint = v.operator.hints.get(token, "") if self.enabled else ""
            p.bevel(l + 1, b + 1, r - 1, z - 1, SELECT if high or on else KEY if available else "#19191f", 3)
            if led:
                p.circle(r - 6 * s, b + 6 * s, 2.4 * s, YELLOW if on else BLACK, LINE)
            ytitle = (b + z) / 2
            if hint and z - b >= 28 * s and len(token) < 10:
                ytitle -= 6 * s
                p.txt(mid, (b + z) / 2 + 8 * s, hint, LILAC if available else DIM, 11, width=r - l - 5)
            if token == "Lanterne":
                p.icon("logo", mid, ytitle, 20 * s, YELLOW if on else WHITE)
            else:
                value = token.replace(" ", "\n") if len(token) > 8 and " " in token else token
                if token == "Align":
                    value="Align "+v.align.label if v.align.mode else "Align"
                if token == "Align Transition":
                    value="Align\n"+v.align.curve
                size = 11 if len(token) > 7 else 13 if len(token) > 4 else 14
                if token in COMPACT and any(p.face(size).measure(line)>r-l-4 for line in value.splitlines()):
                    value = COMPACT[token]
                p.txt(
                    mid,
                    ytitle,
                    value,
                    YELLOW if on else WHITE if available else DIM,
                    size,
                    width=r - l - 4,
                )
            p.region(
                "key:" + token if available else "blank",
                rect,
                title if available else token + " · indisponible",
            )

        for i, line in enumerate((("Previous", "Next"), ("Set", "Up"), ("SelFix", "Down"))):
            for j, label in enumerate(line):
                cap(2 + j * 69, 2 + i * 41, 69, 41, label)
        for i, label in enumerate(("Highlt", "Solo", "Freeze", "Prvw", "Blind")):
            cap(2, 137 + i * 37, 75, 37, label, True)
        for i, label in enumerate(("Xkeys", "Page+", "Page-", "List")):
            cap(2, 331 + i * 40, 75, 40, label)
        for i in range(8):
            x = 92 + i * 73
            cx, cy = a + (x + 36.5) * sx, t + 341 * sy
            rad = min(28 * sx, 28 * sy)
            p.circle(cx, cy, rad, "#1a1a1f", "#383842")
            p.circle(cx, cy, rad * 0.74, "#2b2b33", "#303038")
            p.line(cx, cy - rad * 0.7, cx, cy - rad * 0.96, color="#676773")
            cap(x, 378, 73, 51, str(291 + i))
            cap(x, 430, 73, 51, str(191 + i))
        for i, label in enumerate(("Pause", "Go-", "Go+", "Lanterne", "Learn", "<<<", ">>>")):
            cap(2 + 92 * i + (30 if i >= 3 else 0), 495, 92, 41, label)
        for i, line in enumerate(
            (("On", "Off"), ("Move", "Copy"), ("Delete", "Align"), ("Stomp", "Help"), ("Select", "Goto"))
        ):
            for j, label in enumerate(line):
                cap(701 + j * 78, 111 + i * 41, 78, 41, label)
        for i, line in enumerate(
            (
                ("Fixture", "Channel", "Group"),
                ("Preset", "Sequence", "Cue"),
                ("Edit", "Assign", "Time"),
                ("Update", "Store"),
            )
        ):
            for j, label in enumerate(line):
                cap(701 + j * 93, 331 + i * 54, 167 if label == "Store" else 75, 43, label)
        for i, line in enumerate(
            (
                ("7", "8", "9", "+"),
                ("4", "5", "6", "Thru"),
                ("1", "2", "3", "-"),
                ("0", ".", "If", "At"),
                ("Lanterne", "/", "Please"),
            )
        ):
            for j, label in enumerate(line):
                cap(985 + j * 66, 331 + i * 41, 132 if label == "Please" else 66, 41, label)
        for i, label in enumerate(("Oops", None, None, "Esc", "Clear")):
            if label:
                cap(1266, 331 + i * 41, 76, 41, label)
        cap(1356, 495, 77, 41, "Full")
        cap(1356, 111, 77, 41, "Menu")
        wheel = coords(1367, 336, 55, 141)
        l, b, r, z = wheel
        p.bevel(l, b, r, z, "#1d1d22", 4)
        for i in range(29):
            yy = b + (z - b) * (i + 1) / 30
            p.line(l + 5, yy, r - 5, yy, color="#484850" if 7 < i < 21 else KEY)
        p.region("edit:DIM", wheel, "Dimmer · molette, clic ou glissé")
        master = v.data.master if v.data else None
        cx, cy = a + 1394 * sx, t + 43 * sy
        rad = min(34 * sx, 34 * sy)
        p.circle(cx, cy, rad, "#272730", LINE)
        p.arc(cx, cy, rad, 225, -270 * master / 65535 if master else 0, CYAN, max(2, round(3 * s)))
        p.txt(cx, cy, "—" if master is None else f"{master*100/65535:.0f}%", CYAN, 13)
        p.txt(cx, cy + rad + 11 * s, "Grand Master", SOFT, 10, width=82 * sx)
        p.region("edit:MASTER", (cx - rad, cy - rad, cx + rad, cy + rad), "Grand Master")
        v.wheels["MASTER"] = (cx, cy, rad)


def is_xkey(token):
    return len(token) == 3 and token.isdecimal() and (291 <= int(token) <= 298 or 191 <= int(token) <= 198)
