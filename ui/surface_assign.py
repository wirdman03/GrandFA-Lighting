"""Assign menu for the on-screen playback bank. Only confirmed object edits can reach the engine."""

import time

if __package__:
    from . import surface_cue_number as cue_ids
    from . import surface_handles as handles, wing_guard as guard
    from .surface_paint import BLACK, BAR, DARK, DIM, KEY, LINE, SOFT, WHITE, GREEN, RED, ORANGE, YELLOW
else:
    import surface_cue_number as cue_ids
    import surface_handles as handles
    import wing_guard as guard
    from surface_paint import BLACK, BAR, DARK, DIM, KEY, LINE, SOFT, WHITE, GREEN, RED, ORANGE, YELLOW


LABELS = {
    "off": "Off",
    "solo": "Solo",
    "go": "Go+",
    "flash": "Flash",
    "temp": "Temp",
    "start": "Goto",
    "pause": "Pause",
    "back": "Go−",
    "": "Empty",
}
TINT = "#ffaeb2"
LIMIT = 2.5


def catalog():
    if __package__:
        from . import surface_assign_data as pages
    else:
        import surface_assign_data as pages
    return pages


def key_name(slot, row):
    # La somme ne désigne une touche sans ambiguïté que sur les voies 1 à 99.
    return str(slot + row) if slot < 100 else f"{slot} / {row}"


def target(strip):
    return strip.target if strip else None


def binding(bank, slot):
    index = slot - bank.first_slot
    if not 0 <= index < len(bank.strips):
        raise ValueError("Case hors de la fenêtre.")
    return bank.strips[index]


