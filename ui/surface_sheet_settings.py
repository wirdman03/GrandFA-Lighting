"""Réglages locaux de la feuille Fixture. Aucune commande du spectacle."""
from dataclasses import asdict, dataclass, fields, replace
import json
from pathlib import Path

if __package__:
    from . import surface_panels as panels, surface_sheet as sheet
    from .local_files import LocalSetting
    from .surface_views import _create_parent, _invalid, _unique
    from .surface_paint import BLACK, WHITE, SOFT, YELLOW, RED, KEY, BAR, SELECT, LINE
else:
    import surface_panels as panels
    import surface_sheet as sheet
    from local_files import LocalSetting
    from surface_views import _create_parent, _invalid, _unique
    from surface_paint import BLACK, WHITE, SOFT, YELLOW, RED, KEY, BAR, SELECT, LINE


MODES = ("Fixture", "Channel", "Dimmer+")
UNITS = sheet.SHEET_UNITS
PREFIX = "fixturecfg:"
MODAL = "fixture_settings"
FORMAT = "lanterne-fixture-sheet"
LIMIT = 2048


@dataclass(frozen=True, slots=True)
class Options:
    mode: str = MODES[0]
    readout: str = UNITS[0]
    layer: str = "OUTPUT"
    selection_only: bool = False
    active_only: bool = False
    by_feature: bool = False
    show_layers: bool = True
    columns: int = 0
    page: int = 0
    speed_unit: str = sheet.READOUTS[0]
    step_readout: int = 0

    def __post_init__(self):
        for value, choices in ((self.mode, MODES), (self.readout, UNITS), (self.layer, sheet.LABELS),
                               (self.speed_unit, sheet.READOUTS)):
            if type(value) is not str or value not in choices:
                raise ValueError("Option de feuille inconnue.")
        for value in (self.selection_only, self.active_only, self.by_feature, self.show_layers):
            if type(value) is not bool:
                raise ValueError("Option de feuille invalide.")
        for value, end in ((self.columns, 9), (self.page, len(sheet.PAGES)),
                           (self.step_readout, len(sheet.STEP_UNITS))):
            if type(value) is not int or not 0 <= value < end:
                raise ValueError("Indice de feuille hors limites.")


def _decode(raw, number):
    if type(raw) is not bytes or not 0 < len(raw) <= LIMIT:
        raise ValueError("Fichier de feuille vide ou trop grand.")
    try:
        payload = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique,
                             parse_float=_invalid, parse_constant=_invalid)
    except (RecursionError, UnicodeError, ValueError):
        raise ValueError("Fichier de feuille illisible.") from None
    if (type(payload) is not dict or payload.keys() != {"format", "version", "screen", "revision", "options"}
            or payload["format"] != FORMAT or type(payload["version"]) is not int or payload["version"] != 1
            or type(payload["screen"]) is not int or payload["screen"] != number
            or type(payload["revision"]) is not int or not 1 <= payload["revision"] < 2**64
            or type(payload["options"]) is not dict
            or payload["options"].keys() != {field.name for field in fields(Options)}):
        raise ValueError("Fichier de feuille incompatible avec cet écran.")
    return payload["revision"], Options(**payload["options"])


