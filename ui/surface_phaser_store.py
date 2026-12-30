"""Enregistrer le brouillon 1D dans une case Dimmer libre, sans le restituer."""
from collections import deque
import re
from time import monotonic

if __package__:
    from . import effect_catalog, pattern, surface_labels, surface_preset_pools as pools, surface_typing as typing
    from .surface_paint import BAR, BLACK, CYAN, DARK, DIM, GREEN, ORANGE, SOFT, WHITE, YELLOW
else:
    import effect_catalog
    import pattern
    import surface_labels
    import surface_preset_pools as pools
    import surface_typing as typing
    from surface_paint import BAR, BLACK, CYAN, DARK, DIM, GREEN, ORANGE, SOFT, WHITE, YELLOW


PREFIX = "phasepreset:"
MODAL = "phasepreset"
UNCONFIRMED = "Store non confirmé · Vérifier la case avant tout autre essai."
ALARM = re.compile(r"ERR commande appliquée revision=([0-9]+) mais AUTOSAVE suspendu : .+ \[POOLSTORE #([0-9]+)\]")


def storable(d):
    return not d.xy and d.attr == "DIM" and not d.relative


def preview_path(cycle, axis, mode):
    """Plot the actual span of a one-shot or both legs of a return."""
    points = tuple(cycle.path(axis.phase, 160))
    if mode != "loop":
        # Finite samples never reach the very first step of a new turn.
        # Keep the two-sided edges of each internal cut in cycle.path().
        limit = (cycle.period-1)/cycle.period
        last = cycle.sample(cycle.period-1, axis.phase)
        points = tuple(p for p in points if p[0] <= limit) + ((limit, last),)
        if mode == "alternate":
            back = tuple(((1+limit-x)/2, y) for x,y in reversed(points))
            points = tuple((x/2, y) for x,y in points) + back + ((1, points[0][1]),)
        else:
            points += ((1, last),)
    if axis.relative:
        return tuple((x, (y+65535)/2) for x,y in points)
    return points


def command(draft, slot, name, tag, revision, *, plan=None):
    if plan is None and not storable(draft):
        raise ValueError("Choisis un Phaser 1D DIM en ABS.")
    if (type(slot) is not int or not 1 <= slot <= pools.LAST
            or type(tag) is not int or not 1 <= tag <= pools.MAX
            or type(revision) is not int or not 0 <= revision < pools.MAX):
        raise ValueError("Case ou révision incorrecte.")
    label = " ~"+surface_labels._name(name) if name else ""
    if plan is None:
        steps = " ".join(step.token() for step in draft.cycles()[0].steps)
        text = (f"POOLSTORE {tag} {revision} P {slot} DIM {draft.phase} {draft.spread} "
                f"{draft.clock} {steps}{label}")
    else:
        record = effect_catalog.effect_record(plan)
        text = f"POOLSTORE {tag} {revision} E {slot} {record}{label}"
    if len(text) > 4096:
        raise ValueError("Enregistrement trop long.")
    return text


