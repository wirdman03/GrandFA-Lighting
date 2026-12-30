"""Éditeur de phasers de la surface. Dessin et brouillons locaux, envoi sur revue."""
from collections import deque
from dataclasses import dataclass, replace
from math import cos, hypot, sin, tau
import time

if __package__:
    from . import effect_motion, gridview, motion, motion_points, pattern, profiles, surface_data
    from .surface_effects import Effects
    from .surface_phaser_store import PresetStore, storable
    from .surface_paint import (BAR, BLACK, CYAN, DARK, DIM, GREEN, ORANGE,
                                RED, SOFT, WHITE, YELLOW)
else:
    import effect_motion
    import gridview
    import motion
    import motion_points
    import pattern
    import profiles
    import surface_data
    from surface_effects import Effects
    from surface_phaser_store import PresetStore, storable
    from surface_paint import (BAR, BLACK, CYAN, DARK, DIM, GREEN, ORANGE,
                               RED, SOFT, WHITE, YELLOW)


PREFIX = "phase:"
POINT = motion_points.Point
U32 = pattern.U32
ATTRIBUTES = surface_data.ATTRS + tuple(a for a in profiles.ATTRIBUTES if a not in surface_data.ATTRS)
INSTRUMENT = "#091822"
GRID = "#1a3a54"
STRONG = "#30628a"


def clamp(n, lo, hi):
    return max(lo, min(hi, n))


def model(name, relative):
    if name in pattern.MODELS:
        return tuple(POINT(s.level, 0, s.hold, s.fade, s.shape)
                     for s in pattern.Pattern.model_steps(name, relative))
    if name == "Carré":
        return motion_points.Loop.starter(relative).points
    center = 0 if relative else 32768
    x, y = 18000, 13000
    if name in effect_motion.EDITOR_MODELS:
        return tuple(POINT(*row) for row in effect_motion.editor_points(name, relative))
    if name in ("Ovale", "Huit", "Huit inverse"):
        frequency = {"Huit": 2, "Huit inverse": -2}.get(name, 1)
        return tuple(POINT(center+round(x*cos(tau*i/16)),
                           center+round(y*sin(tau*i/16*frequency)), 0, 250)
                     for i in range(16))
    shapes = {"Losange": ((0, y), (x, 0), (0, -y), (-x, 0)),
              "Croisé": ((-x, y), (x, -y), (x, y), (-x, -y)),
              "Balancier": ((-x, 0), (x, 0))}
    return tuple(POINT(center+a, center+b, 0, 500, "SINE") for a, b in shapes[name])


@dataclass(frozen=True)
class Draft:
    ids: tuple
    points: tuple
    attr: str = "DIM"
    relative: bool = False
    phase: int = 0
    spread: int = 90
    clock: str = "FREE"

    def __post_init__(self):
        if (len(self.ids) not in (1, 2) or len(set(self.ids)) != len(self.ids)
                or any(type(n) is not int or not 1 <= n <= 65535 for n in self.ids)):
            raise ValueError("Numéros distincts de 1 à 65 535.")
        if self.attr not in ATTRIBUTES or self.clock not in pattern.CLOCKS:
            raise ValueError("Attribut ou horloge inconnu.")
        if any(type(n) is not int or not 0 <= n < 360 for n in (self.phase, self.spread)):
            raise ValueError("Phase et écart de 0 à 359°.")
        motion_points.Loop(self.points, self.relative)

    @property
    def xy(self):
        return len(self.ids) == 2

    @property
    def axes(self):
        return ("PAN", "TILT") if self.xy else (self.attr,)

    @property
    def layer(self):
        return "REL" if self.relative else "ABS"

    @property
    def title(self):
        return "/".join(self.axes) + " " + self.layer + " · M" + "/".join(map(str, self.ids))

    @property
    def period(self):
        return sum(p.hold+p.fade for p in self.points)

    @property
    def low(self):
        return -65535 if self.relative else 0

    def angle(self, rank):
        return (self.phase + self.spread*rank) % 360

    def cycles(self):
        return motion_points.Loop(self.points, self.relative).cycles()[:len(self.ids)]

    def path(self):
        return motion.build(motion.Spec.points(
            motion_points.Loop(self.points, self.relative), pan_id=self.ids[0],
            tilt_id=self.ids[1], phase=self.phase, spread=self.spread, clock=self.clock))

    def publication(self, reading, tag):
        """One guarded command and its exact expected reply."""
        rev = reading.grid.revision
        if rev == pattern.U64 or not reading.order:
            raise ValueError("Sélection vide ou révision épuisée.")
        if reading.ids != self.ids:
            raise ValueError("Numéros de motif modifiés.")
        if any(s.steps and s.relative != self.relative for s in reading.snapshots):
            raise ValueError("Couche occupée. Choisir un motif libre.")
        if reading.grid.blind and reading.replaced(self):
            raise ValueError("Aveugle. Choisir un motif libre.")
        if self.xy:
            path = self.path()
            reading.pair().verify(path)
            return (path.command(rev, tag),
                    f"OK MOTION #{tag} pan={self.ids[0]} tilt={self.ids[1]} revision={rev+1}")
        suffix = " REL" if self.relative else ""
        steps = " ".join(step.token() for step in self.cycles()[0].steps)
        body = (f"BATCH PATTERN {self.ids[0]}{suffix} {steps} ; "
                f"CYCLE {self.attr} {self.ids[0]} {self.phase} {self.spread} {self.clock}{suffix}")
        if len(body) > 4096:
            raise ValueError("Lot trop long. Réduire le nombre de pas.")
        return f"PATTERNEDIT {rev} {body}", f"OK {body} revision={rev+1}"


class Book:
    """One independent, undoable document per mode. A drag is one edit."""
    def __init__(self, draft):
        self.draft = draft
        self.focus = 0
        self.multi = False
        self.past, self.future = deque(maxlen=64), deque(maxlen=64)

    def set(self, draft, index=None):
        if self.draft != draft:
            self.past.append((self.draft, self.focus))
            self.future.clear()
            self.draft = draft
        self.focus = clamp(self.focus if index is None else index, 0, len(draft.points)-1)

    def recall(self, redo):
        source, dest = (self.future, self.past) if redo else (self.past, self.future)
        if source:
            dest.append((self.draft, self.focus))
            self.draft, self.focus = source.pop()
            self.multi = False