class SettingsFile:
    """Only Store writes. A failed write or reload always requires a new read."""

    def __init__(self, view_path, number):
        if type(number) is not int or not 1 <= number <= 7:
            raise ValueError("Écran de 1 à 7 attendu.")
        try:
            path = Path(view_path)
        except TypeError:
            raise ValueError("Chemin local du fichier de vues attendu.") from None
        if (not path.is_absolute() or ".." in path.parts or path.suffix.lower() != ".json"
                or str(path).startswith(("//", "\\\\")) or ":" in path.name or "\0" in str(path)
                or path.name.casefold() in {f"surface-fixture-{n}.json" for n in range(1, 8)}):
            raise ValueError("Emplacement local distinct des vues attendu.")
        self.number = number
        self.path = path.with_name(f"surface-fixture-{number}.json")
        self.file = LocalSetting(self.path, LIMIT)
        self.ready = False

    def load(self):
        self.ready = False
        try:
            raw = self.file.read()
        except FileNotFoundError:
            if self.file.directory is not None:
                raise
            raw = None
        self.revision, options = (0, Options()) if raw is None else _decode(raw, self.number)
        self.original = raw
        self.ready = True
        return options

    def save(self, options):
        if not self.ready or type(options) is not Options:
            raise ValueError("Relire les réglages avant de les enregistrer.")
        revision = self.revision + 1
        data = dict(format=FORMAT, version=1, screen=self.number, revision=revision, options=asdict(options))
        raw = (json.dumps(data, separators=(",", ":")) + "\n").encode("ascii")
        if _decode(raw, self.number) != (revision, options):
            raise ValueError("Écart avant publication de la feuille.")
        self.ready = False
        if self.file.directory is None:
            _create_parent(self.path.parent)
        self.file.publish(raw, self.original)
        self.original, self.revision = raw, revision
        self.ready = True