class PresetStore:
    def __init__(self, editor):
        self.editor, self.v = editor, editor.v
        self.tickets = deque(maxlen=32)
        self.plan = None
        self.sent = self.source = self.read = self.drawn = None

    def close(self):
        # A write already dispatched still needs its receipt.
        self.source = self.read = self.drawn = None
        if getattr(self.v, "modal", None) == MODAL:
            self.v.modal = None
            self.v.request()

    def reset(self):
        self.close()
        self.sent = None

    def back(self):
        self.close()
        return "break"

    def _context(self):
        e, v = self.editor, self.v
        if (not v.active or not v.live or v.keys or v.guard.active or v.desk.lost or v.desk.closing
                or v.process is None or v.process is not v.desk.proc or v.process.poll() is not None
                or v.data.blind or v.data.revision >= pools.MAX or v.banks.busy()
                or e.pending or e.review or e.drag):
            return None
        return (v.context(), v.screen.views.screen, v.screen.views.active, v.screen.views.panes,
                v.displays.line_revision,
                v.data.revision, v.data.selected, e.draft)

    @property
    def kind(self):
        return "E" if self.plan else "P"

    @property
    def address(self):
        return "E." if self.plan else "1."

    def open(self, slot=None, *, plan=None):
        e, v = self.editor, self.v
        if v.modal or self.sent or (slot is None and not e._visible()):
            return False
        if slot is not None and (type(slot) is not int or not 1 <= slot <= pools.LAST):
            v.reject("Choisis une case Dimmer de 1 à 65 535.")
            return False
        if plan is not None:
            try:
                effect_catalog.effect_record(plan)
            except ValueError as exc:
                v.reject(str(exc))
                return False
        elif not storable(e.draft):
            v.reject("Choisis un Phaser 1D DIM en ABS.")
            return False
        if v.data and v.data.blind:
            v.reject("Aveugle · Reviens en direct avant d’enregistrer le Phaser.")
            return False
        source = self._context()
        if not source:
            v.reject("Store · Attends la lecture du pupitre en direct.")
            return False
        v.blur()
        e.process = self.process = v.process
        e.menu = None
        self.source = source
        self.revision, self.selected, self.draft = source[-3:]
        self.plan = plan
        if plan:
            self.axes = plan.for_rank(0)
            cycles = tuple(pattern.Cycle(axis.steps, axis.relative) for axis in self.axes)
            self.cycle = cycles[0]
            self.paths = tuple((axis.attr, preview_path(cycle, axis, plan.mode))
                               for axis, cycle in zip(self.axes, cycles))
            self.name = plan.item.name
        else:
            self.cycle = self.draft.cycles()[0]
            self.path = tuple(self.cycle.path(self.draft.phase, 160))
            self.paths = (("DIM", self.path),)
            self.name = next((name for name, steps in pattern.MODELS.items() if steps == self.cycle.steps), "")
            effect = getattr(e, "last_effect", None)
            if effect and effect[0] == self.draft:
                self.name = effect[1]
        self.slot = str(slot or 1)
        self.field, self.fresh = "name", True
        self.upper = self.accent = False
        self.page = self.drawn = None
        self.error, self.invalid = "", {}
        self.serial = self.step = 0
        v.modal = MODAL
        v.canvas.focus_set()
        self._request(slot or 1, suggest=slot is None)
        v.request()
        return True

    def _current(self):
        return (self.v.modal == MODAL and self.source is not None and self.v.process is self.process
                and self._context() == self.source)

    def _request(self, first, suggest=False):
        if self.read or not self._current():
            return
        n = min(pools.PAGE, pools.LAST-first+1)
        tag = next(pools.TAGS)
        self.tickets.append(str(tag))
        self.page, self.error = None, ""
        self.read = tag, first, n, suggest, monotonic()+3
        query = "EFFECTS" if self.plan else "MODES"
        if not self.v.desk.poll_display(f"POOLVIEW {tag} {first} {n} {query}"):
            self.read = None
            self.error = "Lecture impossible · Relire la case."

    def tick(self, now):
        v = self.v
        if self.sent:
            if (now >= self.sent[-1] or self.process is not v.desk.proc or self.process is not v.process
                    or v.desk.lost or v.desk.closing or self.process.poll() is not None):
                self.reset()
                v.reject(UNCONFIRMED)
        elif self.source and self.v.modal != MODAL:
            self.close()
        elif self.source and not self._current():
            self.close()
            v.reject("Spectacle ou brouillon modifié · Store annulé.")
        elif self.read and now >= self.read[-1]:
            self.read = None
            self.error = "Lecture expirée · Relire la case."
            v.request()

    def receive(self, line):
        match = pools.REPLY.match(line)
        if match and match[2] == "POOLVIEW" and match[3] in self.tickets:
            self.tick(monotonic())
            if self.read and str(self.read[0]) == match[3]:
                tag, first, n, suggest, _ = self.read
                self.read = None
                try:
                    data = pools.parse(line, tag, first, n, self.revision, self.selected,
                                       modes=self.plan is None, effects=self.plan is not None)
                except (ValueError, TypeError, IndexError):
                    self.error = "Cases non vérifiées · Relire la banque."
                else:
                    self.page = tag, first, first+n, data
                    if suggest:
                        slot = next((i for i in range(first, first+n) if (self.kind, i) not in data), None)
                        self.slot = str(slot or first+n-1)
                        self.invalid.pop("slot", None)
                        if slot is None:
                            self.error = f"Aucune case libre de {first} à {first+n-1}."
                self.v.request()
            return True
        if self.sent:
            tag, slot, _ = self.sent
            warning = ALARM.fullmatch(line)
            if ((match and match.groups()[1:] == ("POOLSTORE", str(tag))) or
                    (warning and warning[2] == str(tag))):
                self._receipt(line, tag, slot, warning)
        elif self.source:
            if line.startswith(("OK STOP ALL", "OK RELEASE", "OK LOAD ", "OK RECOVER ",
                                "OK RESTORE ", "OK RESUME ", "OK STANDBY ")):
                self.close()
            elif line.startswith(("OK ", "ERR commande appliquée ")):
                newer = re.search(r" revision=([0-9]{1,20})(?: |$)", line)
                if newer and self.revision < int(newer[1]) <= pools.MAX:
                    self.close()
                    self.v.reject("Nouvelle révision · Rouvre Store pour vérifier la case.")
        return False

    def _receipt(self, line, tag, slot, warning):
        self.tick(monotonic())
        if not self.sent:
            return
        self.reset()
        v, rev = self.v, self.revision+1
        success = line == f"OK POOLSTORE #{tag} {self.kind}{slot} revision={rev}"
        if not success and not (warning and warning[1] == str(rev)):
            reason = line.split(" ", 3)[-1][:110] if line.startswith("ERR POOLSTORE ") else UNCONFIRMED
            self.editor._notice(reason, ORANGE)
            if not line.startswith("ERR POOLSTORE "):
                v.reject(reason)
            return
        v.desk.readout.feed.observe_revision(self.process, rev, refresh=True)
        v.refetch, v.pending, v.next_read = True, None, 0
        note = "Sauvegarde automatique suspendue" if warning else "Phaser créé · Sauvegarde le spectacle"
        source = "Preset → Effets  E." if self.plan else "Dimmer 1."
        self.editor._notice(f"{source}{slot} · {note}", ORANGE if warning else GREEN)

    def slot_number(self):
        return int(self.slot) if re.fullmatch("[1-9][0-9]{0,4}", self.slot) and int(self.slot) <= pools.LAST else 0

    def status(self):
        if self.invalid:
            return next(iter(self.invalid.values())), False
        if self.name and self.name.strip() != self.name:
            return "Supprime les espaces au début et à la fin du nom.", False
        n = self.slot_number()
        if not n:
            return "Case de 1 à 65 535", False
        if self.read:
            return "Lecture des presets…", False
        if not self.page or not self.page[1] <= n < self.page[2]:
            return "Vérifie la case avant Store.", False
        cell = self.page[3].get((self.kind, n))
        if cell:
            return f"{n} occupé · {pools.NAMES[cell.family]} {cell.name}", False
        return (f"Effet E.{n} libre" if self.plan else f"Dimmer 1.{n} libre"), True

    def _intent(self):
        return (self.serial, self.source, self.read, self.page and self.page[0], self.sent, self.slot,
                self.name, self.field, self.fresh, self.upper, self.accent, self.plan)

    def signature(self, key, area):
        if key == PREFIX+"back" and self.source:
            return key, area, self.source, self.process
        if self.source and self.drawn == self._intent() and (self.sent or self._current()):
            return key, area, self.drawn, self.process
        return None

    def _type(self, text):
        old = "" if self.fresh else getattr(self, self.field)
        value = old + text if text else old[:-1]
        if self.field == "slot":
            if value and (not re.fullmatch("[1-9][0-9]{0,4}", value) or int(value) > pools.LAST):
                raise ValueError("Case de 1 à 65 535.")
            self.read = None
        elif len(value.encode("utf-8")) > 80:
            raise ValueError("Nom limité à 80 octets UTF-8.")
        elif value.strip():
            surface_labels._name(value.strip())
        self.invalid.pop(self.field, None)
        setattr(self, self.field, value)
        self.fresh = False

    def _store(self):
        if self.drawn != self._intent() or not self.status()[1] or not self._current():
            return
        n, tag = self.slot_number(), next(pools.TAGS)
        line = command(self.draft, n, self.name, tag, self.revision, plan=self.plan)
        self.editor.reading = None
        self.sent = tag, n, monotonic()+5
        self.v.send(line)

    def action(self, key):
        if not key.startswith(PREFIX) or self.v.modal != MODAL:
            return False
        op = key[len(PREFIX):]
        self.tick(monotonic())
        if op == "back":
            self.close()
        elif self.source and not self.sent:
            self.error = ""
            try:
                if op in ("slot", "name"):
                    self.field, self.fresh = op, True
                elif op in ("erase", "clear"):
                    self.fresh = op == "clear"
                    self._type("")
                elif op in ("prevstep", "nextstep"):
                    self.step = (self.step + (1 if op == "nextstep" else -1)) % len(self.cycle.steps)
                elif op == "upper":
                    self.upper = not self.upper
                elif op == "accent":
                    self.accent = not self.accent
                elif op.startswith("char:") and len(op) == 6 and op[-1].isprintable():
                    self._type(op[-1])
                elif op in ("read", "next"):
                    n = self.slot_number()
                    if n and (op == "read" or n < pools.LAST):
                        self._request(n + int(op == "next"), suggest=op == "next")
                elif op == "save":
                    self._store()
            except ValueError as exc:
                self.error = str(exc)
                if op.startswith("char:"):
                    self.invalid[self.field] = self.error
            self.serial += 1
            self.v.request()
        return True

    def key(self, event):
        if self.v.modal != MODAL or not self.source:
            return "break"
        key = event.keysym.lower()
        if key in ("escape", "f12"):
            return self.back()
        if key in ("tab", "iso_left_tab"):
            op = "slot" if self.field == "name" else "name"
        elif key in ("backspace", "delete"):
            op = "erase"
        elif key in ("return", "kp_enter"):
            op = "save" if self.status()[1] else "read"
        elif event.char and event.char.isprintable():
            op = "char:"+event.char
        else:
            return "break"
        self.action(PREFIX+op)
        return "break"

    def draw(self, p, box):
        if self.v.modal != MODAL or not self.source:
            return
        self.drawn = self._intent()
        x, y, r, b = box
        p.region("blank", box)
        p.box(*box, BLACK)
        if r-x < 480 or b-y < 205:
            self.drawn = None
            p.button(box, PREFIX+"back", "Store   ·   Agrandir le pupitre   ·   Fermer", fg=YELLOW)
            return
        w, h = min(1120*p.scale, r-x-8), min(580*p.scale, b-y-8)
        x, y = (x+r-w)/2, (y+b-h)/2
        r, b, mid, row = x+w, y+h, x+.385*w, h/9
        size = min(16, max(10/p.scale, min(w/58, row*.4)/p.scale))

        def text(a, t, z, label, color=WHITE, bold=False):
            p.txt((a+z)/2, t, label, color, size, bold=bold, width=z-a-10)

        def btn(rect, op, label, on=False, tip=""):
            enabled = op and (not self.sent or op == "back")
            p.button(rect, PREFIX+op if enabled else "blank", label,
                     fg=BLACK if enabled and on else WHITE if enabled else DIM, tip=tip, size=size,
                     bg=YELLOW if enabled and on else None, bold=on)

        p.box(x, y, r, y+row, BAR)
        heading = "Store   /   Phaser   →   Preset   ·   Effets" if self.plan else "Store   /   Phaser 1D   →   Preset 1   ·   Dimmer"
        p.txt(x+12, y+row/2, heading,
              YELLOW, size+1, "w", True, w-row-22)
        btn((r-row, y, r, y+row), "back", "×")
        d, t = self.draft, y+row
        p.box(x, t, mid, b-2*row, DARK)
        a, z = x+13, mid-13
        top, bottom = t+12, t+2*row-6
        p.box(a, top, z, bottom, "#091822")
        for frac in (.25, .5, .75):
            pos = a+(z-a)*frac
            p.line(pos, top, pos, bottom, color="#30628a")
        shades = {"R": "#ff6558", "G": "#51da90", "B": "#6b93ff", "TILT": YELLOW, "ZOOM": WHITE}
        for axis, path in self.paths:
            pts = []
            for frac, value in path:
                pts.extend((a+frac*(z-a), bottom-(bottom-top)*value/65535))
            p.line(*pts, color=shades.get(axis, CYAN), w=2)
        s = self.cycle.steps[self.step]
        if self.plan:
            plan = self.plan
            axes = " + ".join(axis.attr for axis in self.axes)
            timing = axes+"   ·   "+effect_catalog.effect_timing(
                effect_catalog.EFFECT_MODES[plan.mode], plan.period_ms)
            group = f"XGroup {plan.groups}" if plan.groups else "Sélection"
            placement = f"{group}   ·   {plan.count} rangs   ·   Phase {self.axes[0].phase}°"
            if plan.reverse:
                placement += "   ·   Inversé"
            levels = "  ".join(f"{a.attr} {a.steps[self.step].level}" for a in self.axes)
        else:
            timing = f"{d.clock}   ·   {d.period} ms par tour à 100 %"
            placement = f"Phase {d.phase}°   ·   +{d.spread}° par rang"
            levels = f"DIM {s.level}   ·   {pattern.SHAPES[s.shape]}"
        text(x, t+2.4*row, mid, timing, CYAN, True)
        text(x, t+3*row, mid, placement, SOFT)
        text(x, t+3.8*row, mid, levels, WHITE, True)
        text(x, t+4.45*row, mid, f"Fixe {s.hold} ms   ·   Fondu {s.fade} ms", SOFT)
        btn((x, t+5*row, x+(mid-x)*.25, t+6*row), "prevstep", "◀", tip="Pas précédent")
        text(x+(mid-x)*.25, t+5.5*row, mid-(mid-x)*.25, f"Pas {self.step+1} / {len(self.cycle.steps)}")
        btn((mid-(mid-x)*.25, t+5*row, mid, t+6*row), "nextstep", "▶", tip="Pas suivant")

        edge = mid+(r-mid)*.3
        btn((mid, t, edge, t+row), "slot", "Case  "+self.address+(self.slot or "_"), self.field == "slot")
        name = self.name or "Sans nom"
        face = p.face(size, True)
        while name and face.measure("Nom   …"+name) > r-edge-10:
            name = name[1:]
        label = ("…" if self.name and name != self.name else "")+name
        btn((edge, t, r, t+row), "name", "Nom   "+label, self.field == "name", self.name)

        def keys(j, items):
            dx = (r-mid)/len(items)
            for i, (op, label, *flags) in enumerate(items):
                btn((mid+i*dx, t+j*row, mid+(i+1)*dx, t+(j+1)*row), op, label, *flags)

        if self.field == "slot":
            for j, digits in enumerate(("789", "456", "123"), 1):
                keys(j, [("char:"+c, c) for c in digits])
            keys(4, [("clear", "CE"), ("char:0", "0"), ("erase", "⌫")])
            text(mid, t+5.5*row, r, "Cases E.1 à E.65 535 dans Preset → Effets" if self.plan else
                 "Numéros 1 à 65 535 partagés entre toutes les familles", SOFT)
        else:
            abc = typing.LAYOUTS["Français"]
            letters = typing.LETTERS if self.accent else (*abc[:2], "wxcvbn-_/+")
            for j, chars in enumerate(("1234567890", *letters), 1):
                glyphs = (ch.upper() if self.upper and len(ch.upper()) == 1 else ch for ch in chars)
                keys(j, [("char:"+ch, ch) for ch in glyphs])
            keys(5, [("upper", "Maj", self.upper), ("accent", "é à ç", self.accent),
                     ("char: ", "Espace"), ("erase", "⌫"), ("clear", "CE")])

        status, free = self.status()
        n = self.slot_number()
        color = ORANGE if self.error else GREEN if free else SOFT
        text(x, b-1.5*row, edge, "Attente du moteur…" if self.sent else self.error or status, color, True)
        btn((edge, b-2*row, r, b-row), "next" if n and n < pools.LAST and not self.read else "",
            "Libre suivante  ▶", tip="Proposer la première case libre parmi les 48 suivantes")
        btn((x, b-row, x+w*.2, b), "back", "Fermer" if self.sent else "Annuler")
        text(x+w*.2, b-row/2, edge, "Sans restitution   ·   1 Undo", SOFT)
        if n and not (self.page and self.page[1] <= n < self.page[2]):
            btn((edge, b-row, r, b), "" if self.read else "read", "Vérifier la case")
        else:
            btn((edge, b-row, r, b), "save" if free else "", f"Store   {self.address}{n}" if n else "Store",
                free, "Enregistrer le Phaser sans l’appliquer à la sélection")