@dataclass(frozen=True)
class Reading:
    """Keep the exact selection order. Comparing dictionaries alone loses it."""
    snapshots: tuple
    timings: tuple
    grid: gridview.Snapshot
    order: tuple

    @classmethod
    def assemble(cls, ids, replies, rev):
        rows, timings = zip(*(replies[i] for i in ids))
        grid = replies[0]
        if (grid.revision != rev or grid.group or any(s.revision != rev or s.selection != len(grid.points)
                                                    or s.speeds != rows[0].speeds for s in rows)):
            raise ValueError("Révisions ou sélections différentes.")
        ranks, _ = gridview.ranks(grid.points, grid.spread)
        return cls(rows, timings, grid, tuple(ranks.items()))

    @property
    def ids(self):
        return tuple(s.ident for s in self.snapshots)

    def pair(self):
        return motion.Pair(*self.snapshots, self.grid, *self.timings)

    def check_page(self, data, draft=None):
        ranks = {ident: n for n, (ident, _) in enumerate(self.order, 1)}
        if (data is None or self.grid.revision != data.revision or self.grid.blind != data.blind
                or len(ranks) != data.selected or next(iter(ranks), 0) != data.first
                or any(f.rank != ranks.get(f.id, 0) for f in data.fixtures)):
            raise ValueError("Sélection différente de la page.")
        if draft:
            for f in data.fixtures:
                for axis in draft.axes:
                    if f.rank and axis in surface_data.ATTRS and f.values[surface_data.ATTRS.index(axis)] is None:
                        raise ValueError(f"ID {f.id} sans {axis}.")

    def replaced(self, draft):
        return tuple(old.ident for old, new in zip(self.snapshots, draft.cycles())
                     if old.steps and new.steps != old.steps)

    def speed(self, clock):
        return self.snapshots[0].speeds[int(clock[4:])-1] if clock.startswith("SYNC") else 100

    def restore(self, draft):
        if draft.ids != self.ids or not all(s.steps for s in self.snapshots):
            raise ValueError("Motif absent. Brouillon conservé.")
        settings = {}
        if draft.xy:
            pair = self.pair()
            points = motion_points.Loop.from_pair(pair).points
            timing = pair.point_timing()
            if timing:
                settings = dict(phase=timing.phase, spread=timing.spread, clock=timing.clock)
        else:
            points = tuple(POINT(s.level, 0, s.hold, s.fade, s.shape) for s in self.snapshots[0].steps)
        return replace(draft, points=points, relative=self.snapshots[0].relative, **settings)

    def verify(self, old, draft):
        if (self.grid != old.grid._replace(revision=old.grid.revision+1) or self.order != old.order
                or self.ids != draft.ids or self.snapshots[0].speeds != old.snapshots[0].speeds
                or any(s.steps != c.steps or s.relative != draft.relative
                       for s, c in zip(self.snapshots, draft.cycles()))
                or draft.xy and self.timings != (motion.Timing(draft.phase, draft.spread, draft.clock),)*2):
            raise ValueError("Ordre accepté. Relevé différent.")


def change_step(point, field, value):
    if field == "ratio":
        if not 0 <= value <= 100:
            raise ValueError("Transition de 0 à 100 %.")
        width = point.hold + point.fade
        fade = pattern.nearest(width*value, 100)
        return replace(point, hold=width-fade, fade=fade)
    return replace(point, **{field: value})


def changed(draft, index, field, value, multi=False):
    if field in ("id", "id2"):
        if field == "id2" and not draft.xy:
            raise ValueError("Aucun axe TILT")
        ids = list(draft.ids)
        ids[int(field == "id2")] = value
        return replace(draft, ids=tuple(ids))
    if field in ("phase", "spread", "clock", "attr"):
        return replace(draft, **{field: value})
    if field == "period":
        steps = pattern.resize_steps(draft.cycles()[0].steps, value, relative=draft.relative)
        return replace(draft, points=tuple(replace(p, hold=s.hold, fade=s.fade)
                                           for p, s in zip(draft.points, steps)))
    return replace(draft, points=tuple(change_step(p, field, value) if multi or i == index else p
                                       for i, p in enumerate(draft.points)))


@dataclass(frozen=True)
class Review:
    serial: int
    draft: Draft
    source: Reading
    context: tuple
    until: float


@dataclass
class Pending:
    kind: str
    draft: Draft
    context: tuple
    revision: int
    until: float
    tags: dict
    replies: dict
    previous: Reading | None = None
    ack: str = ""


