"""Local canvas dialogs for adding windows and storing or recalling view buttons."""

from dataclasses import dataclass, replace

if __package__:
    from . import surface_arrange as layout
    from .surface_labels import translate as translate_label
    from .surface_multiview import MAX_DISPLAYS
    from .surface_views import KINDS, MAX_NAME, MAX_SLOTS, _name, BANK_TYPES, PICKER_MODES
    from .surface_paint import (
        BLACK,
        EMPTY,
        DARK,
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
        BLUE,
        CYAN,
        PURPLE,
    )
else:
    import surface_arrange as layout
    from surface_labels import translate as translate_label
    from surface_multiview import MAX_DISPLAYS
    from surface_views import KINDS, MAX_NAME, MAX_SLOTS, _name, BANK_TYPES, PICKER_MODES
    from surface_paint import (
        BLACK,
        EMPTY,
        DARK,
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
        BLUE,
        CYAN,
        PURPLE,
    )


SCREENS = tuple(range(1, MAX_DISPLAYS + 1))
POSITIONS = {5: (0, 0), 4: (2, 0), 3: (0, 1), 2: (1, 1), 1: (2, 1), 7: (0, 2), 6: (2, 2)}
TRIM = "#9b9cac"
TOUCH_ROWS = ("1234567890", "azertyuiop", "qsdfghjklm", "wxcvbn,.-'", "àâçéèêëîôù")
TOUCH_CHARS = "".join(TOUCH_ROWS)
ACCENTS = {
    "content": "#ffb607",
    "sequence": "#ffb607",
    "seq": "#ffb607",
    "phaser": PURPLE,
    "recipes": GREEN,
    "preset": CYAN,
    "banks": "#008080",
    **{k: "#004080" if n==0 else "#008080" for k,n in BANK_TYPES.items()},
    "group": BLUE,
    "color": RED,
    "quickeys": "#e7a94c",
    "preset_keys": "#008080",
}
ICONS = {
    "fixture": "lamp",
    "sequence": "grid",
    "dimmer": "lamp",
    "phaser": "wheel",
    "recipes": "tools",
    "stage": "cube",
    "layouts": "display",
    "layout": "display",
    "spread": "tools",
    "selection": "grid",
    "color": "wheel",
    "gridview": "tools",
    "playbacks": "wing",
    "xkeys": "sliders",
    "quickeys": "kbd",
    "preset_keys": "kbd",
    "history": "kbd",
    "dmx": "grid",
    "macro": "file",
    "viewpool": "eye",
    "help": "file",
    "preset": "sliders",
    "banks": "grid",
    "bank_color": "wheel",
    "bank_dimmer": "lamp",
    "seq": "grid",
    "group": "grid",
    "net_dmx": "network",
    "timeline": "clock",
    "swatches": "wheel",
    "patch": "lamp",
    "mapper": "display",
    "patchbay": "lamp",
    "timecode": "clock",
    "mapper_link": "display",
}
# The arrow on a native editor marks an independent window, which isn't stored in the grid.
EXTERNAL = {
    "layouts": "Layout Pads",
    "gridview": "Grid Tools",
    "mapper_link": "MadMapper OSC",
    "patchbay": "Patch Editor",
    "net_dmx": "Network DMX",
}
NAMES = {
    **EXTERNAL,
    "mapper": "MadMapper",
    "patch": "Patch",
    "swatches": "Color Presets",
    "recipes": "Recipes",
    "timeline": "Timecode Viewer",
    "stage": "3D Viewer",
    "phaser": "Phaser Editor",
    "color": "Color Picker",
    "dimmer": "Fixture Dimmer",
    "quickeys": "Quickeys",
    "preset_keys": "Preset Keys",
}
CATEGORIES = ("Common", "Data Pools", "Presets", "Pools", "Tools", "More", "All")
COLUMNS = (
    (
        ("fixture", "sequence", "content", "phaser", "recipes"),
        ("stage", "layout", "selection", "color", "spread"),
        ("playbacks", "xkeys"),
        ("history", "dmx"),
    ),
    (("group", "seq"), ("preset", "macro", "swatches"), ("viewpool", "quickeys"), ("layouts", "recipes")),
    (
        ("banks", "bank_dynamic", "bank_groups", "preset", "swatches"),
        ("bank_dimmer", "bank_position", "bank_gobo", "bank_color", "preset_keys"),
        ("bank_beam", "bank_focus", "bank_control", "bank_other", "bank_effects"),
        ("color", "phaser", "dimmer", "recipes", "fixture"),
    ),
    (("viewpool", "quickeys"), ("macro", "xkeys"), ("group", "seq"), ("preset",)),
    (
        ("selection", "gridview"),
        ("patch", "patchbay", "dmx"),
        ("timeline", "net_dmx"),
        ("mapper", "mapper_link", "history"),
    ),
    (("help", "history"), ("stage", "layouts"), ("playbacks", "xkeys"), ("mapper", "timeline")),
)


@dataclass(frozen=True)
class Question:
    op: str
    text: str
    number: int = 0
    destination: int | None = None


DELETE_BUTTON = "Delete ViewButton"