class FixtureSettings:
    """One draft per surface. Never write the grid, operator profile or show."""

    def __init__(self, v):
        self.v = v
        self.anchor = self.draft = self.store = None
        self.tab, self.focus = "display", ""
        self.notice = self.error = ""
        self.buttons = ()
        self.location = (v.screen.views.path, v.number)
        try:
            self.store = SettingsFile(*self.location)
            self._install(self.store.load())
        except (ValueError, OSError) as exc:
            self.error = str(exc)
            if not v.screen.alert:
                v.screen.alert = "Fixture Sheet · " + self.error

    def actual(self):
        f = self.v.sheet
        return Options(f.mode, f.readout, f.layer, f.selection_only, f.active_only, f.by_feature,
                       f.show_layers, f.columns_limit, f.detail.page, f.speed_unit, f.step_readout)

    def _install(self, options):
        v, f = self.v, self.v.sheet
        old = self.actual()
        if options == old:
            return
        f.cancel()
        if hasattr(v, "cursor"):
            v.cursor.cancel(clear=True)
        if (old.layer, old.page, old.mode) != (options.layer, options.page, options.mode):
            f.detail.reset()
            f.toolbar = 0
        if (old.layer, old.page, old.by_feature) != (options.layer, options.page, options.by_feature):
            f.time_column = 0
        v.cards = options.mode != "Fixture"
        f.enriched = options.mode == "Dimmer+"
        f.readout, f.layer = options.readout, options.layer
        f.selection_only, f.active_only = options.selection_only, options.active_only
        f.by_feature, f.show_layers = options.by_feature, options.show_layers
        f.columns_limit, f.detail.page = options.columns, options.page
        f.speed_unit, f.step_readout = options.speed_unit, options.step_readout

    def _target(self):
        v = self.v
        views = v.screen.views
        return v.number, views.path, views.screen, views.active, views.panes, v.screen.quick, self.actual()

    def _visible(self):
        v = self.v
        return (v.active and not v.guard.active and not v.keys and not v.desk.closing
                and v.screen.uses("fixture"))

    def signature(self, key, area):
        v = self.v
        return (key, area, v.modal, v.process, v.desk.proc, self._target(), self.tab, self.draft)

    def reset(self):
        if self.v.modal == MODAL:
            self.v.modal = None
        self.anchor = self.draft = None
        self.focus = self.notice = ""
        self.buttons = ()

    def open(self):
        if self.v.modal or not self._visible():
            return
        v = self.v
        v.blur()
        self.anchor, self.draft = self._target(), self.actual()
        self.tab, self.focus, self.notice = "display", "", ""
        v.modal = MODAL
        v.canvas.focus_set()
        v.request()

    def back(self):
        self.reset()
        self.v.request()
        return "break"

    def cycle(self):
        if self.v.modal or not self._visible():
            return
        current = self.actual()
        self._install(replace(current, mode=MODES[(MODES.index(current.mode) + 1) % len(MODES)]))
        self.v.request()

    def _commit(self, persist):
        if persist:
            self._file().save(self.draft)
        self._install(self.draft)
        self.v.feedback = "Fixture Sheet · " + self.draft.mode + (" · mémorisé" if persist else "")
        self.v.shade = YELLOW
        self.back()

    def _file(self):
        if self.store is None or self.location != (self.v.screen.views.path, self.v.number):
            raise ValueError("Emplacement des réglages modifié. Rouvrir le pupitre.")
        return self.store

    def action(self, key):
        v = self.v
        if v.modal != MODAL or not key.startswith(PREFIX):
            return False
        op = key[len(PREFIX):]
        if op == "cancel" or not self._visible() or self.anchor != self._target():
            self.back()
            return True
        if op not in self.buttons:
            return True
        try:
            self.notice = ""
            if op in ("apply", "close", "store"):
                self._commit(op == "store")
                return True
            if op in ("display", "layers", "layer"):
                self.tab = "display" if op == "display" else "layers"
                self.buttons = ()
            elif op == "default":
                self.draft = Options()
            elif op == "reload":
                self.draft = self._file().load()
                self.error = ""
                self.notice = "Réglages relus · Apply pour les utiliser."
            elif op in MODES:
                self.draft = replace(self.draft, mode=op)
            elif op in ("selection_only", "active_only", "by_feature", "show_layers"):
                self.draft = replace(self.draft, **{op: not getattr(self.draft, op)})
            elif op in sheet.LABELS:
                self.draft = replace(self.draft, layer=op, mode="Fixture")
                self.tab = "display"
                self.buttons = ()
            else:
                values = {"mode": MODES, "readout": UNITS, "columns": range(9),
                          "page": range(len(sheet.PAGES)), "speed_unit": sheet.READOUTS,
                          "step_readout": range(len(sheet.STEP_UNITS))}[op]
                i = (values.index(getattr(self.draft, op)) + 1) % len(values)
                self.draft = replace(self.draft, **{op: values[i]})
            self.focus = op if op in self.buttons else ""
        except (OSError, ValueError) as exc:
            self.error = str(exc)
        v.request()
        return True

    def key(self, event):
        code = event.keysym.lower()
        if code in ("escape", "f12"):
            return self.back()
        if code in ("return", "kp_enter"):
            self.action(PREFIX + "apply")
        elif code in ("tab", "iso_left_tab", "right", "left", "down", "up") and self.buttons:
            reverse = code in ("left", "up", "iso_left_tab") or code == "tab" and getattr(event, "state", 0) & 1
            index = self.buttons.index(self.focus) if self.focus in self.buttons else (0 if reverse else -1)
            self.focus = self.buttons[(index + (-1 if reverse else 1)) % len(self.buttons)]
            self.v.request()
        elif code == "space" and self.focus:
            self.action(PREFIX + self.focus)
        elif code in ("1", "2", "3") and self.tab == "display":
            self.action(PREFIX + MODES[int(code) - 1])
        elif code in ("d", "l"):
            self.action(PREFIX + ("display" if code == "d" else "layers"))
        return "break"

    def draw(self, p, box):
        if self.v.modal != MODAL:
            return
        if not self._visible() or self.anchor != self._target():
            self.back()
            return
        a, top, r, b = box
        old = p.scale
        p.region("blank", box)
        # Reserve enough horizontal room for labels even on a shallow display.
        w = min(r - a - 12, 748 * max(old, .82))
        h = min(b - top - 12, 400 * old)
        p.scale = min(old, w / 748, h / 400)
        try:
            self._window(p, (a+r-w)/2, (top+b-h)/2, w, h)
        finally:
            p.scale = old

    def _window(self, p, x, y, w, h):
        d, s = self.draft, p.scale
        family = panels.FEATURES[self.v.feature][0]
        names = []

        def rect(left, top, right, bottom):
            return x+left*w/748, y+top*h/400, x+right*w/748, y+bottom*h/400

        def field(op, bounds, name, value="", *, on=False, tip="", edge="", mode=False):
            a, t, z, b = bounds
            cx, cy = (a+z)/2, (t+b)/2
            hot = self.focus == op
            ink = YELLOW if on else WHITE
            p.bevel(a+1, t+1, z-1, b-1, SELECT if on else KEY, 3)
            if edge or on:
                p.box(a+3, t+1, z-3, t+3, edge or YELLOW)
            if hot:
                p.box(a+2, t+2, z-2, b-2, "", YELLOW)
            if mode:
                _mode_icon(p, op, cx, t+(b-t)*.32, min(s, (b-t)/85), ink)
                p.txt(cx, t+(b-t)*.74, name, ink, 17, bold=True, width=z-a-8)
            elif value:
                p.txt(cx, t+(b-t)*.29, name, SOFT, 13, width=z-a-8)
                p.txt(cx, t+(b-t)*.68, value, ink, 16, bold=True, width=z-a-8)
            else:
                p.txt(cx, cy, name, ink, 14, bold=on, width=z-a-8)
            names.append(op)
            p.region(PREFIX + op, bounds, tip or name)

        p.box(x-3, y-3, x+w+3, y+h+3, BLACK)
        p.rounded(x, y, x+w, y+h, sheet.CAP, 9*s)
        p.box(*rect(4, 48, 744, 396), BLACK)
        p.region("blank", (x, y, x+w, y+h))
        p.icon("logo", x+23*s, y+24*h/400, 24*s, BLACK)
        p.txt(x+44*s, y+24*h/400, "Fixture Sheet Settings", BLACK, 19, "w", True, width=w*.48)
        p.txt(x+w*.595, y+24*h/400, f"D{self.v.number}", BLACK, 15, bold=True)
        for op, l, right, name, tip in (
            ("default", 484, 585, "Default", "Réglages d’origine dans le brouillon"),
            ("reload", 585, 690, "Reload", "Relire les réglages enregistrés dans le brouillon"),
            ("close", 690, 748, "×", "Fermer et appliquer sur cet écran sans enregistrer"),
        ):
            a, t, z, b = rect(l, 0, right, 48)
            p.line(a, t, a, b, color=BLACK)
            if self.focus == op:
                p.box(a+1, t+2, z-2, b-2, SELECT)
            ink = YELLOW if self.focus == op else WHITE if op == "close" else BLACK
            p.txt((a+z)/2, (t+b)/2, name, ink, 31 if op == "close" else 14, bold=True, width=z-a-5)
            p.region(PREFIX + op, (a, t, z, b), tip)
            names.append(op)

        p.box(*rect(6, 50, 742, 92), BAR)
        for i, (op, name) in enumerate((("display", "Display"), ("layers", "Layers"))):
            field(op, rect(6+145*i, 50, 151+145*i, 92), name, on=self.tab == op)
        label = sheet.LABELS[d.layer] if d.mode == "Fixture" else "Output"
        if d.mode == "Dimmer+":
            label += "  ·  " + family
        p.txt(x+w*.973, y+71*h/400, d.mode+"   /   "+label, YELLOW, 15, "e", True, width=w*.55)

        if self.tab == "display":
            field("mode", rect(6, 97, 190, 188), "Sheet Mode", d.mode+"   ›",
                  tip="Faire défiler Fixture, Channel et Dimmer+")
            for i, (op, tip) in enumerate(zip(MODES, (
                "Tableau des appareils et des couches", "Fiches avec niveau et couleur en sortie",
                "Fiches de sortie avec les attributs de la famille choisie"), strict=True)):
                field(op, rect(190+184*i, 97, 374+184*i, 188), op, on=d.mode == op, mode=True, tip=tip)
            readout = f"Auto · {self.v.unit}" if d.readout == "Auto" else d.readout
            field("readout", rect(6, 192, 190, 259), "Readout", readout, on=d.readout != "Auto",
                  tip="Affichage local · Auto suit les unités des encodeurs")
            field("columns", rect(190, 192, 374, 259), "Max Columns", str(d.columns or "Auto"),
                  on=bool(d.columns), tip="Fiches · maximum par rangée selon la place disponible")
            field("layer", rect(374, 192, 558, 259), "Table Layer", sheet.LABELS[d.layer],
                  tip="Choisir une couche et revenir au tableau")
            field("show_layers", rect(558, 192, 742, 259), "Layer Toolbar", "On" if d.show_layers else "Off",
                  on=d.show_layers, tip="Afficher les couches sous le tableau si la hauteur le permet")
            for i, (op, name, tip) in enumerate((
                ("selection_only", "Filter Selection", "Garder les appareils sélectionnés sur cette page"),
                ("active_only", "Prog Only", "Garder les appareils ayant une valeur active connue"),
                ("by_feature", "Feature Sort", "Tableau · placer la famille choisie en premier"),
            )):
                on = getattr(d, op)
                field(op, rect(6+245*i, 263, 251+245*i, 330), name, "On" if on else "Off", on=on, tip=tip)
            note = ("Fiches · sortie. Les couches restent liées au tableau." if d.mode != "Fixture"
                    else "Apply ou × · cet écran. Store · garder au redémarrage.")
        else:
            layers = [*sheet.LAYER_LABELS, ("page", "Attr. Page"), ("speed_unit", "Speed Unit"),
                      ("step_readout", "Steps")]
            values = {"page": f"{d.page+1}/{len(sheet.PAGES)}", "speed_unit": d.speed_unit,
                      "step_readout": sheet.STEP_UNITS[d.step_readout]}
            height = 233 / ((len(layers)+6)//7)
            for i, (op, label) in enumerate(layers):
                row, col = divmod(i, 7)
                bounds = rect(6+105*col, 97+row*height, 111+105*col, 97+(row+1)*height)
                field(op, bounds, label, values.get(op, ""), on=op == d.layer,
                      edge=sheet.HIGHLIGHTS.get(op, ""))
            note = "Toucher une couche ramène au tableau. Les fiches lisent Output."

        notice = self.error or self.notice or note
        p.txt(x+14*s, y+365*h/400, notice, RED if self.error else SOFT, 13, "w", width=w*.55)
        for op, left, right, name, tip in (
                ("cancel", 432, 527, "Cancel", "Annuler toutes les modifications · Échap"),
                ("store", 528, 631, "Store", "Enregistrer pour cet écran puis appliquer"),
                ("apply", 632, 742, "Apply", "Appliquer pour cette session · Entrée")):
            field(op, rect(left, 338, right, 392), name, on=op == "apply", tip=tip)
        self.buttons = tuple(names)

    def card_columns(self, p, width):
        # Tk clamps tiny font sizes. Measure the widest possible numeric
        # value instead of assuming that its width shrinks with the display.
        names = panels.FEATURES[self.v.feature][1]
        output = self.v.sheet.output_attrs()
        n = sum(name != "DIM" and name in output for name in names)
        sample = {"Percent": "99.9", "DMX": "255", "16 Bit": "65535"}[self.v.sheet.unit]
        field = p.face(12).measure(sample) + 4
        minimum = max(117*p.scale, field*max(1, n)+10, p.face(14, True).measure("65535")*2.2)
        return max(1, int(width/minimum))

    def cards(self, p, box, fixtures, columns):
        """Use the same output snapshot for the swatch, dimmer and feature values."""
        f = self.v.sheet
        x, y, r, b = box
        rows = (len(fixtures) + columns - 1) // columns
        s = p.scale
        cw, ch = (r-x)/columns, min(183*s, (b-y)/rows)
        family, names = panels.FEATURES[self.v.feature]
        output = f.output_attrs()
        indices = [(name, output.index(name)) for name in names if name != "DIM" and name in output]
        order = []
        for i, fx in enumerate(fixtures):
            a, t = x+(i % columns)*cw, y+(i // columns)*ch
            z, bottom = a+cw, t+ch
            ink = YELLOW if fx.rank else WHITE
            p.bevel(a+2, t+2, z-2, bottom-2, sheet.SELECTED if fx.rank else sheet.RULER,
                    4*s, YELLOW if fx.rank else LINE)
            level = panels.readout(fx.values[0], f.unit)
            values = [(name, panels.readout(fx.values[n], f.unit), fx.cells[n])
                      for name, n in indices if fx.values[n] is not None]
            address = f"U{self.v.universe}.{fx.address:03d}"
            detail = "   ".join(name+" "+value for name, value, _ in values)
            if not detail and family != "Dimmer":
                detail = family + " · aucune valeur disponible"
            bounds = (a, t, z, bottom)
            f.tips.append((bounds, f"Fixture {fx.id} · {address} · Output · Dim {level}  {detail}"))
            compact = ch < max(88*s, 70)
            head = t+ch*(.23 if compact else .14)
            p.txt(a+8*s, head, fx.id, ink, 14, "w", True, width=cw*.48)
            p.txt(z-8*s, head, level if compact else (fx.name or fx.mode), WHITE if compact else SOFT, 12,
                  "e", width=cw*.42)
            if not compact:
                size = min(ch*.25, cw*.28)
                mx, my = a+cw*.235, t+ch*.405
                p.box(mx-size/2, my-size/2, mx+size/2, my+size/2, panels.colour(fx), LINE)
                p.txt(a+cw*.67, my, level, ink, 19, bold=True, width=cw*.50)
                if fx.values[0] is not None:
                    p.box(a+7*s, t+ch*.565, z-7*s, t+ch*.565+2, BLACK)
                    if fx.values[0]:
                        p.box(a+7*s, t+ch*.565, a+7*s+(cw-14*s)*fx.values[0]/65535,
                              t+ch*.565+2, ink)
            if values:
                unit = (cw-8)/len(values)
                for j, (name, value, mark) in enumerate(values):
                    center = a+4+(j+.5)*unit
                    p.txt(center, t+ch*(.55 if compact else .71), sheet.TITLES.get(name, name),
                          sheet.COLORS.get(name, SOFT), 11, width=unit-1)
                    p.txt(center, t+ch*(.81 if compact else .87), value, WHITE, 12, width=unit-1)
                    if mark & 5:
                        p.line(center-unit*.3, bottom-3, center+unit*.3, bottom-3,
                               color=RED if mark & 1 else sheet.PURPLE)
            else:
                caption = address if family == "Dimmer" else family+"  —"
                p.txt(a+cw/2, t+ch*(.68 if compact else .79), caption, SOFT, 12, width=cw-10*s)
            f.region(p, fx, bounds, order)
        return tuple(order)


def _mode_icon(p, op, x, y, s, ink):
    """Original glyphs at three densities, independent of the current show."""
    if op == "Fixture":
        p.box(x-25*s, y-11*s, x+25*s, y+11*s, BLACK, ink)
        for i in (-3, 4):
            p.line(x-24*s, y+i*s, x+24*s, y+i*s, color=ink)
        for i in (-10, 7):
            p.line(x+i*s, y-10*s, x+i*s, y+10*s, color=ink)
        return
    for side in (-1, 1):
        c = x+side*14*s
        p.box(c-12*s, y-12*s, c+12*s, y+12*s, BLACK, ink)
        p.box(c-5*s, y-8*s, c+5*s, y+2*s, ink)
        if op == "Channel":
            p.line(c-6*s, y+7*s, c+6*s, y+7*s, color=ink)
        else:
            for delta in (-6, 0, 6):
                p.circle(c+delta*s, y+7*s, 1.5*s, ink)