class PhaseEditor:
    def __init__(self, v):
        self.v = v
        self.books = (Book(Draft((1,), model("Sinus", False))),
                      Book(Draft((2, 3), model("Losange", False))))
        self.book = self.books[0]
        self.preset = PresetStore(self)
        self.effects = Effects(self)
        self.last_effect = None
        self.diameter = self.diameter_panes = None
        self.endpoint = 0
        self.sheet = self.transition = self.adding = False
        self.serial = self.elapsed = self.last_frame = 0
        self.playing = None
        self.menu = self.drag = self.review = self.pending = self.reading = None
        self.process = None
        self.page = 0
        self.message = "Exemple local · Lire la sélection et les motifs"
        self.ink = SOFT

    @property
    def draft(self):
        return self.book.draft

    def store_preset(self, slot=None):
        """Review the current draft, or open from an explicit Dimmer pool slot."""
        return self.preset.open(slot)

    def _notice(self, text, color=SOFT):
        self.message, self.ink = text, color
        self.v.request()

    def _stop(self, reason):
        if self.menu == "diameter":
            self.diameter = self.diameter_panes = self.drag = None
        self.pending = self.review = self.reading = self.menu = None
        self._notice(reason, ORANGE)

    def reset(self):
        uncertain = self.preset.sent or self.pending and self.pending.kind in ("ack", "verify")
        self.preset.reset()
        self.drag = self.process = self.playing = None
        self._stop("Envoi interrompu · Vérifier le spectacle" if uncertain else
                   "Brouillon local · Relire après reconnexion")

    def cancel(self, full=False):
        if self.menu == "diameter":
            self.menu = self.diameter = self.diameter_panes = self.drag = None
            self._notice("Deux points annulés · Brouillon conservé")
        if self.drag:
            self.drag = None
            self.v.request()
        if full:
            if self.effects.pool_slot:
                self.effects.dismiss()
            self.preset.close()
            self.menu = None
            if self.review or self.pending and self.pending.kind in ("read", "review", "commit"):
                self.review = self.pending = None
                self._notice("Revue annulée · Aucun envoi")
            self.v.request()

    def _connected(self):
        v = self.v
        return (v.active and v.process is v.desk.proc and self.process is v.process
                and self.process is not None and not v.desk.lost and not v.desk.closing
                and self.process.poll() is None)

    def _visible(self):
        v = self.v
        return v.active and not v.modal and not v.keys and v.screen.uses("phaser")

    def _context(self):
        v = self.v
        if not self._connected() or not v.live or not self._visible():
            raise ValueError("Pupitre indisponible · Relire")
        d = v.data
        return (v.context(), v.screen.views.panes, d.revision, d.selected, d.first, d.blind,
                tuple((f.id, f.rank) for f in d.fixtures))

    def _guard(self, context, draft, now):
        if self._context() != context or self.draft != draft:
            raise ValueError("Cible ou brouillon modifié · Relire")
        if self.review and now >= self.review.until:
            raise ValueError("Revue expirée · Aucun envoi")

    def _read(self, kind, previous=None):
        if kind == "verify":
            context, rev = (), previous.grid.revision+1
        else:
            self.process = self.v.process
            context = self._context()
            rev = self.v.data.revision
        ids = self.draft.ids
        tags = {("PATTERNVIEW", f"#{next(pattern.TAGS) & U32}"): ident for ident in ids}
        tags[("GRIDVIEW", f"#{(next(gridview.REQUESTS)-1) % U32+1}")] = 0
        q = Pending(kind, self.draft, context, rev, time.monotonic()+motion.TIMEOUT, tags, {}, previous)
        self.pending = q
        self.menu = None
        self._notice("Vérification après envoi…" if kind == "verify" else "Lecture des motifs et de la sélection…")
        for (verb, token), ident in tags.items():
            if q is not self.pending:
                break
            if not self._connected():
                raise ValueError("Liaison perdue · Contrôler le spectacle")
            axis = " MOTION " + q.draft.axes[ids.index(ident)] if ident and q.draft.xy else ""
            self.v.desk.dispatch(f"{verb} {ident} {token[1:]}{axis}")

    def _accept(self, q):
        current = Reading.assemble(q.draft.ids, q.replies, q.revision)
        self.pending = None
        if q.kind == "verify":
            current.verify(q.previous, q.draft)
            self.reading = current
            self._notice("Lot appliqué · Motifs et grille vérifiés · 1 Undo", GREEN)
            return
        self._guard(q.context, q.draft, time.monotonic())
        current.check_page(self.v.data, q.draft if q.kind != "read" else None)
        self.reading = current
        if q.kind == "read":
            names = " · ".join(f"M{s.ident} {len(s.steps)} pas" if s.steps else f"M{s.ident} libre"
                               for s in current.snapshots)
            self._notice(f"{len(current.order)} ID · {names} · Brouillon conservé", GREEN)
        elif q.kind == "review":
            q.draft.publication(current, 1)  # Validate the precise lot before presenting it.
            self.serial += 1
            self.review = Review(self.serial, q.draft, current, q.context, time.monotonic()+motion.REVIEW)
            self._notice("Vérifier les cibles avant d’appliquer", YELLOW)
        elif q.kind == "commit":
            review = self.review
            if (not review or current != review.source or review.draft != q.draft
                    or review.context != q.context):
                raise ValueError("Motifs ou rangs modifiés · Aucun envoi")
            command, ack = q.draft.publication(current, next(motion.TAGS) & U32)
            self._guard(review.context, review.draft, time.monotonic())
            self.review = self.reading = None
            self.pending = Pending("ack", q.draft, q.context, q.revision,
                                   time.monotonic()+motion.TIMEOUT, {}, {}, current, ack)
            self._notice("Lot envoyé · Attente du moteur", YELLOW)
            self.v.send(command)

    def _reply(self, q, ref, line):
        ident = q.tags[ref]
        if (not line.startswith("OK ") or ident in q.replies or len(line) > (8192 if ident else 3_000_000)
                or not line.isascii() or not line.isprintable()):
            raise ValueError("Relevé incomplet ou répété · Relire")
        parts = line.split(" ")[3:]
        if ident:
            if q.draft.xy:
                axis = q.draft.axes[q.draft.ids.index(ident)]
                value, timing = motion.axis_view(parts, ident, axis)
                if timing is None:
                    raise ValueError("Affectation de l’axe absente")
            else:
                value, timing = pattern.parse_view(parts, ident), None
            q.replies[ident] = value, timing
        else:
            value = q.replies[0] = gridview.snapshot(parts, 0)
        if value.revision != q.revision:
            raise ValueError("Révision différente · Relire")
        if len(q.replies) == len(q.tags):
            self._accept(q)

    def receive(self, line):
        """Only tagged read replies are private. Write acks also belong to the desk."""
        if self.preset.receive(line):
            return True
        q = self.pending
        if not (q or self.review or self.reading):
            return False
        parts = line.split(None, 3)
        if len(parts) < 2 or parts[0] not in ("OK", "ERR"):
            return False
        ref = tuple(parts[1:3])
        ours = bool(q and ref in q.tags)
        try:
            if not self._connected():
                self.reset()
            elif q and time.monotonic() >= q.until:
                self._stop("Délai dépassé · Vérifier le spectacle")
            elif ours:
                self._reply(q, ref, line)
            elif q and q.kind == "ack" and line == q.ack:
                self._read("verify", q.previous)
            elif line.startswith("ERR commande appliquée"):
                self._stop("Commande appliquée · Vérifier la sauvegarde")
            elif q and q.kind == "ack" and (line.startswith("ERR PATTERNEDIT ")
                                            or q.draft.xy and ref == tuple(q.ack.split()[1:3])):
                self._stop("Ordre non confirmé · " + line[4:140])
            elif line.startswith(("OK RELEASE", "OK STOP ALL")):
                self.cancel(True)
            elif line.startswith("OK page="):
                expected = q.revision + int(q.kind == "ack") if q else self.reading.grid.revision
                for field in line.split():
                    if field.startswith("revision=") and pattern.number(
                            field[9:], "Révision", 0, pattern.U64) > expected:
                        self._stop("Nouvelle révision · Relire et vérifier")
                        break
            elif (parts[1] not in ("SURFACE", "GRIDVIEW", "PATTERNVIEW")
                  and gridview.edited(line.split() if parts[1] == "COLLAB" else parts)):
                self._stop("Spectacle modifié · Relire et vérifier")
        except (ValueError, OSError) as exc:
            self._stop(("Ordre à vérifier · " if q and q.kind in ("ack", "verify") else "") + str(exc))
        return ours

    def tick(self, now):
        self.preset.tick(now)
        self.effects.tick(now)
        if self.menu == "diameter" and (not self._visible() or self.diameter_panes != self.v.screen.views.panes):
            self.cancel()
        if self.drag and (not self._visible() or self.drag.panes != self.v.screen.views.panes):
            self.cancel()
        if self.process and not self._connected():
            self.reset()
            return
        q = self.pending
        try:
            if q and now >= q.until:
                self._stop("Réponse manquante · Vérifier le spectacle")
            elif self.review:
                self._guard(self.review.context, self.review.draft, now)
            elif q and q.kind not in ("ack", "verify"):
                self._guard(q.context, q.draft, now)
            elif self.reading and self.v.live and self.v.data.revision >= self.reading.grid.revision:
                if self.v.data.revision != self.reading.grid.revision:
                    self._stop("Spectacle modifié · Relire les cibles")
        except ValueError as exc:
            self._stop(str(exc))
        if self.playing is not None and self._visible() and now-self.last_frame >= .05:
            self.last_frame = now
            self.elapsed = max(0, round((now-self.playing)*1000))
            self.v.request()

    def _set(self, draft, index=None, note="Brouillon local"):
        if self.draft.ids != draft.ids:
            self.reading = None
        self.book.set(draft, index)
        self._notice(note)

    def _edit(self, key):
        d, i = self.draft, self.book.focus
        row = d.points[i]
        if key in ("undo", "redo"):
            self.book.recall(key == "redo")
            if d.ids != self.draft.ids:
                self.reading = None
            self._notice("Historique local · Aucune commande")
        elif key in ("1d", "2d"):
            self.book = self.books[int(key == "2d")]
            self.sheet = self.adding = self.transition = False
            self.reading = self.playing = None
            self.elapsed = 0
            self._notice("Brouillon local · " + self.draft.title)
        elif key in ("abs_pair", "rel_pair") and d.xy:
            self.menu, self.endpoint = "diameter", 0
            self.diameter_panes = self.v.screen.views.panes
            self.playing = None
            relative = key == "rel_pair"
            centre = 0 if relative else 32768
            half = d.period//2
            self.diameter = replace(d, relative=relative, points=(
                POINT(centre, centre, 0, half), POINT(centre, centre, 0, d.period-half)))
        elif key == "layer":
            def convert(n):
                return (n+65535)//2 if d.relative else n*2-65535
            points = tuple(replace(p, pan=convert(p.pan), tilt=convert(p.tilt) if d.xy else 0)
                           for p in d.points)
            self._set(replace(d, points=points, relative=not d.relative),
                      note="Échelle convertie · Annulation locale possible")
        elif key == "capture":
            v = self.v
            if not v.live or not v.data.first or d.relative:
                raise ValueError("Sélection active et couche ABS requises")
            if any(a not in surface_data.ATTRS or v.data.programmer[surface_data.ATTRS.index(a)] is None
                   for a in d.axes):
                raise ValueError("Valeur absente du programmeur")
            coords = [v.data.programmer[surface_data.ATTRS.index(a)] for a in d.axes]
            updated = replace(row, pan=coords[0], tilt=coords[-1] if d.xy else 0)
            self._set(replace(d, points=d.points[:i]+(updated,)+d.points[i+1:]),
                      note=f"Pas {i+1} · Programmeur ID {v.data.first} échantillonné")
        elif key == "load":
            if not self.reading or not self._connected() or not self.v.live:
                raise ValueError("Lire la sélection et les motifs")
            self.reading.check_page(self.v.data)
            self._set(self.reading.restore(d), 0, "Pas chargés · Contrôler les paramètres de phase")
        elif key == "fan":
            if not self.reading or not self.reading.order or not self.v.live:
                raise ValueError("Lire la sélection avant de répartir")
            self.reading.check_page(self.v.data)
            grid = self.reading.grid
            _, span = gridview.ranks(grid.points, grid.spread)
            n = span+1 if span > 1 or any(rank for _, rank in self.reading.order) else 1
            if n > 360:
                raise ValueError("Plus de 360 rangs · Choisir un écart")
            self._set(replace(d, spread=pattern.nearest(360, n) % 360),
                      note=f"Tour sur {n} rangs · Écart arrondi en degrés")
        elif key == "reverse":
            points = motion_points.Loop(d.points, d.relative).reversed().points
            self._set(replace(d, points=points), -i % len(points))
        elif key in ("add", "clone", "remove", "left", "right"):
            points = list(d.points)
            if key == "remove":
                points.pop(i)
            elif key in ("left", "right"):
                other = (i+(1 if key == "right" else -1)) % len(points)
                points[i], points[other] = points[other], points[i]
                i = other
            else:
                nxt = points[(i+1) % len(points)]
                if key == "add":
                    row = replace(row, pan=pattern.nearest(row.pan+nxt.pan, 2),
                                  tilt=pattern.nearest(row.tilt+nxt.tilt, 2))
                i += 1
                points.insert(i, row)
            self._set(replace(d, points=tuple(points)), i)
            self.book.multi = False
        elif key == "all":
            self.book.multi = not self.book.multi
            self._notice("Tous les pas · Réglages numériques et courbe" if self.book.multi else "Un seul pas")
        elif key == "sheet":
            self.sheet = not self.sheet
        elif key == "transition":
            self.sheet = False
            self.transition = not self.transition
        elif key == "insert":
            self.sheet = self.transition = False
            self.adding = not self.adding
            self._notice("Cliquer pour ajouter un pas" if self.adding else "Déplacer les points")
        elif key == "play":
            self.playing = time.monotonic()-self.elapsed/1000 if self.playing is None else None
            self.last_frame = 0
            self._notice("Aperçu local · Origine indépendante du direct" if self.playing else "Aperçu en pause")
        elif key == "zero":
            self.elapsed = 0
            self.playing = None
        elif key in ("prev", "next"):
            self.book.focus = (i+(1 if key == "next" else -1)) % len(d.points)
            self.book.multi = False
            self._follow_step()
        elif key.startswith("step:"):
            n = pattern.number(key[5:], "Pas", 0, len(d.points)-1)
            self.book.focus = n
            self.book.multi = False
            self._follow_step()
        elif key.startswith("num:"):
            field = key[4:]
            value = field_value(d, i, field)
            self.menu, self.buffer, self.fresh = key, str(value), True
            self.number_error = ""
        elif key.startswith("pick:"):
            _, field, choice = key.split(":")
            if field == "model":
                if choice not in choices("model", d):
                    raise ValueError("Forme incompatible")
                if d.xy and len(d.points) == 2 and choice in effect_motion.EDITOR_MODELS:
                    a, b = d.points
                    rows = effect_motion.diameter_points((a.pan, a.tilt), (b.pan, b.tilt), d.period,
                                                         d.relative, choice == "Cercle inverse")
                    points = tuple(POINT(*row) for row in rows)
                else:
                    points = model(choice, d.relative)
                self._set(replace(d, points=points), 0)
            elif field in ("shape", "clock", "attr") and choice in choices(field, d):
                self._set(changed(d, i, field, choice, self.book.multi))
        elif key == "store":
            self.store_preset()
        elif key in ("read", "review"):
            self.reading = None
            self._read(key)
        elif key == "effects":
            self.effects.open()
        elif key in ("tools", "attr", "model", "clock", "shape"):
            self.menu = key
            self.page = 0

    def _digit(self, key):
        field = self.menu[4:]
        if key == "ok":
            if not self.buffer.lstrip("-").isdigit():
                raise ValueError("Saisir un nombre")
            draft = changed(self.draft, self.book.focus, field, int(self.buffer), self.book.multi)
            self.menu = None
            self._set(draft)
        elif key == "clear":
            self.buffer = ""
            self.fresh = False
        elif key == "back":
            self.buffer = self.buffer[:-1]
            self.fresh = False
        elif key == "sign":
            if self.draft.relative and field in ("pan", "tilt"):
                self.buffer = self.buffer[1:] if self.buffer.startswith("-") else "-"+self.buffer
                self.fresh = False
        elif len(key) == 1 and key in "0123456789":
            if self.fresh:
                self.buffer = ""
            if len(self.buffer.lstrip("-")) < 10:
                self.buffer += key
            self.fresh = False

    def _follow_step(self):
        control = getattr(self.v, "audition", None)
        if control and control.current() and control.state.step:
            control.choose(self.book.focus+1)

    def action(self, key):
        if not isinstance(key, str) or not key.startswith(PREFIX):
            return False
        if self.preset.source or self.preset.sent:
            return True
        key = key[len(PREFIX):]
        try:
            if key == "cancel":
                self.cancel(True)
            elif self.pending or self.drag:
                return True
            elif self.menu == "diameter":
                if key == "back":
                    self.cancel()
            elif key == "back":
                self.menu = None
            elif self.menu == "effects" and not self.review:
                self.effects.action(key)
            elif key.startswith("fx:"):
                return True
            elif key == "targets":
                if not self.reading or not self._connected() or not self.v.live:
                    raise ValueError("Lire d’abord les cibles")
                self.reading.check_page(self.v.data)
                self.menu = "targets"
                self.page = 0
            elif self.menu and key.startswith("page:"):
                self.page = pattern.number(key[5:], "Page", 0, 65535)
            elif self.review:
                review = self.review
                if not self.menu and key == f"confirm:{review.serial}":
                    self._guard(review.context, review.draft, time.monotonic())
                    self._read("commit", review.source)
            elif self.menu and self.menu.startswith("num:"):
                if key.startswith("digit:"):
                    self.number_error = ""
                    self._digit(key[6:])
            elif key and key != "block":
                self.menu = None
                self._edit(key)
        except (ValueError, OSError) as exc:
            if self.menu and self.menu.startswith("num:"):
                self.number_error = str(exc)
            elif self.pending or self.review:
                self._stop(str(exc))
            else:
                self._notice(str(exc), ORANGE)
        self.v.request()
        return True

    def press(self, key, x, y):
        if not isinstance(key, str) or not key.startswith(PREFIX+"plot:"):
            return False
        if self.pending or self.review or self.menu not in (None, "diameter") or self.drag or not self._visible():
            return True
        try:
            _, _, axis, i, *bounds = key.split(":")
            a, b, r, t = box = tuple(map(int, bounds))
            d = self.draft
            if axis not in ("pan", "fade", "tilt", "xy") or not (r > a and t > b):
                return True
            if axis in ("tilt", "xy") and not d.xy:
                return True
            if self.menu == "diameter":
                if axis == "xy" and i == "-1" and self.v.screen.views.panes == self.diameter_panes:
                    self.drag = Drag(self.diameter, self.endpoint, axis, box, x, y, False, True,
                                     self.diameter, self.diameter_panes)
                    self.motion(x, y)
                return True
            idx = int(i)
            if not -1 <= idx < len(d.points):
                return True
            if idx == -1:
                idx = self.book.focus if axis == "xy" else index_at(d, (x-a)/(r-a))
            insert = self.adding and axis != "fade" and i == "-1"
            if insert and len(d.points) == 64:
                raise ValueError("64 pas maximum")
            self.book.focus, self.book.multi = idx, False
            self.drag = Drag(d, idx, axis, box, x, y, insert, i == "-1", d, self.v.screen.views.panes)
            self.motion(x, y)
        except ValueError as exc:
            self.drag = None
            self._notice(str(exc), ORANGE)
        return True

    def motion(self, x, y):
        if not self.drag:
            return False
        if not self._visible() or self.drag.panes != self.v.screen.views.panes:
            self.cancel()
            return True
        try:
            self.drag.preview = self.drag.move(x, y)
        except ValueError as exc:
            self.drag = None
            self._notice(str(exc), ORANGE)
        self.v.request()
        return True

    def release(self, x, y):
        if not self.drag:
            return False
        self.motion(x, y)
        if self.drag:
            g, self.drag = self.drag, None
            l, t, r, b = g.box
            if self.menu == "diameter":
                if l <= x <= r and t <= y <= b and self.diameter == g.draft:
                    if self.endpoint == 0:
                        self.diameter, self.endpoint = g.preview, 1
                    else:
                        self.menu = self.diameter = self.diameter_panes = None
                        self.sheet = self.transition = self.adding = self.book.multi = False
                        self._set(g.preview, 1, "Deux points · Formes → Cercle")
                self.v.request()
            elif l-12 <= x <= r+12 and t-12 <= y <= b+12 and self.draft == g.draft:
                self._set(g.preview, g.index+int(g.insert))
            else:
                self._notice("Geste annulé")
        return True

    def draw(self, p, box):
        Panel(self, p, box).draw()