class Assign:
    def __init__(self, play):
        self.play = play
        self.v = play.v
        self.path = self.v.screen.views.path.with_name("surface-handles.json")
        self.book = None
        self.error = ""
        self.serial = 0
        self.reload_pending = False
        self.reset()

    def reset(self):
        self.marking = False
        self.identity = self.source = self.profile = self.draft = None
        self.review = self.read = self.page = self.sent = None
        self.temp_text = None
        self.temp_replace = False
        self.note = self.search = ""
        self.slot = self.seq = 0
        self.row = 200
        self.tab = "object"
        self.serial += 1
        if self.reload_pending:
            self.load()
        if getattr(self.v, "modal", None) == "assign":
            self.v.modal = None
            self.v.request()

    def load(self):
        self.error = ""
        try:
            if self.path != self.v.screen.views.path.with_name("surface-handles.json"):
                raise ValueError("Le chemin du pupitre a changé.")
            # Conserver l’identité du dossier lors d’une relecture automatique.
            source = self.book if self.reload_pending and self.book else handles.SurfaceHandles(self.path)
            self.book = source.load()
        except (ValueError, OSError) as exc:
            self.book = None
            self.error = "Touches indisponibles · " + str(exc)
        self.reload_pending = False
        self.serial += 1

    def notify_views(self):
        """Une touche locale publiée concerne les autres vues du même dossier."""
        hub = getattr(self.v, "displays", None)
        for view in hub.all() if hub else ():
            if view is self.v or view.play.editor.path != self.path:
                continue
            peer = view.play.editor
            peer.reload_pending = True
            if view.modal == "assign":
                # Ne pas substituer la nouvelle génération à celle d'un brouillon.
                peer.notice("Touches modifiées ailleurs · Relire")
            else:
                peer.load()
            # Aucune annulation d'un contact parti : son UP reste attribué.
            view.play.invalidate_pads()

    def read_profile(self, slot, strip):
        if self.book is None:
            return None
        return self.book.recall(self.play.bank.page, slot, target(strip))

    def visible(self):
        return self.v.modal == "assign" and self.v.active and not self.v.guard.active

    def context(self, slot):
        ctl = self.play
        if ctl.allowed() and ctl.wanted():
            b = ctl.bank
            if not b.first_slot <= slot < b.first_slot + len(b.strips):
                return None
            return (self.v.desk.proc, b.wing, b.page, b.revision, slot, target(binding(b, slot)))
        return None

    def current(self):
        return self.visible() and self.identity is not None and self.context(self.slot) == self.identity

    def change(self):
        self.serial += 1
        self.v.request()

    def notice(self, message):
        self.note = message
        self.change()

    def arm(self):
        if self.v.modal or self.v.guard.active or self.play.moving():
            return
        if not self.play.wanted():
            self.v.action("rail:Playbacks")
        if self.play.wanted():
            self.marking = not self.marking
            self.change()

    def open(self, slot, row=200):
        ctl = self.play
        if self.v.modal or ctl.moving() or not ctl.wanted() or not ctl.allowed():
            return
        self.reset()
        self.load()
        self.v.modal = "assign"
        try:
            self.select(slot)
            self.row = row
        except (ValueError, OSError) as exc:
            self.draft = None
            self.identity = None
            self.notice(str(exc))
        self.v.canvas.focus_set()

    def select(self, slot):
        addr = self.context(slot)
        if addr is None:
            raise ValueError("Relire la page avant de choisir une voie.")
        self.slot, self.identity = slot, addr
        self.source = binding(self.play.bank, slot)
        self.profile = self.read_profile(slot, self.source)
        self.review = self.read = self.draft = self.page = None
        self.temp_text = None
        self.note = self.search = ""
        self.row = 200
        self.seq = 0
        if self.profile and (self.source or self.profile.locked):
            self.draft = self.book.draft(addr[2], slot, addr[-1])
            self.tab = "handle"
            if self.profile.stale:
                self.note = (
                    "Autre cible · Les fonctions personnalisées de "
                    + self.profile.saved_target
                    + " sont écartées."
                )
        else:
            self.tab = "object"
            if self.profile:
                self.fetch()
        self.change()

    def fetch(self, seq=0, start=1):
        if not self.current() or self.sent:
            raise ValueError("Relever à nouveau la page.")
        self.note = self.search = ""
        self.tab = "object"
        self.seq = seq
        self.page = None
        args = guard.request(), seq, start
        self.read = None
        if self.v.desk.poll_display(catalog().request(*args)):
            self.read = (time.monotonic(), args)
        else:
            self.note = "Lecture du catalogue impossible · Relire"
        self.change()

    def receive(self, line):
        if line.startswith(("OK ASSIGNLIST ", "ERR ASSIGNLIST ")):
            if not self.read or line.split(" ", 3)[2] != "#" + str(self.read[1][0]):
                return True
            then, args = self.read
            self.read = None
            if not self.visible():
                return True
            if not self.current() or not 0 <= time.monotonic() - then < LIMIT:
                self.notice("Page périmée · Relire")
                return True
            try:
                data = catalog().parse(line, *args)
                if data.revision != self.identity[3]:
                    raise ValueError
            except ValueError:
                self.notice("Catalogue indisponible ou modifié · Relire")
            else:
                self.page = data
                self.change()
            return True
        if self.sent and guard.receipt(line) == self.sent[0]:
            tag, begin, new, _ = self.sent
            verb = "OK UNASSIGN " if new is None else "OK ASSIGN "
            if not self.visible():
                self.sent = None
            elif line.startswith(verb):
                self.sent = tag, begin, new, True
                self.play.next = 0
                self.v.request()
            else:
                self.sent = None
                self.identity = None
                self.notice("Modification non confirmée · Vérifier la cible avant de continuer.")
        return False

    def tick(self, now):
        if not self.visible():
            return
        if self.temp_text is not None and not self.current():
            self.temp_text = None
            self.notice("Réglage Temp interrompu · Relire")
        if self.read and now - self.read[0] >= LIMIT:
            self.read = None
            self.notice("Délai dépassé · Relire le catalogue")
        if self.sent:
            _, begin, new, ack = self.sent
            latest = self.context(self.slot)
            before = self.identity
            if ack and latest and latest[:3] == before[:3] and latest[3] > before[3] and latest[-1] == new:
                self.sent = None
                try:
                    self.select(self.slot)
                    self.notice("Affectation relue" if new else "Affectation retirée")
                except (ValueError, OSError) as exc:
                    self.identity = None
                    self.notice(str(exc))
            elif now - begin >= LIMIT:
                self.sent = None
                self.identity = None
                self.notice("Confirmation incomplète · Relire avant de continuer")

    def stage(self, kind, value):
        if not self.current() or self.book is None:
            raise ValueError("Lecture modifiée · Relire")
        self.book.check()
        if kind == "object":
            if self.profile.locked:
                raise ValueError("Déverrouiller cette voie dans Handle.")
            if value == self.identity[-1]:
                raise ValueError("Cette cible est déjà affectée.")
        self.read = None
        self.review = (kind, value)
        self.note = ""
        self.change()

    def commit(self):
        if not self.review:
            return
        kind, value = self.review
        self.review = None
        self.change()
        if not self.current() or self.book is None:
            raise ValueError("La page ou la cible a changé · Relire")
        self.book.check()
        if kind == "handles":
            if value is not self.draft:
                raise ValueError("Brouillon modifié.")
            try:
                self.book.save(value, self.identity[2], self.slot, self.identity[-1])
            except (ValueError, OSError):
                # Une erreur de confirmation peut suivre le remplacement du fichier.
                try:
                    self.book.check()
                except (ValueError, OSError):
                    self.reload_pending = True
                    self.notify_views()
                raise
            self.notify_views()
            self.select(self.slot)
            self.notice("Touches enregistrées sur ce poste")
            return
        if self.profile.locked:
            raise ValueError("Affectation verrouillée.")
        cmd = self.play.rights.assign(self.slot, value)
        self.sent = (int(cmd.split()[2]), time.monotonic(), value, False)
        self.play.next = 0
        self.note = ""
        if self.v.desk.dispatch(cmd) is False:
            self.sent = None
            self.identity = None
            raise ValueError("Envoi non confirmé · Relire la page.")

    def cancel(self):
        if self.marking:
            self.marking = False
            self.change()
        if self.temp_text is not None:
            self.temp_text = None
            self.notice("Réglage Temp interrompu")
        if self.review:
            self.review = None
            self.notice("Confirmation interrompue")

    def back(self):
        if self.temp_text is not None:
            self.temp_text = None
            self.change()
        elif self.review:
            self.review = None
            self.change()
        elif self.tab == "object" and self.seq and not self.sent and self.current():
            self.fetch()
        else:
            self.reset()
        return "break"

    def valid_time(self):
        value = self.temp_text
        return bool(value and value.isascii() and value.isdecimal()
                    and len(value) <= 5 and int(value) <= handles.MAX_OFF_MS)

    def edit_time(self, op):
        if op == "temp.cancel" or not self.current():
            self.back()
            return
        if op == "temp.ok":
            if not self.valid_time():
                return
            self.draft = self.draft.with_off_ms(int(self.temp_text))
            self.temp_text = None
        elif op == "temp.clear":
            self.temp_text = ""
        elif op == "temp.erase":
            self.temp_text = "" if self.temp_replace else self.temp_text[:-1]
        elif op.startswith("temp.") and len(op) == 6 and op[-1] in "0123456789-+.,":
            # Conserver le premier caractère en excès pour refuser une durée tronquée.
            value = "" if self.temp_replace or self.temp_text == "0" else self.temp_text
            self.temp_text = (value + op[-1])[:6]
        else:
            return
        self.temp_replace = False
        self.change()

    def route(self, op):
        if op == "close":
            self.reset()
            return
        if self.sent:
            return
        if self.review:
            if op == "apply":
                self.commit()
            elif op == "cancel":
                self.back()
            return
        if self.temp_text is not None:
            self.edit_time(op)
            return
        if op == "reload":
            self.load()
            self.select(self.slot)
            return
        if not self.current() or self.book is None:
            raise ValueError("Page modifiée · Relire")
        draft = self.draft
        if op == "object":
            if draft and draft.dirty:
                raise ValueError("Enregistrer les touches ou annuler les changements.")
            self.fetch()
        elif op == "handle" and draft:
            self.tab = "handle"
            self.read = None
            self.note = ""
        elif op == "prev" or op == "next":
            if self.page and (start := self.page.previous if op == "prev" else self.page.next):
                self.fetch(self.seq, start)
        elif op == "delete" and self.source:
            self.stage("object", None)
        elif op == "jump" and self.search:
            if self.seq:
                self.fetch(self.seq, cue_ids.parse_input(self.search))
            elif (self.search.isascii() and self.search.isdecimal() and len(self.search) <= 5
                  and not self.search.startswith("0") and int(self.search) <= 65535):
                self.fetch(0, int(self.search))
            else:
                raise ValueError("Sequence attend un entier de 1 à 65535.")
        elif op.startswith("item.") and self.page:
            # Match the whole canonical hit key. item.1.2 must never route to item.1.
            chosen = op.removeprefix("item.")
            entry = next((e for e in self.page.entries if str(e.id) == chosen), None)
            if not entry:
                raise ValueError("Objet absent.")
            if self.seq:
                self.stage("object", f"{self.seq}:{entry.id}")
            elif entry.count:
                self.fetch(entry.id, entry.first)
            else:
                self.note = "Séquence vide"
        elif op.startswith("pad."):
            _, slot, row = op.split(".")
            if int(slot) != self.slot:
                if draft and draft.dirty:
                    raise ValueError("Enregistrer les touches ou annuler les changements.")
                self.select(int(slot))
            self.row = int(row)
        elif self.tab == "handle" and draft:
            if op.startswith("role."):
                self.draft = draft.assign(self.row, op[5:])
            elif op == "offtime" and "temp" in draft.roles and not (draft.locked or self.profile.locked):
                self.temp_text, self.temp_replace = str(draft.off_ms), True
            elif op == "defaults":
                self.draft = draft.defaults()
            elif op == "undo":
                self.select(self.slot)
            elif op == "lock":
                self.draft = draft.lock(not draft.locked)
            elif op == "save" and draft.dirty:
                self.stage("handles", draft)
        self.change()

    def region(self, op):
        return f"assign:{self.serial}:{op}"

    def action(self, key):
        if not key.startswith("assign:"):
            return False
        if self.visible() and key.startswith(self.region("")):
            try:
                self.note = ""
                self.route(key.split(":", 2)[2])
            except (ValueError, OSError) as exc:
                self.notice(str(exc))
        return True

    def key(self, event):
        key = event.keysym.lower()
        if key == "escape":
            self.back()
        elif self.temp_text is not None:
            key = key.removeprefix("kp_")
            op = {
                "return": "ok", "enter": "ok", "backspace": "erase", "delete": "clear",
                "minus": "-", "subtract": "-", "plus": "+", "add": "+",
                "decimal": ".", "period": ".", "comma": ",",
            }.get(key, key if len(key) == 1 else None)
            if op:
                self.action(self.region("temp." + op))
        elif self.review:
            if key in ("return", "kp_enter"):
                self.action(self.region("apply" if event.state & 4 else "cancel"))
        elif self.tab == "object" and not self.sent:
            digit = key.removeprefix("kp_")
            if key in ("return", "kp_enter"):
                self.action(self.region("jump"))
            elif key == "backspace":
                self.search = self.search[:-1]
                self.change()
            elif key in ("period", "kp_decimal", ".") or (digit in "0123456789" and len(digit) == 1):
                # Keep the tenth character so an over-precise number fails at
                # confirmation instead of silently opening a different page.
                if len(self.search) < 10:
                    self.search += digit if len(digit) == 1 else "."
                    self.change()
        return "break"

    def draw(self, p, box):
        Dialog(self, p, box).draw()