class Windows:
    def __init__(self, v):
        self.v = v
        self.screen = v.screen
        self.model = self.screen.views
        self.tab = 0
        self.delete_line = None
        self.reset()

    def reset(self):
        self.cancel_delete()
        self.delete_basis = self.refused_line = None
        self.dialog = object()
        self.drawn = None
        self.mode = ""
        self.basis = None
        self.error = ""
        self.ask = None
        self.focus = None
        self.controls = []
        self.retry = False
        self.options = {}
        self.slot = 0
        self.chosen = set()
        self.label = ""
        self.pool_target = self.book_target = None
        self.picker = self.picker_board = self.picker_id = None
        self.replace = False
        self.cursor = 0
        self.upper = False
        if getattr(self.v, "modal", None) == "windows":
            self.v.modal = None

    def _content(self):
        return (self.dialog, self.mode, self.ask, self.basis, self.retry, self.focus,
                self.tab, tuple(self.options.items()), self.slot, frozenset(self.chosen),
                self.label, self.replace, self.cursor, self.upper, self.pool_target, self.book_target,
                self.picker_id, self.picker, self.v.displays.all())

    def signature(self, key, area):
        """A local window action targets this dialog and this shared board, never a DMX page."""
        v = self.v
        if (not v.active or v.modal != "windows" or v.guard.active or v.desk.lost
                or v.desk.closing or v.process is not v.desk.proc
                or self.drawn != self._content() or key[4:] not in self.controls):
            return None
        # LocalViews returns a fresh snapshot on each read. Keep the shared
        # immutable object alive and compare its identity, even after an undo.
        board = v.displays.main.screen.views.stamp
        return key, area, v.process, self.drawn, self.model.screen, id(board), board

    def same_contact(self):
        pressed = self.v.focused
        return bool(pressed and (pressed[0] or "").startswith("win:")
                    and self.signature(pressed[0], pressed[1]) == pressed)

    def _open(self, mode):
        v = self.v
        if not v.active or v.guard.active or v.modal not in (None, "windows"):
            return False
        v.blur()
        self.reset()
        v.keys = False
        v.section.latched = False
        self.screen.target = None
        self.screen.alert = ""
        v.modal = "windows"
        self.mode = mode
        self.basis = self.model.stamp
        v.canvas.focus_set()
        v.request()
        return True

    def close(self):
        self.reset()
        self.v.blur()
        self.v.request()

    def back(self):
        if self.mode == "label" and not (self.pool_target or self.book_target):
            self.mode = "store"
            self.focus = None
            self.v.request()
        elif self.ask and self.mode:
            self.ask = None
            self.focus = None
            self.error = ""
            self.v.request()
        else:
            self.close()
        return "break"

    def picker_settings(self, ident, settings):
        """Edits are private to this modal until OK, even on detached screens."""
        if self._open("picker"):
            self.picker_id, self.picker = ident, settings
            self.picker_board = self.v.displays.main.screen.views.stamp

    def _picker_action(self, cmd):
        if self.picker_board is not self.v.displays.main.screen.views.stamp:
            self.close()
            self.v.reject("La disposition a changé. Rouvre les réglages de cette fenêtre.")
            return
        draft = self.picker
        if cmd == "ok":
            self.v.color.configure(self.picker_id, draft)
            self.close()
        elif cmd in ("picker", "titles"):
            self.mode = cmd
        elif cmd in ("constant", "linear", "show_mode", "show_constant", "show_space"):
            self.picker = replace(draft, **{cmd: not getattr(draft,cmd)})
        elif cmd == "default":
            self.picker = replace(draft, tabs=PICKER_MODES, show_mode=True, show_constant=True, show_space=True)
        elif cmd == "faders":
            kinds = ("RGB", "CMY", "HSV")
            self.picker = replace(draft, faders=kinds[(kinds.index(draft.faders)+1)%len(kinds)])
        else:
            action, _, name = cmd.partition(":")
            if name not in PICKER_MODES:
                return
            if action == "mode":
                self.picker = replace(draft, mode=name)
            elif action == "toggle":
                tabs = draft.tabs
                if name in tabs and len(tabs) == 1:
                    # Keep the last choice for when the operator restores Mode.
                    self.picker = replace(draft, show_mode=not draft.show_mode)
                else:
                    tabs = tuple(t for t in tabs if t != name) if name in tabs and draft.show_mode else (
                        tabs if name in tabs else (*tabs, name))
                    self.picker = replace(draft,tabs=tabs,show_mode=True)
            elif action in ("left","right") and name in draft.visible_tabs:
                tabs = list(draft.tabs)
                i = tabs.index(name)
                j = i + (1 if action=="right" else -1)
                if 0 <= j < len(tabs):
                    tabs[i],tabs[j] = tabs[j],tabs[i]
                    self.picker = replace(draft,tabs=tuple(tabs))

    def book_filter(self, book):
        # Cette recherche locale n'emprunte jamais la ligne de commande du spectacle.
        if self._open("label"):
            self.book_target = book
            self.label = book.query
            self.cursor = len(self.label)
            self.replace = True

    def name_pool(self, target, previous):
        v = self.v
        if not v.live or not self._open("label"):
            return
        self.pool_target = v.process, v.data.revision, target, previous
        self.label = previous
        self.cursor = len(previous)
        self.replace = True
        v.entry.delete(0,"end")

    def _save_pool_name(self):
        process, revision, target, previous = self.pool_target
        v = self.v
        if (not v.live or process is not v.process or v.data.revision != revision
                or v.guard.active or v.banks.busy()):
            self.close()
            v.reject("Le spectacle a changé. Relis la case avant de la renommer.")
            return
        if self.label == previous:
            self.close()
            return
        # Reuse the same parser as a typed Label. The engine rechecks the
        # revision and the exact bank before recording one undoable command.
        command = translate_label(f'Label {target} "{self.label}"')
        self.close()
        v.send(f"PARTEDIT {revision} {command}")

    def _question(self, op, text, number=0, destination=None):
        if self.v.modal == "windows" or self._open(""):
            self.dialog = object()
            self.ask = Question(op, text, number, destination)
            self.error = ""
            self.focus = "no"
            self.v.request()

    def outputs(self):
        self._open("output")

    def display(self):
        self._open("displays")

    def add(self, x, y, w=None, h=None):
        panes = self.model.panes
        editor = getattr(self.screen, "composer", None)
        if editor and editor.active:
            panes = tuple(p for p in editor.panes if p.id != editor.replace)
        if w is None and h is None:
            options = layout.windows(panes,x,y,fine=True)
        elif layout.free(panes, x, y, w, h):
            options = layout.drawn(panes,x,y,w,h,replace=bool(editor and editor.active and editor.replace))
        else:
            self.v.reject("Choisis un rectangle libre dans la grille.")
            return
        if self._open("add"):
            self.options = options
            self.rect = (x, y, w, h)
            if not options:
                self.error = "Zone trop petite. Agrandis-la ou libère des cases."

    def store(self, n, label="", screens=()):
        previous = self.model.slots.get(n)
        if self._open("store"):
            self.slot = n
            self.label = label or (previous.name if previous else f"View {n}")
            self.cursor = len(self.label)
            self.replace = True
            self.chosen = set(screens or (self.model.screen,))

    def _delete_owner(self):
        # The Entry is shared, the gesture belongs to one window only.
        return next((v.windows for v in self.v.displays.all() if v.windows.delete_line is not None), None)

    def delete_stamp(self):
        v = self.v
        if (not v.active or v.guard.active or v.desk.closing or v.desk.lost
                or v.process is not v.desk.proc or v.process is None):
            return None
        board = v.displays.main.screen.views.stamp
        return v.process, self.model.screen, id(board), board, v.displays.line_revision

    def delete_touch(self, key):
        if key == "win:yes":
            return self.delete_basis is not None
        if (key or "").startswith("slot:"):
            return self._delete_owner() is not None or self.v.entry.get().lower().split()[:1] == ["delete"]
        return key == "key:Delete"

    def arm_delete(self):
        v = self.v
        if v.modal or not (v.keys or v.section.enabled) or self.delete_stamp() is None:
            return
        if v.entry.get() or self.screen.target:
            self.refused_line = v.displays.line_revision if v.entry.get() else None
            v.reject("Delete ViewButton demande une ligne vide. Échap annule la saisie.")
            return
        owner = self._delete_owner()
        if owner:
            owner.cancel_delete()
        v.insert(DELETE_BUTTON)
        self.delete_line = self.delete_stamp()
        v.feedback = f"Écran {self.model.screen} · Touche le bouton de vue à retirer hors de F3. Échap annule."
        v.shade = YELLOW

    def escape_delete(self):
        owner = self._delete_owner()
        return owner is not None and owner.cancel_delete()

    def cancel_delete(self):
        if self.delete_line is None:
            return False
        v = self.v
        self.delete_line = None
        v.feedback = ""
        v.request()
        if v.entry.get() != DELETE_BUTTON:
            return False
        v.entry.delete(0, "end")
        return True

    def _delete_button(self, owner, n):
        v = self.v
        if owner and owner is not self:
            v.reject("Delete a été préparé dans une autre fenêtre. Reviens à cet écran.")
            return
        if v.keys:
            v.reject("Ferme la Command Section avant de choisir le bouton de vue.")
            return
        stamp = self.delete_stamp()
        valid = stamp is not None and (
            owner is None or self.delete_line == stamp and v.entry.get() == DELETE_BUTTON
        )
        self.cancel_delete()
        if not valid:
            v.reject("La ligne, l’écran ou les vues ont changé. Reprends Delete.")
            return
        targets = self.model.targets(n)
        if not targets:
            v.reject("Ce bouton de vue est vide.")
            return
        if targets != (self.model.screen,):
            v.reject("Delete est réservé à une vue enregistrée pour ce seul écran.")
            return
        if len(self.model.slots) == 1:
            v.reject("Garde au moins une vue mémorisée.")
            return
        if not owner:
            v.entry.delete(0, "end")
        name = self.model.slots[n].name
        self._question("delete", f"Retirer le bouton {n} de l’écran {self.model.screen} « {name} » ?", n)
        self.delete_basis = self.delete_stamp()

    def delete(self, n):
        if n not in self.model.slots:
            raise ValueError("Bouton de vue vide.")
        self._question("delete", f"Supprimer le bouton {n} « {self.model.slots[n].name} » ?", n)

    def defaults(self):
        self._question("reset", "Remettre les vues d’origine et effacer les sept brouillons de ce poste ?")

    def empty(self):
        if self.model.panes:
            self._question(
                "empty",
                f"Libérer les fenêtres de l’écran {self.model.screen} ? Les vues mémorisées restent disponibles.",
            )
        else:
            self._clear()

    def remove(self, n):
        self._question("remove", "Fermer cette fenêtre dans la disposition courante ?", n)

    def _clear(self):
        frames = getattr(self.screen, "frames", None)
        if frames and frames.enabled:
            frames.apply(())
        else:
            self.model.clear()
        self.screen.selected = self.screen.target = None
        self.screen.alert = ""
        self.close()

    def _recalled(self, n, destination=None):
        current = self.model.screen
        self.model.recall(n, destination)
        if self.v.displays.extra and self.model.screen != current:
            self.model.select_display(current)
        self.screen.finish(self.model.active)
        if self.v.displays.extra:
            # Observer chaque rappel effectif avant le prochain geste ou reçu.
            # Un aller-retour entre deux tours de Tk a la même grille finale.
            self.v.displays.refresh()

    def recall(self, n, destination=None):
        targets = self.model.targets(n)
        if len(targets) == 1 and destination is None and (self.v.number != 1 or self.v.displays.extra):
            destination = self.v.number
        if not targets:
            raise ValueError("Bouton de vue vide.")
        if len(targets) == 1 and destination is not None:
            targets = (destination,)
        changed = self.model.rearranged.intersection(targets)
        if changed:
            numbers = ", ".join(map(str, sorted(changed)))
            self._question(
                "recall",
                f"Rappeler la vue {n} et abandonner les modifications des écrans {numbers} ?",
                n,
                destination,
            )
        else:
            self._recalled(n, destination)

    def _command(self, command):
        op, slot = command.operation, command.slot
        if op == "store":
            self.store(slot, command.name, command.screens)
        elif op == "delete":
            self.delete(slot)
        else:
            self.recall(slot, command.screens[0] if command.screens else None)

    def execute(self, text):
        try:
            if self._delete_owner():
                raise ValueError("Choisis le bouton de vue à retirer ou annule par Échap.")
            command = layout.parse(text, self.model.slots)
            if command is None and text.upper().split()[:1] == ["DELETE"]:
                raise ValueError("Utilise Delete View suivi du numéro de la vue.")
            if command is None:
                return False
            self._command(command)
        except (ValueError, OSError) as exc:
            self.v.reject(str(exc))
            return True
        self.v.history.append(text)
        self.v.pos = len(self.v.history)
        self.v.entry.delete(0, "end")
        return True

    def button(self, n):
        owner = self._delete_owner()
        entry = self.v.entry.get().strip().lower()
        if not owner and self.refused_line == self.v.displays.line_revision:
            self.v.reject("Après ce refus, termine la ligne ou annule par Échap.")
            return
        if owner or entry in ("delete", "delete view", "delete viewbutton"):
            return self._delete_button(owner, n)
        if entry in (
            "store",
            "store view",
            "store viewbutton",
            "view",
            "viewbutton",
            "call view",
        ):
            if entry == "store":
                entry += " viewbutton"
            return self.execute(entry + " " + str(n))
        if entry.split()[:1] == ["delete"]:
            self.v.reject("Ligne Delete incomplète ou ambiguë. Échap annule la saisie.")
            return
        if self.screen.target == "store" or n not in self.model.slots:
            self.store(n)
        else:
            self.recall(n)

    def _message(self, text):
        self.v.feedback = text
        self.v.shade = GREEN
        self.v.lines.append(text)

    def _save(self):
        # A temporary full bank is deliberately outside the display model.
        # Never store the three hidden panes as if they were the visible bank.
        for surface in self.v.displays.all():
            if surface.screen.all_banks and surface.screen.views.screen in self.chosen:
                raise ValueError("Reviens à Preset sur l’écran choisi avant de mémoriser la vue.")
        view = self.model.store_saved(self.slot, self.label, sorted(self.chosen))
        self._message(f"Store View {self.slot}   {view.name}")
        self.close()
        self.screen.leave()

    def submit(self):
        if self.retry:
            raise ValueError("Relis les boutons avant de continuer.")
        if self.ask:
            question = self.ask
            n = question.number
            if question.op == "replace":
                self._save()
            elif question.op == "arrange":
                self.model.replace_active_saved(n,self.model.panes,self.basis)
                self.v.banks.prepare(moving=True)
                self._message(f"Vue {n} enregistrée   ·   Disposition de cet écran")
                self.close()
            elif question.op == "recall":
                self.close()
                self._recalled(n, question.destination)
            elif question.op == "reset":
                self.model.reset_saved()
                self.close()
                self.screen.finish(1)
            elif question.op == "delete":
                if self.delete_basis is not None and self.delete_basis != self.delete_stamp():
                    self.close()
                    self.v.reject("Le contexte de la vue a changé. Reprends Delete.")
                    return
                self.model.delete_saved(n)
                self._message(f"Delete View {n}")
                self.close()
            elif question.op == "remove":
                self.model.remove(n)
                self.screen.selected = None
                self.close()
            elif question.op == "empty":
                self._clear()
            return
        if self.mode == "store":
            self.label = _name(self.label)
            self.cursor = min(self.cursor, len(self.label))
            if not self.chosen:
                raise ValueError("Sélectionne au moins un écran.")
            if self.slot in self.model.slots:
                self._question(
                    "replace",
                    f"Remplacer la vue {self.slot} « {self.model.slots[self.slot].name} » par « {self.label} » ?",
                )
            else:
                self._save()

    def _choose(self, kind):
        editor = getattr(self.screen, "composer", None)
        if editor and editor.active:
            if kind not in self.options:
                raise ValueError("Choisis une fenêtre intégrée qui tient dans la zone.")
            editor.install(kind, self.options[kind])
            self.close()
            return
        if kind in EXTERNAL:
            self.close()
            getattr(self.v.desk, "open_" + kind)()
            return
        box = self.options.get(kind)
        if not box:
            raise ValueError("Cette fenêtre ne tient pas dans la zone choisie.")
        frames = getattr(self.screen, "frames", None)
        if frames and frames.enabled:
            frames.add(kind,box)
            self.close()
            return
        pane = self.model.add(kind, *box)
        self.close()
        self.screen.leave()
        self.screen.kind = pane.kind

    def _display(self, n):
        if self.mode == "output":
            if n != 1 and n == self.v.number:
                self.close()
                self.v.displays.close(n)
            else:
                self.v.displays.toggle(n)
        elif self.mode == "displays":
            if self.v.number != 1 or self.v.displays.extra:
                manager = self.v.displays
                if not manager.shown(n):
                    manager.toggle(n)
                self.close()
                manager.focus(n)
                return
            self.model.select_display(n)
            self.close()
            self.screen.finish(self.model.active)
        elif n in self.chosen:
            self.chosen.remove(n)
        else:
            self.chosen.add(n)

    def _reload(self):
        self.model.reload_saved()
        self.basis = self.model.stamp
        self.retry = False
        self.error = ""
        self.focus = None
        if self.mode == "store":
            self.ask = None
        else:
            self.close()

    def action(self, key):
        if not key or not key.startswith("win:"):
            return
        cmd = key[4:]
        if (
            cmd not in ("close", "no", "reload")
            and self.mode not in ("output", "displays")
            and self.basis is not None
            and self.basis != self.model.stamp
        ):
            self.close()
            self.v.reject("Une autre fenêtre a changé les vues. Reprends la commande.")
            return
        self.error = ""
        self.focus = None
        try:
            if cmd in ("close", "no"):
                self.back()
            elif cmd == "reload":
                self._reload()
            elif self.ask:
                if cmd == "yes":
                    self.submit()
            elif self.mode in ("picker","titles"):
                self._picker_action(cmd)
            elif self.mode == "add":
                if cmd.startswith("tab:"):
                    self.tab = int(cmd[4:])
                elif cmd in ("configure", "clear") and getattr(getattr(self.screen, "composer", None), "active", False):
                    # The add dialog belongs exclusively to the Preset draft.
                    return
                elif cmd == "configure":
                    self.close()
                    self.v.display.open()
                elif cmd == "clear":
                    self.empty()
                elif cmd.startswith("add:"):
                    self._choose(cmd[4:])
            elif self.mode == "label":
                if cmd == "ok":
                    if self.book_target:
                        self.book_target.filter(self.label)
                        self.close()
                    elif self.pool_target:
                        self._save_pool_name()
                    else:
                        self.back()
                elif cmd == "upper":
                    self.upper = not self.upper
                elif cmd == "space":
                    self._type(" ")
                elif cmd == "erase":
                    self._type("")
                elif cmd == "clear":
                    self.label = ""
                    self.replace = False
                    self.cursor = 0
                elif cmd.startswith("char:"):
                    glyph = TOUCH_CHARS[int(cmd[5:])]
                    self._type(glyph.upper() if self.upper else glyph)
            elif self.mode in ("store", "displays", "output"):
                if cmd == "configure" and self.mode == "output":
                    self.close()
                    self.v.display.open()
                elif cmd == "screens" and self.mode == "output":
                    self.display()
                elif cmd.startswith("screen:"):
                    self._display(int(cmd[7:]))
                elif self.mode == "store":
                    if cmd == "all":
                        self.chosen = set(SCREENS)
                    elif cmd == "none":
                        self.chosen.clear()
                    elif cmd == "label":
                        self.replace = True
                        self.cursor = len(self.label)
                    elif cmd == "keyboard":
                        self.mode = "label"
                    elif cmd == "ok":
                        self.submit()
        except (ValueError, OSError) as exc:
            self.error = str(exc)
            self.retry = self.model._reload_required
        self.v.request()

    def _type(self, ch):
        s = "" if self.replace else self.label
        i = 0 if self.replace else self.cursor
        self.replace = False
        if not ch:
            self.label = s[: max(0, i - 1)] + s[i:]
            self.cursor = max(0, i - 1)
        elif self.pool_target and len((s+ch).encode("utf-8")) > 80:
            self.error = "Nom limité à 80 octets UTF-8."
        elif self.pool_target or len(s) < MAX_NAME:
            self.label = s[:i] + ch + s[i:]
            self.cursor = i + 1
        else:
            self.error = f"Nom limité à {MAX_NAME} caractères."

    def key(self, event):
        k = event.keysym.lower()
        self.error = ""
        if k in ("escape", "f12"):
            return self.back()
        if k == "tab" or k == "iso_left_tab":
            if self.controls:
                step = -1 if event.state & 1 or k == "iso_left_tab" else 1
                idx = (
                    self.controls.index(self.focus)
                    if self.focus in self.controls
                    else (-1 if step > 0 else 0)
                )
                self.focus = self.controls[(idx + step) % len(self.controls)]
        elif k in ("return", "kp_enter") or (k == "space" and self.focus):
            action = self.focus or ("no" if self.ask else "ok" if self.mode in ("store", "label", "picker", "titles") else "")
            if action:
                self.action("win:" + action)
        elif self.ask:
            pass
        elif self.mode in ("store", "label"):
            self.focus = None
            if k == "a" and event.state & (
                4 | 8 if self.v.root.tk.call("tk", "windowingsystem") == "aqua" else 4
            ):
                self.replace = True
            elif k in ("backspace", "delete"):
                if k == "delete" and not self.replace:
                    i = self.cursor
                    self.label = self.label[:i] + self.label[i + 1 :]
                else:
                    self._type("")
            elif k in ("left", "right", "home", "end"):
                self.cursor = {
                    "left": max(0, self.cursor - 1),
                    "right": min(len(self.label), self.cursor + 1),
                    "home": 0,
                    "end": len(self.label),
                }[k]
                self.replace = False
            elif len(event.char) == 1 and event.char.isprintable() and not event.state & 4:
                self._type(event.char)
        elif self.mode == "add" and k in ("left", "right"):
            self.tab = (self.tab + (1 if k == "right" else -1)) % len(CATEGORIES)
            self.focus = None
        elif self.mode in ("displays", "output") and k in tuple(map(str, SCREENS)):
            self.action("win:screen:" + k)
        self.v.request()
        return "break"

    def _columns(self, names):
        if self.tab < len(COLUMNS):
            return COLUMNS[self.tab]
        entries = sorted(names, key=lambda k: names[k].casefold())
        count = (len(entries) + 3) // 4
        return tuple(entries[i * count : (i + 1) * count] for i in range(4))

    def draw(self, p, box):
        a, t, c, b = box
        mode = "confirm" if self.ask else self.mode
        ww, hh = {
            "add": (781, 586),
            "picker": (720, 380),
            "titles": (720, 380),
            "store": (380, 480),
            "label": (648, 437),
            "displays": (380, 429),
            "output": (380, 429),
            "confirm": (531, 209),
        }[mode]
        old = p.scale
        p.scale = m = max(0.18, min(old, (c - a - 12) / ww, (b - t - 8) / hh))
        x = (a + c - ww * m) / 2
        y = (b + t - hh * m) / 2
        controls = []

        def rect(l, u, r, d):
            return x + l * m, y + u * m, x + r * m, y + d * m

        def txt(l, u, label, ink=WHITE, size=17, width=120, anchor="center", bold=False):
            p.txt(x + l * m, y + u * m, label, ink, size, anchor, bold, width * m)

        def hit(name, l, u, r, d, tip=""):
            if not name:
                return
            if name == self.focus:
                p.rounded(*rect(l + 1, u + 1, r - 1, d - 1), "", 6 * m, WHITE, 2 * m)
            p.region("win:" + name, rect(l, u, r, d), tip)
            controls.append(name)

        def button(name, l, u, r, d, label, active=False, bg=None, size=17, tip="", edge=""):
            p.rounded(
                *rect(l + 1, u + 1, r - 1, d - 1),
                bg or (SELECT if active else KEY),
                7 * m,
                edge or BLACK,
                max(1, m),
            )
            lines = label.split("\n")
            for i, line in enumerate(lines):
                txt(
                    (l + r) / 2,
                    (u + d) / 2 + (i - (len(lines) - 1) / 2) * size,
                    line,
                    YELLOW if active else WHITE,
                    size,
                    r - l - 7,
                )
            hit(name, l, u, r, d, tip or label)

        def message(text, left, right, center, ink, limit=2, size=16):
            rows = [""]
            face = p.face(size)
            for word in text.split():
                line = (rows[-1] + " " + word).lstrip()
                if rows[-1] and len(rows) < limit and face.measure(line) > (right - left) * m:
                    rows.append(word)
                else:
                    rows[-1] = line
            for i, line in enumerate(rows):
                txt(
                    (left + right) / 2,
                    center + (i - (len(rows) - 1) / 2) * max(size + 3, 12 / m),
                    line,
                    ink,
                    size,
                    right - left,
                )

        try:
            p.region("win:close", box, "Fermer sans appliquer")
            p.box(*rect(-2, -2, ww + 2, hh + 2), BLACK)
            p.rounded(*rect(0, 0, ww, hh), TRIM, 9 * m)
            p.box(*rect(4, 50, ww - 4, hh - 4), BLACK)
            p.region("blank", rect(0, 0, ww, hh))
            title = {
                "add": "Add Window",
                "picker": "Special Dialog Window Settings",
                "titles": "Special Dialog Window Settings",
                "store": "Store View Options",
                "displays": "Screen",
                "output": "Displays",
                "confirm": "Confirm",
                "label": ("Nuancier   /   Nom, marque ou code" if self.book_target else
                          "Label   /   "+self.pool_target[2] if self.pool_target and not self.error else "Label"),
            }[mode]
            txt(13, 25, title, BLACK, 19, ww - 86, "w", True)
            p.line(*rect(ww - 51, 0, ww - 51, 50), color=BLACK)
            for u, d in ((16, 34), (34, 16)):
                p.line(*rect(ww - 35, u, ww - 17, d), color=WHITE, w=4 * m)
            hit("close", ww - 50, 0, ww, 50, "Fermer")
            if mode in ("picker","titles"):
                draft = self.picker
                button("picker", 5, 52, 128, 122, "Color", mode=="picker")
                button("titles", 5, 123, 128, 193, "Edit\nTitle Bar", mode=="titles")
                if mode == "picker":
                    txt(148, 78, "Mode", SOFT, 16, 155, "w")
                    for i,name in enumerate(PICKER_MODES):
                        button("mode:"+name, 146+i*112, 98, 258+i*112, 159, name, draft.mode==name)
                    txt(148, 191, "CIE", SOFT, 16, 140, "w")
                    txt(530, 191, "Fader", SOFT, 16, 134, "w")
                    button("constant",146,212,331,282,"Constant\nBrightness",draft.constant)
                    button("linear",333,212,518,282,"Color Space\n"+("Linear sRGB" if draft.linear else "sRGB"),draft.linear)
                    button("faders",520,212,706,282,draft.faders,tip="RGB, CMY ou HSV")
                else:
                    button("show_mode",146,64,331,122,"Mode",draft.show_mode)
                    button("show_constant",333,64,518,122,"Constant\nBrightness",draft.show_constant)
                    button("show_space",520,64,706,122,"Color Space",draft.show_space)
                    txt(148,147,"Boutons visibles",SOFT,15,258,"w")
                    for i,name in enumerate(PICKER_MODES):
                        button("toggle:"+name,146+i*112,167,258+i*112,213,name,name in draft.visible_tabs)
                    if draft.visible_tabs:
                        for i,name in enumerate(draft.visible_tabs):
                            left = 146+i*112
                            txt(left+56,237,name,WHITE,16,108)
                            if i:
                                button("left:"+name,left,254,left+56,300,"←",tip="Déplacer "+name+" à gauche")
                            if i+1<len(draft.tabs):
                                button("right:"+name,left+56,254,left+112,300,"→",tip="Déplacer "+name+" à droite")
                    else:
                        txt(426,260,"Onglets masqués · Accès par le carré en haut à gauche",SOFT,16,560)
                    button("default",5,254,128,300,"Reset",size=15,tip="Rétablir la barre d’origine")
                if self.error:
                    message(self.error,10,436,346,RED)
                else:
                    txt(18,345,"Store View pour garder ces réglages après fermeture",SOFT,14,415,"w")
                button("no",441,317,571,374,"Annuler")
                button("ok",573,317,715,374,"OK",True)
            elif mode == "add":
                composing = getattr(getattr(self.screen, "composer", None), "active", False)
                for left, cmd in (() if composing else ((530, "configure"), (630, "clear"))):
                    p.line(*rect(left, 0, left, 50), color=BLACK)
                    hit(
                        cmd,
                        left,
                        0,
                        left + 100,
                        50,
                        "Réglages de l’écran" if left == 530 else "Libérer la grille courante",
                    )
                if composing:
                    txt(615,25,"Edit View   /   "+self.screen.composer.caption,BLACK,16,211,bold=True)
                else:
                    txt(580, 25, "Configure", BLACK, 16, 94, bold=True)
                    txt(680, 16, "Delete", "#a22731", 16, 95, bold=True)
                    txt(680, 34, "Screen", "#a22731", 16, 95, bold=True)
                step = (ww - 8) / 7
                for i, label in enumerate(CATEGORIES):
                    button(
                        f"tab:{i}",
                        4 + i * step,
                        51,
                        4 + (i + 1) * step,
                        101,
                        label.replace(" ", "\n"),
                        self.tab == i,
                        size=17,
                        edge=WHITE if self.tab == i else "",
                    )
                p.box(*rect(5, 102, ww - 5, 104), BAR)
                names = {**self.screen.titles, **NAMES}
                columns = self._columns(names)
                row_height = min(60, (hh-111) / max(map(len,columns)))
                for i, column in enumerate(columns):
                    left = 6 + 192.5 * i
                    for j, kind in enumerate(column):
                        top = 107 + row_height * j
                        bottom = top + row_height - 3
                        cy = (top + bottom) / 2
                        right = left + 190
                        external = kind in EXTERNAL and not getattr(getattr(self.screen, "composer", None), "active", False)
                        available = kind in self.options or external
                        colour = ACCENTS.get(kind)
                        p.rounded(*rect(left, top, right, bottom), KEY if available else DARK, 7 * m)
                        if colour:
                            p.box(*rect(left + 5, top + 1, right - 5, top + 4), colour if available else LINE)
                        p.icon(
                            ICONS.get(kind, "grid"),
                            x + (left + 18) * m,
                            y + cy * m,
                            22 * m,
                            WHITE if available else DIM,
                        )
                        text = names[kind]
                        center = left + 108
                        font = 17
                        if p.face(font).measure(text) > 145 * m:
                            font = 15
                        words = text.rsplit(" ", 1) if p.face(font).measure(text) > 146 * m else (text,)
                        for k, word in enumerate(words):
                            txt(
                                center,
                                cy + (k - (len(words) - 1) / 2) * 17,
                                word,
                                WHITE if available else DIM,
                                font,
                                148,
                            )
                        if external:
                            txt(right - 7, top + 10, "↗", SOFT, 12, 16)
                        tip = (
                            "Ouvrir dans une fenêtre séparée"
                            if external
                            else "%g × %g" % self.options[kind][2:] if available else "Zone trop petite"
                        )
                        hit("add:" + kind, left, top, right, bottom, text + " · " + tip)
                if self.error:
                    message(self.error, 17, ww - 17, hh - 43, RED)
            elif mode == "label":
                p.rounded(*rect(5, 54, 643, 102), DARK, 6 * m, LINE)
                face = p.face(20)
                start = 0
                while start < self.cursor and face.measure(self.label[start : self.cursor]) > 594 * m:
                    start += 1
                if self.replace:
                    p.box(*rect(13, 61, 635, 95), "#6a5727")
                txt(18, 78, self.label[start:], WHITE, 20, 611, "w")
                if not self.replace:
                    caret = 18 + face.measure(self.label[start : self.cursor]) / m
                    p.line(*rect(caret, 62, caret, 94), color=YELLOW, w=2 * m)
                for row, keys in enumerate(TOUCH_ROWS):
                    top = 106 + row * 52
                    for col, glyph in enumerate(keys):
                        left = 4 + col * 64
                        button(
                            f"char:{row*10+col}",
                            left,
                            top,
                            left + 64,
                            top + 51,
                            glyph.upper() if self.upper else glyph,
                            size=21,
                        )
                for name, title, left, right in (
                    ("upper", "⇧", 4, 77),
                    ("clear", "Clear", 77, 165),
                    ("space", "Space", 165, 412),
                    ("erase", "⌫", 412, 525),
                    ("ok", "OK", 525, 644),
                ):
                    button(
                        name,
                        left,
                        370,
                        right,
                        432,
                        title,
                        name == "ok" or name == "upper" and self.upper,
                        size=18,
                    )
                if self.error:
                    txt(609, 25, self.error, BLACK, 15, 420, "e")
            elif mode in ("displays", "store", "output"):
                store = mode == "store"
                top = 112 if store else 60
                if store:
                    p.rounded(*rect(5, 53, 375, 105), DARK, 6 * m, LINE)
                    txt(19, 67, "Label", SOFT, 13, 124, "w")
                    txt(358, 67, f"ViewButton {self.slot}", YELLOW, 13, 155, "e")
                    if self.replace:
                        p.box(*rect(14, 77, 341, 102), "#6a5727")
                    # Keep the insertion point visible even for a wide 36-character label.
                    face = p.face(17)
                    start = 0
                    while start < self.cursor and face.measure(self.label[start : self.cursor]) > 310 * m:
                        start += 1
                    txt(19, 89, self.label[start:], WHITE, 17, 319, "w")
                    if not self.replace:
                        caret = 19 + face.measure(self.label[start : self.cursor]) / m
                        p.line(*rect(caret, 79, caret, 99), color=YELLOW, w=1.5 * m)
                    p.icon("kbd", x + 356 * m, y + 89 * m, 23 * m, SOFT)
                    hit("label", 6, 53, 341, 106, "Saisir un nom de vue")
                    hit("keyboard", 341, 53, 375, 106, "Saisir le nom au clavier tactile")
                for n, (i, j) in POSITIONS.items():
                    left = 7 + 123 * i
                    row = top + 102 * j
                    pinned = mode == "output" and n == 1
                    active = (
                        self.v.displays.shown(n)
                        if mode == "output"
                        else n in self.chosen if store else n == self.model.screen
                    )
                    bg = DARK if pinned else SELECT if active else KEY
                    ink = DIM if pinned else YELLOW if active else SOFT
                    p.rounded(*rect(left, row, left + 120, row + 99), bg, 7 * m)
                    txt(
                        left + 60,
                        row + 17,
                        "Internal" if n <= 3 else "External" if n <= 5 else "Small",
                        ink,
                        16,
                        114,
                    )
                    width = 33 if n > 5 else 45
                    p.rounded(
                        *rect(left + 60 - width, row + 33, left + 60 + width, row + 88),
                        DARK,
                        3 * m,
                        ink,
                        2 * m,
                    )
                    txt(left + 60, row + 60, n, ink, 29, 70, bold=True)
                    if mode == "output":
                        p.rounded(
                            *rect(left + 5, row + 5, left + 10, row + 20), YELLOW if active else DIM, 2 * m
                        )
                    elif n in self.model.modified:
                        p.circle(x + (left + 110) * m, y + (row + 10) * m, 3 * m, YELLOW, YELLOW)
                    if not pinned:
                        hit(
                            "screen:" + str(n),
                            left,
                            row,
                            left + 120,
                            row + 99,
                            f"Écran {n} · {len(self.model.areas[n])} fenêtre(s)",
                        )
                if store:
                    for i, (name, caption) in enumerate((("all", "All"), ("none", "None"), ("ok", "OK"))):
                        button(name, 5 + i * 123, 421, 5 + (i + 1) * 123, 475, caption, name == "ok", size=18)
                elif mode == "output":
                    button("configure", 6, 368, 248, 423, "Configure Display")
                    button("screens", 251, 368, 374, 423, "Screen")
                else:
                    txt(190, 392, "Écrans locaux", SOFT, 14, 110)
                if self.error:
                    p.box(*rect(5, 51, 375, 108), DARK)
                    p.region("blank", rect(5, 51, 375, 108))
                    message(self.error, 10, 287 if self.retry else 370, 79, RED, size=14)
                    if not self.retry and store:
                        hit("label", 5, 51, 375, 108, "Corriger le nom")
                    if self.retry:
                        button("reload", 290, 51, 375, 108, "Reload", True, size=14)
            else:
                message(self.error or self.ask.text, 17, ww - 17, 97, RED if self.error else WHITE, 3, 17)
                button("no", 6, 148, ww / 2 - 1, hh - 6, "Cancel")
                if self.retry:
                    button("reload", ww / 2, 148, ww - 6, hh - 6, "Reload", True)
                else:
                    label = "Enregistrer" if self.ask and self.ask.op == "arrange" else "OK"
                    button("yes", ww / 2, 148, ww - 6, hh - 6, label, True)
        finally:
            self.controls = controls
            p.scale = old
        self.drawn = self._content()