def index_at(draft, fraction):
    edge = 0
    for i, point in enumerate(draft.points):
        edge += point.hold+point.fade
        if edge > fraction*draft.period:
            return i
    return len(draft.points)-1


@dataclass
class Drag:
    draft: Draft
    index: int
    axis: str
    box: tuple
    start_x: float
    start_y: float
    insert: bool
    absolute: bool
    preview: Draft
    panes: tuple

    def move(self, x, y):
        l, t, r, b = self.box
        d, i = self.draft, self.index
        row = d.points[i]
        span = 65535-d.low

        def level(value, raw, delta):
            n = d.low+round(span*raw) if self.absolute else value+round(span*delta)
            return clamp(n, d.low, 65535)

        if self.axis == "fade":
            width = row.hold+row.fade
            before = sum(p.hold+p.fade for p in d.points[:i])
            hold = round((x-l)/(r-l)*d.period)-before if self.absolute else (
                row.hold+round((x-self.start_x)/(r-l)*d.period))
            hold = clamp(hold, 0, width)
            row = replace(row, hold=hold, fade=width-hold)
        else:
            a = level(row.pan, (x-l)/(r-l), (x-self.start_x)/(r-l))
            c = level(row.tilt if self.axis != "pan" else row.pan, (b-y)/(b-t), (self.start_y-y)/(b-t))
            if self.axis == "xy":
                row = replace(row, pan=a, tilt=c)
            else:
                row = replace(row, **{self.axis: c})
        index = i+int(self.insert)
        return replace(d, points=d.points[:index]+(row,)+d.points[i+1:])