class Dialog:
    def __init__(self, editor, p, box):
        self.e = editor
        self.p = p
        self.s = p.scale
        x, y, r, b = box
        self.box = box
        w = min(r - x - 7 * self.s, 1030 * self.s)
        h = min(b - y - 8 * self.s, 540 * self.s if editor.tab == "handle" else 630 * self.s)
        self.bounds = ((r + x - w) / 2, (b + y - h) / 2, (r + x + w) / 2, (b + y + h) / 2)
        self.live = editor.current() and not editor.sent and editor.book is not None

    def button(self, rect, op, label, on=False, enabled=True, detail="", ink=WHITE, tip=None, back=None):
        p = self.p
        x, y, r, b = rect
        w = r - x
        h = b - y
        hover = op and self.e.v.focused and self.e.v.focused[0] == self.e.region(op)
        fill = ("#575763" if on or hover else back or KEY) if enabled else DARK
        p.bevel(x + 1, y + 1, r - 1, b - 1, fill, 3, YELLOW if hover else "#151519")
        color = (YELLOW if on else ink) if enabled else DIM
        if detail and h * 0.40 < p.face(14, True).metrics("linespace"):
            merged = f"{label}   {detail}"
            size = 14 if p.face(14, True).measure(merged) <= w - 6 else 12
            p.txt((x + r) / 2, y + h / 2, merged, color, size, bold=True, width=w - 6)
            p.region(self.e.region(op) if op and enabled else "blank", rect, tip or merged)
            return
        p.txt((x + r) / 2, y + h * (0.34 if detail else 0.5), label, color, 14, bold=True, width=w - 6)
        if detail:
            p.txt((x + r) / 2, y + h * 0.74, detail, SOFT if enabled else DIM, 12, width=w - 6)
        p.region(self.e.region(op) if op and enabled else "blank", rect, tip or label)

    def draw(self):
        e, p, s = self.e, self.p, self.s
        x, y, r, b = self.bounds
        w, h = r - x, b - y
        p.region("blank", self.box)
        p.bevel(x - 5, y - 5, r + 5, b + 5, BLACK, 4)
        p.box(x, y, r, b, "#1e1e24", "#72727f", 1)
        head = min(h * 0.13, 47 * s)
        nav = min(w * 0.142, 127 * s)
        bar = min(h * 0.12, 46 * s)
        p.box(x + 1, y + 1, r - 1, y + head, BAR)
        p.icon("wing", x + 19 * s, y + head / 2, 19 * s, WHITE)
        p.txt(
            x + 36 * s,
            y + head / 2,
            f"Assign    Executor {key_name(e.slot, e.row)}",
            WHITE,
            16,
            "w",
            True,
            width=w * 0.39,
        )
        right = r
        for key, name, unit, state, enabled in (
            ("close", "×", 50, False, True),
            ("reload", "Relire", 76, False, not e.sent),
            (
                "lock",
                "Lock Executor",
                136,
                e.draft and e.draft.locked,
                self.live and e.tab == "handle" and e.draft,
            ),
        ):
            a = right - min(w * 0.161, unit * s)
            self.button((a, y, right, y + head), key, name, on=state, enabled=bool(enabled))
            right = a
        if e.identity:
            p.txt(
                right - 12 * s,
                y + head / 2,
                f"Page {e.identity[2]}    ·    Wing {e.identity[1]}",
                SOFT,
                13,
                "e",
                width=max(1, right - x - w * 0.42 - 22 * s),
            )
        y += head + 2 * s
        b -= bar
        p.box(x + 1, y, x + nav, b, BAR)
        step = min(64 * s, (b - y) * 0.22)
        for j, (op, label) in enumerate((("object", "Object"), ("handle", "Handle"))):
            t = y + j * step
            self.button(
                (x + 1, t, x + nav - 2, t + step),
                op,
                label,
                e.tab == op,
                self.live and (op == "object" or e.draft),
            )
            if e.tab == op:
                p.box(x + 2, t + 2, x + 6 * s, t + step - 2, "#986bd3")
        if e.profile:
            status = "Locked" if e.profile.locked else "Sequence" if e.source else "Empty"
            p.txt(x + nav / 2, b - 42 * s, status, YELLOW if e.profile.locked else SOFT, 13, width=nav - 6)
            if e.source:
                p.txt(x + nav / 2, b - 21 * s, e.source.target, WHITE, 14, bold=True, width=nav - 8)
        area = (x + nav + 4 * s, y, r - 3 * s, b - 2 * s)
        if e.tab == "handle" and e.draft is not None:
            self.handle(area)
        else:
            self.objects(area)
        p.box(x + 1, b, r - 1, b + bar - 1, OFFBAR)
        msg = e.error or e.note
        ink = ORANGE if msg else SOFT
        if e.sent:
            msg = "Relecture de la cible…" if e.sent[3] else "En attente du moteur…"
        elif not self.live and not msg:
            msg, ink = "Nouvelle lecture requise · Relire", ORANGE
        elif not msg:
            msg = (
                "Sélectionner une touche puis une fonction"
                if e.tab == "handle"
                else "Choisir une séquence, puis une cue"
            )
        p.txt(x + 12 * s, b + bar / 2, msg, ink, 13, "w", width=w - 27 * s)
        if e.review:
            self.confirm()
        elif e.temp_text is not None:
            self.offtime()

    def offtime(self):
        e, p, s = self.e, self.p, self.s
        a, t, z, edge = self.bounds
        w, h = min(430 * s, z - a), min(428 * s, edge - t)
        x, y = (a + z - w) / 2, (t + edge - h) / 2
        r, b = x + w, y + h
        p.region("blank", self.box)
        p.bevel(x - 4, y - 4, r + 4, b + 4, BLACK, 4)
        p.box(x, y, r, b, DARK, LINE)
        p.box(x, y, r, y + h * 0.13, BAR)
        p.txt(x + w / 2, y + h * 0.065, "Temp   ·   Retrait au relâchement", WHITE, 16,
              bold=True, width=w - 16)
        ok = self.live and e.valid_time()
        p.box(x + 3, y + h * 0.13, r - 3, y + h * 0.25, "#315577" if e.temp_replace else BLACK)
        p.txt(x + w / 2, y + h * 0.19, (e.temp_text or "—") + " ms", WHITE if ok else ORANGE,
              21, bold=True, width=w - 20)
        p.txt(x + w / 2, y + h * 0.30, "0 à 60 000 ms   ·   0 = retrait immédiat",
              SOFT if ok else ORANGE, 13, width=w - 20)
        dx, dy = w / 4, h * 0.65 / 4
        for i, digit in enumerate("7894561230"):
            col, row = i % 3, i // 3
            x0, y0 = x + col * dx, b - (4 - row) * dy
            self.button((x0, y0, x0 + dx, y0 + dy), "temp." + digit, digit, enabled=self.live)
        for row, (op, name) in enumerate((("erase", "←"), ("clear", "Effacer"), ("cancel", "Annuler"))):
            y0 = b - (4 - row) * dy
            self.button((r - dx, y0, r, y0 + dy), "temp." + op, name)
        self.button((x + dx, b - dy, r, b), "temp.ok", "Valider le retrait", enabled=ok, back="#2b5332")

    def handle(self, box):
        x, y, r, b = box
        p, s, e = self.p, self.s, self.e
        w = r - x
        h = b - y
        first = e.identity[1] * 15 - 14
        first += ((e.slot - first) // 5) * 5
        width = min(w * 0.57, (b - y) * 1.34)
        cell = width / 5
        high = (h - min(h * 0.12, 42 * s)) / 4
        changeable = self.live and not e.draft.locked and not e.profile.locked
        line = max(p.face(13).metrics("linespace"), p.face(12, True).metrics("linespace"))
        small = high < 3 * line + 6
        for j, row in enumerate(handles.ROWS):
            for col in range(5):
                slot = first + col
                current = slot == e.slot and row == e.row
                a = x + col * cell
                t = y + j * high
                z = a + cell
                edge = t + high
                strip = binding(e.play.bank, slot) if self.live else None
                profile = e.draft if slot == e.slot else e.read_profile(slot, strip) if self.live else None
                role = profile.role(row) if profile else ""
                p.bevel(
                    a + 2,
                    t + 2,
                    z - 2,
                    edge - 2,
                    "#545462" if current else "#292930" if strip else "#18181e",
                    4,
                    YELLOW if current else "#111115",
                )
                if current:
                    p.box(a + 2, t + 2, z - 2, t + 4 * s, YELLOW)
                    p.box(a + 2, t + 3, a + 4 * s, edge - 3, YELLOW)
                top = min(high * 0.29, 22 * s)
                if strip:
                    p.box(
                        a + 4 * s, t + 4 * s, z - 4 * s, t + top + 3 * s, "#c72e2d" if current else "#38383e"
                    )
                number = str(slot + row if slot < 100 else slot)
                margin = max(4, 7 * s)
                usable = cell - 2 * margin
                shown = p.face(11).measure(number)
                center = t + (high * 0.30 if small else top * 0.55 + 3 * s)
                p.txt(a + margin, center, number, WHITE if current else SOFT, 11, "w", width=usable)
                if strip:
                    if shown + 4 + p.face(11).measure(str(strip.sequence)) <= usable:
                        p.txt(z - margin, center, strip.sequence, WHITE, 11, "e")
                    if not small:
                        p.txt((a + z) / 2, t + high * 0.52, strip.name or strip.target,
                              WHITE, 12, bold=True, width=cell - 8)
                p.txt(
                    (a + z) / 2, t + high * (0.70 if small else 0.80),
                    LABELS[role] if role else "—", YELLOW if current else SOFT if role else DIM,
                    13, width=cell - 7,
                )
                if self.live:
                    p.region(
                        e.region(f"pad.{slot}.{row}"),
                        (a, t, z, edge),
                        f"Executor {key_name(slot, row)} · {LABELS[role]}"
                        + (f" · {strip.target} · {strip.name}" if strip else ""),
                    )
        t = y + high * 4
        self.button((x, t, x + width * 0.50, b), "defaults", "Defaults", enabled=bool(changeable))
        self.button(
            (x + width * 0.50, t, x + width, b), "undo", "Annuler", enabled=self.live and e.draft.dirty
        )
        a = x + width + 7 * s
        colw = (r - a) / 2
        step = high * 0.74
        p.box(a, y, r, y + step, BAR)
        label = f"Key   {key_name(e.slot, e.row)}"
        role = LABELS[e.draft.role(e.row)]
        if step * 0.40 < p.face(16, True).metrics("linespace"):
            p.txt((a + r) / 2, y + step / 2, f"{label}   ·   Press   {role}",
                  WHITE, 14, bold=True, width=2 * colw - 12 * s)
        else:
            p.txt(a + 10 * s, y + step * 0.30, label, SOFT, 13, "w", width=2 * colw - 20 * s)
            p.txt(a + 10 * s, y + step * 0.71, "Press", WHITE, 16, "w", True, width=colw - 12 * s)
            p.txt(r - 10 * s, y + step * 0.69, role, YELLOW, 16, "e", True, width=colw - 11 * s)
        rowh = (4 * high - step) / 5
        for j, op in enumerate(("go", "back", "pause", "off", "flash", "solo", "start", "", "temp")):
            xx = a + (j % 2) * colw
            yy = y + step + (j // 2) * rowh
            occupied = handles.ROWS[e.draft.roles.index(op)] if op and op in e.draft.roles else 0
            detail = "Key " + key_name(e.slot, occupied) if occupied else ""
            self.button(
                (xx, yy, xx + colw, yy + rowh),
                "role." + op,
                LABELS[op],
                op == e.draft.role(e.row),
                bool(changeable),
                detail,
            )
        temp = "temp" in e.draft.roles
        self.button(
            (a + colw, t - rowh, r, t), "offtime", "Retrait",
            enabled=bool(temp and changeable), detail=f"{e.draft.off_ms} ms" if temp else "—",
            tip="Temp · Retrait au relâchement de 0 à 60 000 ms",
        )
        self.button((a, t, r, b), "save", "Enregistrer", enabled=self.live and e.draft.dirty, ink=YELLOW)

    def objects(self, box):
        x, y, r, b = box
        p, s, e = self.p, self.s, self.e
        w, h = r - x, b - y
        top = min(h * 0.14, 48 * s)
        low = b - min(h * 0.13, 46 * s)
        step = min(w * 0.14, 116 * s)
        self.button((x, y, x + step, y + top), "object", "Sequence", on=not e.seq, enabled=self.live)
        label = f"Sequence {e.seq}" if e.seq else "Sequence Pool"
        if e.page and e.seq and e.page.name:
            label += "   " + e.page.name
        p.txt(x + step + 10 * s, y + top / 2, label, WHITE, 14, "w", True, width=w - step * 2 - 24 * s)
        self.button(
            (r - step, y, r, y + top),
            "jump",
            "ID  " + (e.search or "…"),
            enabled=self.live and bool(e.search),
        )
        y += top + 2
        p.box(x, y, r, low, BLACK)
        if e.page is not None:
            cols = 8
            for i in range(32):
                dx = (r - x) / cols
                dy = (low - y) / 4
                a = x + i % cols * dx
                t = y + i // cols * dy
                z = a + dx
                end = t + dy
                if i >= len(e.page.entries):
                    p.bevel(a + 1, t + 1, z - 1, end - 1, "#101015", 3, "#232328")
                    continue
                item = e.page.entries[i]
                chosen = (
                    e.source
                    and item.id == (e.source.cue if e.seq else e.source.sequence)
                    and (not e.seq or e.seq == e.source.sequence)
                )
                playing = e.page.active == item.id if e.seq else bool(item.active)
                label = item.name or ("Cue " if e.seq else "Sequence ") + str(item.id)
                info = (
                    ("Live" if playing else "")
                    if e.seq
                    else (
                        f"Cue {item.active}"
                        if playing
                        else f"{item.count} cue" + ("s" if item.count != 1 else "")
                    )
                )
                ok = self.live and not e.profile.locked and (e.seq or item.count)
                p.bevel(
                    a + 1,
                    t + 1,
                    z - 1,
                    end - 1,
                    "#575763" if chosen else KEY,
                    3,
                    YELLOW if chosen else "#16161b",
                )
                p.box(a + 3, t + 1, z - 3, t + 3 * s, GREEN if playing else "#9678d5")
                p.txt(a + 5 * s, t + 6 * s, item.id, WHITE if chosen else SOFT, 11, "nw", width=dx - 9)
                p.txt((a + z) / 2, t + dy * 0.52, label, WHITE if ok else DIM, 13, bold=True, width=dx - 6)
                if info:
                    p.txt((a + z) / 2, t + dy * 0.80, info, GREEN if playing else DIM, 11, width=dx - 5)
                if ok:
                    p.region(e.region("item." + str(item.id)), (a, t, z, end), label)
        if not e.page or not e.page.entries:
            msg = "Lecture…" if e.read else "Aucune cue" if e.seq else "Aucune séquence"
            p.txt((x + r) / 2, (y + low) / 2, msg, SOFT, 16, width=w - 10)
        self.button(
            (x, low, x + step, b),
            "delete",
            "Remove",
            enabled=bool(self.live and e.source and not e.profile.locked),
            ink=RED,
        )
        if e.page:
            p.txt(
                x + step + 12 * s,
                (low + b) / 2,
                f"{e.page.total}   ·   ID {e.page.start}",
                SOFT,
                13,
                "w",
                width=w - 3 * step - 18 * s,
            )
        for i, (op, label) in enumerate((("prev", "◀"), ("next", "▶"))):
            a = r - (2 - i) * step
            self.button(
                (a, low, a + step, b),
                op,
                label,
                enabled=bool(self.live and e.page and (e.page.previous if not i else e.page.next)),
            )

    def confirm(self):
        e, p, s = self.e, self.p, self.s
        x, y, r, b = self.bounds
        w, h = min(r - x - 16 * s, 555 * s), min(b - y - 12 * s, 250 * s)
        x, y = (x + r - w) / 2, (y + b - h) / 2
        r = x + w
        b = y + h
        kind, value = e.review
        p.region("blank", self.box)
        p.bevel(x - 5, y - 5, r + 5, b + 5, BLACK, 4)
        p.box(x, y, r, b, DARK, LINE)
        p.box(x, y, r, y + h * 0.23, BAR)
        p.txt(
            x + 16 * s,
            y + h * 0.115,
            f"Assign  ·  Page {e.identity[2]}  ·  Executor {key_name(e.slot, e.row)}",
            WHITE,
            16,
            "w",
            True,
            width=w - 32 * s,
        )
        if kind == "handles":
            note = "Touches de ce poste   ·   " + ("Verrouillé" if value.locked else "Déverrouillé")
            if "temp" in value.roles:
                note += f"   ·   Retrait Temp {value.off_ms} ms"
            caption = "    ".join(
                f"{e.slot+row if e.slot < 100 else row} {LABELS[role]}" for row, role in zip(handles.ROWS, value.roles)
            )
        else:
            note = "Modifier la cible du spectacle"
            caption = f"{e.identity[-1] or 'Empty'}    →    {value or 'Empty'}"
        p.txt((x + r) / 2, y + h * 0.37, note, SOFT, 14, width=w - 25 * s)
        p.txt((x + r) / 2, y + h * 0.53, caption, YELLOW, 16, bold=True, width=w - 24 * s)
        p.txt(
            (x + r) / 2,
            y + h * 0.67,
            "Ctrl+Entrée pour confirmer · Entrée pour annuler" if self.live else "Relecture nécessaire",
            DIM,
            12,
            width=w - 11,
        )
        self.button((x + 4, y + h * 0.76, (x + r) / 2, b - 4), "cancel", "Annuler", on=True)
        self.button(((x + r) / 2, y + h * 0.76, r - 4, b - 4), "apply", "Confirmer", enabled=self.live)


OFFBAR = "#15151a"