def field_value(d, i, field):
    p = d.points[i]
    if field in ("id", "id2"):
        return d.ids[int(field == "id2" and d.xy)]
    if field in ("phase", "spread", "period"):
        return getattr(d, field)
    if field == "ratio":
        return pattern.nearest(p.fade*100, p.hold+p.fade)
    if field in ("pan", "tilt", "hold", "fade"):
        return getattr(p, field)
    raise ValueError("Champ inconnu")


def choices(field, d):
    if field == "attr":
        return ATTRIBUTES
    if field == "model":
        return ((*effect_motion.EDITOR_MODELS, "Huit", "Huit inverse", "Ovale",
                 "Losange", "Carré", "Croisé", "Balancier") if d.xy else tuple(pattern.MODELS))
    return pattern.CLOCKS if field == "clock" else tuple(pattern.SHAPES)


class Panel:
    """One immediate layout over Paint's retained items, independent of other panes."""
    def __init__(self, editor, paint, box):
        self.e, self.p = editor, paint
        self.d = editor.drag.preview if editor.drag else editor.draft
        self.i = (editor.endpoint if editor.menu == "diameter" and editor.drag else
                  editor.book.focus + int(bool(editor.drag and editor.drag.insert)))
        self.point = self.d.points[self.i]
        x, y, r, b = box
        self.x, self.y, self.r, self.b = round(x)+1, round(y)+1, round(r)-1, round(b)-1
        self.w, self.h = self.r-self.x, self.b-self.y
        self.wide = self.w >= 700 and self.h >= 312
        self.size = 14 if self.w >= 1050 and self.h >= 375 else 11 if self.wide else 10
        self.row = 34 if self.size >= 14 else 29 if self.wide else 23

    def text(self, rect, label, color=SOFT, bold=False, left=False, size=None):
        a, t, r, b = rect
        self.p.txt(a+5 if left else (a+r)/2, (t+b)/2, label, color,
                   (size or self.size)/self.p.scale, "w" if left else "center", bold, max(1, r-a-9))

    def btn(self, box, key, caption, active=False, tip=""):
        special = key == "review" or key.startswith("confirm:")
        size = self.size
        while size > 10 and self.p.face(size/self.p.scale, special).measure(caption) > box[2]-box[0]-8:
            size -= 1
        self.p.button(box, PREFIX+key, caption, active, tip=tip, size=size/self.p.scale,
                      edge=YELLOW if active else "", bg=YELLOW if special else None,
                      fg=BLACK if special else RED if key == "remove" else CYAN if key == "store" else None,
                      bold=special)

    def row_buttons(self, rect, items):
        x, y, r, b = rect
        w = (r-x)/len(items)
        for i, item in enumerate(items):
            self.btn((x+i*w, y, x+(i+1)*w, b), *item)

    def draw(self):
        e, p, d = self.e, self.p, self.d
        x, y, r, b, h = self.x, self.y, self.r, self.b, self.row
        p.box(x, y, r, b, BLACK)
        p.region(PREFIX+"block", (x, y, r, b))
        if self.w < 220 or self.h < 106:
            self.text((x, y, r, b), "Phaser · Agrandir", YELLOW)
            return
        if e.pending:
            self.text((x, y, r, b-h), e.message, YELLOW)
            if e.pending.kind in ("read", "review", "commit"):
                self.btn((x, b-h, r, b), "cancel", "Annuler la lecture")
            return
        if e.menu == "diameter":
            self.diameter_view()
            return
        if e.menu == "effects":
            e.effects.draw(self)
            return
        if e.menu:
            self.popup()
            return
        if e.review:
            self.review()
            return
        p.box(x, y, r, y+h, BAR)
        start = x
        if self.wide:
            self.text((x+1, y, x+119, y+h), "Phaser Editor", WHITE, True, True)
            start = x+min(136, self.w*.16)
        top = [("1d", "1D", not d.xy), ("2d", "2D", d.xy)]
        if self.w >= 315 and not self.wide:
            top.append(("effects", "Effets"))
        if self.w >= 436:
            top.extend((("sheet", "Table", e.sheet), ("transition", "Fades", e.transition)))
        top.append(("play", "Pause" if e.playing is not None else "Test", e.playing is not None,
                    "Aperçu local du cycle"))
        if self.wide:
            top.extend((("zero", "0 ms"), ("undo", "Undo", False, "Annuler la dernière édition locale"),
                        ("redo", "Redo", False, "Rétablir l’édition locale")))
        if storable(d) and self.w >= 300:
            top.append(("store", "Store", False, "Enregistrer le brouillon dans une case Dimmer libre"))
        self.row_buttons((start, y, r, y+h), top+[
            ("tools", "Outils"), ("read", "Lire", e.reading is not None, "Actualiser sans charger"),
            ("review", "Revoir", False, "Vérifier la cible avant de publier")])
        y += h
        if self.wide:
            fields = [("num:id", f"PAN {d.ids[0]}"), ("num:id2", f"TILT {d.ids[1]}")] if d.xy else [
                ("attr", d.attr, True), ("num:id", f"Motif {d.ids[0]}")]
            self.row_buttons((x, y, r, y+h), fields+[
                ("layer", d.layer, True), ("num:phase", f"Phase {d.phase}°"),
                ("num:spread", f"+{d.spread}°/rg"), ("clock", d.clock),
                ("num:period", f"{d.period}ms", False, f"Durée du tour {d.period} ms"), ("load", "Charger", False, "Remplacer les pas locaux")])
            y += h
        status = 21 if self.wide else 17
        msg = e.message
        if not self.wide and e.ink == SOFT:
            msg = f"{d.title} · {self.i+1}/{len(d.points)} · {d.phase}° +{d.spread}°"
            if e.playing is not None:
                msg = f"Test local · {d.title} · {d.period} ms"
        p.box(x, b-status, r, b, BAR)
        end = r
        if storable(d) and self.w < 300:
            end -= 48
            self.btn((end, b-status, r, b), "store", "Store", False, "Enregistrer le Phaser Dimmer")
        self.text((x, b-status, end, b), msg, e.ink, left=True)
        p.region(PREFIX+"tools", (x, b-status, end, b), e.message)
        b -= status
        self.step_bar((x, b-h, r, b))
        b -= h
        if self.wide:
            q = self.point
            levels = [("num:pan", f"PAN {q.pan}"), ("num:tilt", f"TILT {q.tilt}")] if d.xy else [
                ("num:pan", f"{d.attr} {q.pan}")]
            ratio = field_value(d, self.i, "ratio")
            self.row_buttons((x, b-h, r, b), levels+[
                ("num:hold", f"Fixe {q.hold}", False, f"Maintien {q.hold} ms"),
                ("num:fade", f"Fondu {q.fade}", False, f"Fondu {q.fade} ms"),
                ("num:ratio", f"Trans. {ratio}%"), ("shape", q.shape), ("reverse", "Inverser")])
            b -= h
            side = min(102, round(.105*self.w))
            tools = [("effects", "Effets", False, "Presets, formes, recettes et XGroup"),
                     ("insert", "Insérer", e.adding), ("model", "Formes"), ("all", "Tous", e.book.multi),
                     ("capture", "Relever", False, "Prendre le programmeur du premier ID"),
                     ("fan", "360°", False, "Répartir sur les rangs de la grille"),
                     ("targets", "Cibles", False, "Afficher les ID, rangs et phases lus")]
            if d.xy:
                tools.insert(1, None)
            gap = min((b-y)/len(tools), h*1.45)
            for j, item in enumerate(tools):
                if item is None:
                    self.row_buttons((x, y+gap*j, x+side, y+gap*(j+1)), self.point_tools())
                    continue
                self.btn((x, y+gap*j, x+side, y+gap*(j+1)), *item)
            x += side+2
        if e.sheet:
            self.table((x, y, r, b))
        elif e.transition:
            self.graph((x, y, r, b), "fade")
        elif not d.xy:
            self.graph((x, y, r, b), "pan")
        elif r-x > 535 and b-y >= 162:
            mid = x+min(round((r-x)*.55), b-y+64)
            self.graph((x, y, mid, b), "xy")
            self.graph((mid+2, y, r, (y+b)//2-1), "pan")
            self.graph((mid+2, (y+b)//2+1, r, b), "tilt")
        else:
            self.graph((x, y, r, b), "xy")

    @staticmethod
    def point_tools():
        return [("abs_pair", "A+", False, "Placer deux points absolus"),
                ("rel_pair", "R+", False, "Placer deux points autour de la position actuelle")]

    def diameter_view(self):
        e, p = self.e, self.p
        d = e.drag.preview if e.drag else e.diameter
        x, y, r, b, h = self.x, self.y, self.r, self.b, self.row
        p.box(x, y, r, y+h, BAR)
        self.text((x, y, r-64, y+h), f"{d.layer}   ·   Point {e.endpoint+1} sur 2", CYAN, True)
        self.btn((r-64, y, r, y+h), "cancel", "×", False, "Garder le brouillon actuel")
        side = min(r-x, b-y-h)-16
        a, t = (x+r-side)//2, (y+h+b-side)//2
        box = a, t, a+side, t+side
        p.box(*box, INSTRUMENT)
        for i in range(9):
            pos = side*i/8
            tint = STRONG if i == 4 else GRID
            p.line(a+pos, t, a+pos, t+side, color=tint)
            p.line(a, t+pos, a+side, t+pos, color=tint)
        p.region(f"phase:plot:xy:-1:{a}:{t}:{a+side}:{t+side}", box, "Extrémité du diamètre")
        placed = []
        for point in d.points[:e.endpoint+int(bool(e.drag))]:
            u = a+side*(point.pan-d.low)/(65535-d.low)
            v = t+side*(65535-point.tilt)/(65535-d.low)
            if placed:
                p.line(*placed[0], u, v, color=WHITE, w=2)
            placed.append((u, v))
            p.circle(u, v, 5, YELLOW if not d.relative else "", YELLOW, 2)

    def step_bar(self, rect):
        x, y, r, b = rect
        w = 44 if self.wide else 27
        count = len(self.d.points)
        if self.wide:
            self.text((x, y, x+91, b), f"Pas {self.i+1} / {count}", WHITE, True)
            x += 91
            self.row_buttons((r-w*2, y, r, b), [("left", "←"), ("right", "→")])
            r -= 2*w
        self.btn((x, y, x+w, b), "prev", "‹", False, "Pas précédent")
        self.row_buttons((r-3*w, y, r, b), [
            ("next", "›", False, "Pas suivant"), ("add", "+", False, "Insérer un pas intermédiaire"),
            ("remove", "−", False, "Supprimer le pas")])
        x += w
        cap = min(count, max(1, int((r-3*w-x)/w)))
        start = clamp(self.i-cap//2, 0, count-cap)
        for j in range(cap):
            i = start+j
            self.btn((x+w*j, y, x+w*(j+1), b), f"step:{i}", str(i+1),
                     i == self.i or self.e.book.multi)

    def table(self, rect):
        x, y, r, b = rect
        columns = [("pan", self.d.axes[0])]
        if self.d.xy:
            columns.append(("tilt", "TILT"))
        columns += [("hold", "Fixe"), ("fade", "Fondu")]
        if r-x >= 418:
            columns += [("ratio", "Trans. %"), ("shape", "Courbe")]
        w = (r-x-32)/len(columns)
        cap = min(len(self.d.points), max(1, (b-y)//22-1))
        start = clamp(self.i-cap//2, 0, len(self.d.points)-cap)
        h = min((b-y)/(cap+1), self.row)
        self.p.box(x, y, r, y+h, BAR)
        for j, (_, title) in enumerate(columns):
            self.text((x+32+j*w, y, x+32+(j+1)*w, y+h), title, WHITE, True)
        for n in range(cap):
            i = start+n
            t = y+h*(1+n)
            self.btn((x, t, x+32, t+h), f"step:{i}", str(i+1), i == self.i)
            for j, (field, _) in enumerate(columns):
                value = self.d.points[i].shape if field == "shape" else str(field_value(self.d, i, field))
                action = "shape" if field == "shape" else "num:"+field
                self.btn((x+32+j*w, t, x+32+(j+1)*w, t+h),
                         action if i == self.i else f"step:{i}", value, i == self.i)

    def graph(self, rect, axis):
        e, d, p = self.e, self.d, self.p
        x, y, r, b = rect
        p.box(*rect, INSTRUMENT)
        large = b-y > 100 and r-x > 236
        label = ("PAN × TILT" if axis == "xy" else "Transition" if axis == "fade"
                 else d.axes[int(axis == "tilt")])
        reading = (e.reading if e.v.live and e.reading and e._connected()
                   and e.reading.grid.revision == e.v.data.revision else None)
        speed = reading.speed(d.clock) if reading else 100
        if large:
            title = f"{label} · {d.layer}"
            if r-x >= 438:
                title += "    0–100 %" if axis == "fade" else f"    {d.low} à 65535"
            self.text((x+4, y, r-4, y+20), title, CYAN, True, True)
            if r-x >= 305:
                self.text((r-156, y, r-4, y+20), f"Local   {e.elapsed*speed//100 % d.period} ms", DIM)
            y += 15
        x, y, r, b = x+10, y+10, r-10, b-10
        if axis == "xy":
            size = min(r-x, b-y)
            x, y = (x+r-size)//2, (y+b-size)//2
            r, b = x+size, y+size
        w, h = r-x, b-y
        def dot(value):
            return (value-d.low)/(65535-d.low)
        def xy(pt):
            return x+dot(pt.pan)*w, b-dot(pt.tilt)*h
        def zone(i):
            return f"phase:plot:{axis}:{i}:{x}:{y}:{r}:{b}"

        p.region(zone(-1), (x, y, r, b), "Insérer" if e.adding else "Déplacer un point")
        ticks = 8 if large else 4
        for j in range(ticks+1):
            color = STRONG if j == ticks//2 else GRID
            p.line(x+w*j/ticks, y, x+w*j/ticks, b, color=color)
            p.line(x, b-h*j/ticks, r, b-h*j/ticks, color=color)
        points, period = d.points, d.period
        nodes = []
        cycle = d.cycles()[int(axis == "tilt")]
        if axis == "xy":
            nodes = [xy(pt) for pt in points]
            for i, pt in enumerate(points):
                a, t = nodes[i]
                c, z = nodes[(i+1) % len(nodes)]
                sq = hypot(c-a, z-t)
                if sq < 1:
                    continue
                if not pt.fade:
                    p._put("line", (a, t, c, z), fill=ORANGE, dash=(3, 4), width=1)
                    continue
                p.line(a, t, c, z, color=GREEN, w=2 if i == self.i else 1)
                if sq > 32:
                    u, v = (c-a)/sq, (z-t)/sq
                    cx, cy = a+.65*(c-a), t+.65*(z-t)
                    p.line(cx-5*u-3*v, cy-5*v+3*u, cx, cy, cx-5*u+3*v, cy-5*v-3*u, color=GREEN)
        else:
            start = 0
            for pt in points:
                a, c, end = (x+w*n/period for n in (start, start+pt.hold, start+pt.hold+pt.fade))
                p.line(a, y, a, b, color=STRONG)
                if axis == "fade":
                    nodes.append((c, b))
                    p.line(a, b, c, b, color=GREEN, w=2)
                    if pt.fade:
                        path = [(c+(end-c)*n/16, b-h*pattern.blend(0, 65535, n, 16, pt.shape)/65535)
                                for n in range(17)]
                        p.line(*(coord for point in path for coord in point), color=GREEN, w=2)
                    else:
                        p._put("line", (end, b, end, y), fill=ORANGE, dash=(2, 3), width=2)
                else:
                    nodes.append((a, b-h*dot(getattr(pt, axis))))
                start += pt.hold+pt.fade
            if axis != "fade":
                path = cycle.path(0, resolution=clamp(w, 48, 480))
                p.line(*(coord for pos, v in path for coord in (x+w*pos, b-h*dot(v))), color=GREEN, w=2)
        # Sample the same integer curves as the engine, with a local time origin.
        if axis != "fade":
            ranks = reading.order[:8] if reading and reading.order else ((0, 0),)
            axes = d.cycles()
            for _, rank in ranks:
                where = (e.elapsed*speed*360 + d.angle(rank)*period*100) % cycle.length
                if axis == "xy":
                    a, t = x+w*dot(axes[0].at(where)), b-h*dot(axes[1].at(where))
                else:
                    a, t = x+w*where/cycle.length, b-h*dot(cycle.at(where))
                p.line(a-4, t, a+4, t, color=WHITE)
                p.line(a, t-4, a, t+4, color=WHITE)
        for i in sorted(range(len(nodes)), key=lambda n: n == self.i):
            a, t = nodes[i]
            side = 4 if large else 3
            fill = INSTRUMENT if d.relative else YELLOW
            p.box(a-side, t-side, a+side, t+side, fill, YELLOW)
            if i == self.i or e.book.multi:
                p.circle(a, t, side+3, "", YELLOW, 2)
            p.region(zone(i), (a-9, t-9, a+9, t+9), f"Pas {i+1} · Déplacer")


    def review(self):
        e, p, d = self.e, self.p, self.d
        read = e.review.source
        changed = read.replaced(d)
        mode = "AVEUGLE" if read.grid.blind else "DIRECT"
        text = [f"{mode} · {d.title}", f"{len(read.order)} ID · Premier {read.order[0][0]} · {len(d.points)} pas",
                f"{d.phase}° +{d.spread}°/rang · {d.clock} · {d.period} ms"]
        if changed:
            text.append("Remplace M" + "/".join(map(str, changed)) + " en lecture")
        else:
            text.append("Affecte les ID sélectionnés")
        if not d.xy and not read.grid.blind and d.attr in ("PAN", "TILT"):
            text.append(f"{d.attr} seul · Peut dissocier FREE")
        elif d.xy:
            text.append("Les deux axes seront affectés")
        x, y, r, b = self.x, self.y, self.r, self.b
        height = min(38, (b-y-self.row)/len(text))
        p.box(x, y, r, b-self.row, DARK)
        for j, title in enumerate(text):
            color = ORANGE if j >= 3 and (changed or d.attr in ("PAN", "TILT")) else WHITE if j else YELLOW
            self.text((x, y+height*j, r, y+height*(j+1)), title, color, j == 0)
        top = y+height*len(text)
        if b-self.row-top > 44:
            self.text((x, top, r, top+24), "Cibles · Ouvrir la liste complète pour vérifier les rangs", SOFT)
            for i, (ident, rank) in enumerate(read.order[:max(0, int((b-self.row-top-24)/22))]):
                t = top+24+i*22
                self.text((x, t, r, t+22), f"ID {ident}   ·   Rang {rank}   ·   Phase {d.angle(rank)}°", CYAN)
        self.row_buttons((x, b-self.row, r, b), [
            ("cancel", "Annuler"), ("targets", "Cibles"), (f"confirm:{e.review.serial}", "Appliquer")])

    def settings(self):
        d = self.d
        i = self.i

        def field(name):
            return "num:"+name, f"{field_name(name, d)} {field_value(d, i, name)}"

        items = [("effects", "Effets"), field("id"), field("id2") if d.xy else ("attr", d.attr),
                 ("layer", d.layer, True), ("clock", d.clock), field("phase"), field("spread"),
                 ("targets", "Cibles"), ("load", "Charger")]
        if storable(d):
            items.insert(0, ("store", "Store Dimmer"))
        items.extend([field("pan")])
        if d.xy:
            items.append(field("tilt"))
        items.extend([field("hold"), field("fade"), field("ratio"), field("period"),
                      ("shape", self.point.shape), ("model", "Formes"), ("capture", "Relever"),
                      ("all", "Tous", self.e.book.multi), ("fan", "Tour de 360°"), ("reverse", "Inverser"),
                      ("insert", "Insérer", self.e.adding), ("clone", "Dupliquer"),
                      ("left", "Déplacer ←"), ("right", "Déplacer →"),
                      ("sheet", "Table", self.e.sheet), ("transition", "Transitions", self.e.transition),
                      ("zero", "Retour 0 ms"), ("undo", "Annuler local"), ("redo", "Rétablir")])
        if d.xy:
            items.remove(("model", "Formes"))
            items[1:1] = [*self.point_tools(), ("model", "Formes")]
        return items

    def popup(self):
        e, d = self.e, self.d
        x, y, r, b, h = self.x, self.y, self.r, self.b, self.row
        menu = e.menu
        self.p.box(x, y, r, y+h, BAR)
        if menu.startswith("num:"):
            field = menu[4:]
            label = field_name(field, d)
            if e.book.multi and field in ("pan", "tilt", "hold", "fade", "ratio"):
                label += " · Tous"
            self.text((x, y, r, y+h), e.number_error or label+"   "+(e.buffer or "_"),
                      ORANGE if e.number_error else YELLOW, True)
            rows = [[("digit:"+n, n) for n in group] for group in ("789", "456", "123")]
            rows[0] += [("digit:back", "⌫"), ("back", "Fermer")]
            rows[1] += [("digit:0", "0"), ("digit:clear", "CE")]
            signed = d.relative and field in ("pan", "tilt")
            rows[2] += [("digit:sign" if signed else "block", "±" if signed else ""),
                        ("digit:ok", "OK", True)]
            for j, row in enumerate(rows):
                self.row_buttons((x, y+h+j*(b-y-h)/3, r, y+h+(j+1)*(b-y-h)/3), row)
            return
        header = {"tools": "Outils", "targets": "Rangs", "model": "Formes",
                  "shape": "Courbes", "attr": "Attributs", "clock": "Horloge"}[menu]
        columns = clamp(self.w//(170 if menu == "targets" else 117), 1, 6)
        cells = clamp((self.h-h)//24, 1, 9)
        capacity = columns*cells
        if menu == "targets":
            count = len(e.reading.order) if (e.v.live and e._connected()
                                              and e.v.data.revision == e.reading.grid.revision) else 0
        elif menu == "tools":
            items = self.settings()
            count = len(items)
        else:
            items = [(f"pick:{menu}:{choice}", pattern.SHAPES[choice] if menu == "shape" else choice)
                     for choice in choices(menu, d)]
            count = len(items)
        pages = max(1, (count+capacity-1)//capacity)
        current = min(e.page, pages-1)
        first = capacity*current
        if menu == "targets":
            items = [("block", f"ID {ident} · Rg {rank} · {d.angle(rank)}°")
                     for ident, rank in e.reading.order[first:min(count, first+capacity)]]
        else:
            items = items[first:first+capacity]
        self.text((x, y, r-124, y+h), f"{header}   {current+1}/{pages}", WHITE, True, True)
        self.btn((r-124, y, r-94, y+h), f"page:{max(0, current-1)}", "‹")
        self.btn((r-94, y, r-64, y+h), f"page:{min(pages-1, current+1)}", "›")
        self.btn((r-64, y, r, y+h), "back", "Retour")
        if not items:
            self.text((x, y+h, r, b), "Aucune cible disponible")
            return
        columns = min(columns, len(items))
        width, height = self.w/columns, min(h*1.55, (self.h-h)/cells)
        for j, item in enumerate(items):
            line, col = divmod(j, columns)
            self.btn((x+col*width, y+h+line*height, x+(col+1)*width, y+h+(line+1)*height), *item)


def field_name(field, draft):
    return {"id": "PAN" if draft.xy else "Motif", "id2": "TILT",
            "pan": "Val. PAN" if draft.xy else draft.attr, "tilt": "Val. TILT",
            "hold": "Fixe ms", "fade": "Fondu ms", "ratio": "Trans. %",
            "period": "Tour ms", "phase": "Phase °", "spread": "Écart °"}[field]
