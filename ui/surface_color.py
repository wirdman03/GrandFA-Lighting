"""Color Picker. Le glissement reste local jusqu'à l’écriture du triplet ou du blanc."""
from collections import OrderedDict
from dataclasses import dataclass, replace
from functools import lru_cache
import colorsys
import math
import re
import time
import tkinter as tk

if __package__:
    from . import action_editor, profiles, programmer, surface_encoder_feed as encoder_feed
    from . import surface_cie as cie, surface_book as book, surface_views as views
    from .surface_paint import BLACK, DARK, KEY, BAR, SELECT, LINE, WHITE, SOFT, DIM, YELLOW
else:
    import action_editor, profiles, programmer, surface_encoder_feed as encoder_feed
    import surface_cie as cie
    import surface_book as book
    import surface_views as views
    from surface_paint import BLACK, DARK, KEY, BAR, SELECT, LINE, WHITE, SOFT, DIM, YELLOW


MAX = 65535
MODES = views.PICKER_MODES
FADERS = "RGBCMYHSV"
WHITE_CONTROLS = ("color:W", "color:zero")
NAMES = dict(zip("RGBCMYHSVW", ("Red", "Green", "Blue", "Cyan", "Magenta", "Yellow",
                               "Hue", "Saturation", "Brightness", "White")))
CAP = "#9999a4"
PANE = "#121216"
U32 = 2**32 - 1


def _clamp(value):
    return min(1., max(0., value))


def _rgb(h, s, v):
    return tuple(int(_clamp(c)*MAX+.5) for c in colorsys.hsv_to_rgb(h, s, v))


def _hex(rgb):
    return "#%02x%02x%02x" % tuple((c + 128)//257 for c in rgb)


@dataclass(frozen=True)
class Color:
    rgb: tuple[int, int, int]
    h: float
    s: float
    v: float
    white: int | None = None

    @classmethod
    def from_rgb(cls, rgb, hue=0.):
        h, s, v = colorsys.rgb_to_hsv(*(c/MAX for c in rgb))
        return cls(rgb, h if s else hue, s, v)

    @classmethod
    def from_hsv(cls, h, s, v):
        return cls(_rgb(h, s, v), h, s, v)

    def channels(self, mode):
        if mode == "RGB":
            return self.rgb
        if mode == "CMY":
            return tuple(MAX - x for x in self.rgb)
        raise ValueError("Triplet inconnu")

    def level(self, name):
        if name == "W":
            return None if self.white is None else self.white/MAX
        if name in "HSV":
            return getattr(self, name.lower())
        i = FADERS.index(name)
        return self.channels("RGB" if i < 3 else "CMY")[i % 3] / MAX

    def adjust(self, name, x, y):
        if name == "W":
            return replace(self, white=int((1-y)*MAX + .5))
        if name == "wheel":
            dx, dy = 2*x-1, 1-2*y
            r = math.hypot(dx, dy)
            h = (math.atan2(dy, dx)/math.tau) % 1 if r else self.h
            return Color.from_hsv(h, min(1., r), self.v)
        if name == "field":
            return Color.from_hsv((x + 1/3) % 1, 1-y, self.v)
        if name in "HSV":
            knobs = [self.h, self.s, self.v]
            knobs["HSV".index(name)] = 1-y
            return Color.from_hsv(*knobs)
        i = FADERS.index(name)
        channels = list(self.rgb)
        code = int((1-y)*MAX + .5)
        channels[i % 3] = code if i < 3 else MAX-code
        return Color.from_rgb(tuple(channels), self.h)


WHITE_MIX = Color.from_rgb((MAX, MAX, MAX))


@dataclass(frozen=True)
class Target:
    process: object
    revision: int
    first: int
    selected: int
    blind: bool
    relative: bool
    context: tuple
    panes: tuple
    fixtures: tuple

    @classmethod
    def read(cls, v):
        if (not v.live or v.keys or v.modal or not v.screen.uses("color")
                or v.process is not v.desk.proc or v.process is None or v.process.poll() is not None):
            return None
        d = v.data
        return cls(v.process, d.revision, d.first, d.selected, d.blind, v.relative,
                   v.context(), views.layout(v.screen.views.panes),
                   tuple((f.id, f.rank, f.mode) for f in d.fixtures if f.rank))


@dataclass
class Gesture:
    target: Target
    key: str
    area: tuple
    origin: Color
    preview: Color
    inside: bool = True
    point: cie.Point | None = None
    stamp: tuple | None = None
    issue: str = ""
    swatch: tuple | None = None
    control: str = ""
    owner: object = None


@dataclass(frozen=True)
class Read:
    verb: str
    tag: int
    until: float
    start: int = 0
    body: str = ""


def incompatible_message(snapshot):
    """Préciser les lacunes visibles sans deviner les canaux des autres pages."""
    parts = []
    visible = [row for row in snapshot.fixtures if row.rank]
    for mode in ("RGB", "CMY"):
        ids = [row.id for row in visible
               if (None in row.values[3:6] if mode == "RGB" else
                   row.mode != "CUSTOM" and not set(mode) <= profiles.parse(row.mode).keys())]
        if ids:
            label = ", ".join(f"F{i}" for i in ids[:3])
            parts.append(f"{mode} incomplet sur {label}" + ("…" if len(ids) > 3 else ""))
    missing = [row.id for row in visible if None in row.values[3:6]
               and row.mode != "CUSTOM" and not set("CMY") <= profiles.parse(row.mode).keys()]
    if missing:
        names = ", ".join(f"F{i}" for i in missing[:5]) + ("…" if len(missing)>5 else "")
        return f"Aucun triplet RGB ou CMY sur {names} · Sélection inchangée"
    if len(visible) < snapshot.selected:
        parts.append("sélection sur plusieurs pages")
    return " · ".join(("Aucun triplet RGB ou CMY commun", *parts, "sépare les profils"))


def _batch(mode, channels):
    if mode == "MIX":
        if len(channels) != 3 or any(type(v) is not int or not 0 <= v <= MAX for v in channels):
            raise ValueError("Trois composantes RGB attendues.")
        return "BATCH SET MIX " + " ".join(map(str, channels))
    return "BATCH " + " ; ".join(f"SET {a} {n}" for a, n in zip(mode, channels))


class WhiteFeed:
    """The white emitter is independent of the RGB mix and of its brightness."""

    def __init__(self, v, target):
        self.v, self.target = v, target
        self.value = self.pending = None
        self.active = 0
        self.available = self.enabled = False
        self.due = 0.
        modes = [mode for _, _, mode in target.fixtures]
        if any(mode != "CUSTOM" and "W" not in profiles.parse(mode) for mode in modes):
            return
        # ENCVIEW describes the first fixture only. If the other profiles
        # cannot be proven from the page, check the full selection once.
        if target.selected > 1 and ("CUSTOM" in modes or len(modes) != target.selected):
            tag = next(action_editor.TAGS)
            self.pending = Read("ACTIONCHECK", tag, time.monotonic()+8)
            try:
                if v.desk.dispatch(f"ACTIONCHECK {target.revision} {tag} BATCH SET W 0") is False:
                    self.pending = None
            except (OSError, ValueError):
                self.pending = None
        else:
            self.enabled = True
            self.tick(time.monotonic())

    def tick(self, now):
        if self.pending and now >= self.pending.until:
            self.pending = None
            self.available = False
            self.v.request()
        if not self.enabled or self.pending or now < self.due:
            return
        t = self.target
        tag = encoder_feed.next_tag()
        self.due = now + .4
        if self.v.desk.poll_display(f"ENCVIEW {tag} {t.revision} {t.first} {t.selected} W"):
            self.pending = Read("ENCVIEW", tag, now+1.3)
        elif self.available:
            self.available = False
            self.v.request()

    def receive(self, line):
        read = self.pending
        if not read or line[:64].split(" ", 3)[1:3] != [read.verb, f"#{read.tag}"]:
            return False
        self.pending = None
        now, t = time.monotonic(), self.target
        self.available = False
        if t == Target.read(self.v) and now < read.until:
            if read.verb == "ACTIONCHECK":
                expected = (f"OK ACTIONCHECK #{read.tag} op=BATCH id=0 exists=0 steps=1 "
                            f"body={b'SET W 0'.hex().upper()} revision={t.revision}")
                if line == expected:
                    self.enabled = True
                    self.tick(now)
            else:
                try:
                    level = encoder_feed.parse(line, read.tag, t.revision, t.first,
                                               t.selected, t.blind, ("W",))["W"]
                except ValueError:
                    self.enabled = False
                else:
                    if level is None:
                        self.enabled = False
                    else:
                        self.value, self.active, _ = level.layer(False, t.blind)
                        self.available = True
        self.v.request()
        return True


class _Panel:
    """The search and a black target's xy are local, even between identical tabs."""
    def __init__(self, settings):
        self.settings = settings
        self.book = book.Book()
        self.book.group, self.book.view, self.book.sort = settings.collection, settings.view, settings.sort
        self.clear()

    def clear(self):
        self.black, self.issue = cie.D65, ""


class _Controls:
    """Keep the original targets of the first window, scope all other color targets."""
    def __init__(self, paint, ident):
        self.paint, self.prefix = paint, f"color:w{ident}:"

    def __getattr__(self, name):
        return getattr(self.paint, name)

    def key(self, name):
        return self.prefix+name[6:] if name and name.startswith("color:") else name

    def button(self, box, key, *args, **kwargs):
        return self.paint.button(box, self.key(key), *args, **kwargs)

    def region(self, key, *args, **kwargs):
        return self.paint.region(self.key(key), *args, **kwargs)


class ColorPicker:
    """One input feed, one gesture at a time, independent window presentations."""
    def __init__(self, v):
        self.v = v
        self._fallback = {k:_Panel(views.PickerSettings(k)) for k in ("CIE","Wheel")}
        self._panels = {}
        self._drawing = self._focus = self._layout_id = None
        self.photos = OrderedDict()
        self.reset()

    def _windows(self):
        s = self.v.screen
        if getattr(s,"quick",None):
            return ()
        return tuple(p for p in s.views.panes if getattr(p,"kind",None) == "color")

    def _primary(self):
        windows = self._windows()
        return windows[0].id if windows else None

    def _panel(self, ident=None):
        s = self.v.screen
        default = "CIE" if getattr(s,"preset_home",False) else "Wheel"
        windows = self._windows()
        if not windows:
            return self._fallback[default]
        page = s.views.screen, s.views.active
        if page != self._layout_id:
            self._layout_id, self._focus = page, None
            self._panels.clear()
        ids = {w.id for w in windows}
        for stale in self._panels.keys() - ids:
            del self._panels[stale]
        if self._focus not in ids:
            self._focus = windows[0].id
        pane = next(w for w in windows if w.id == (ident or self._focus))
        settings = pane.picker or views.PickerSettings(default)
        previous = self._panels.get(pane.id)
        if not previous or settings != previous.settings:
            self._panels[pane.id] = _Panel(settings)
        return self._panels[pane.id]

    @property
    def panel(self):
        return self._drawing or self._panel()

    def _change(self, **changes):
        self._apply(replace(self.panel.settings, **changes))

    def configure(self, ident, settings):
        """Only the selector which opened the dialog can receive its draft."""
        if (not any(w.id == ident for w in self._windows()) or self._focus != ident
                or self.v.modal != "windows"):
            raise ValueError("Le sélecteur de couleurs n’est plus disponible.")
        self.cancel()
        self._apply(settings)
        self.cie_issue = ""

    def _apply(self, settings):
        panel = self.panel
        if panel.settings == settings:
            return
        if self._windows():
            model = self.v.screen.views
            pane = model.pane(self._focus)
            default = views.PickerSettings("CIE" if self.v.screen.preset_home else "Wheel")
            model.set_picker(pane, None if settings == default else settings)
        panel.settings = settings

    @property
    def mode(self):
        return self.panel.settings.mode

    @property
    def group(self):
        return self.panel.settings.faders

    @property
    def cie_constant(self):
        return self.panel.settings.constant

    @property
    def cie_linear(self):
        return self.panel.settings.linear

    @property
    def book(self):
        return self.panel.book

    @property
    def cie_issue(self):
        return self.panel.issue

    @cie_issue.setter
    def cie_issue(self, value):
        self.panel.issue = value

    def _clear_points(self):
        for panel in (*self._fallback.values(), *self._panels.values()):
            panel.clear()

    def _activate(self, key):
        """Select on contact, not during painting or when polling the source."""
        self._panel()
        ident = self._primary()
        if key.startswith("color:w"):
            number, sep, suffix = key[7:].partition(":")
            if sep:
                ident = next((w.id for w in self._windows() if str(w.id) == number), None)
                if ident is None:
                    return None
                key = "color:"+suffix
        if ident != self._focus:
            self.cancel()
            self._focus = ident
            self.v.request()
        return key

    def page_book(self, key, step):
        name = self._activate(key)
        if name and name.startswith(book.PREFIX):
            self.action(book.PREFIX+step)
            return True
        return False

    def reset(self):
        self.target = self.pending = self.drag = self.source = self.white = None
        self.system = self.reason = ""
        self.mixed = self.book_only = False
        self.sample = None
        self.pages = {}
        self.candidates = []
        self.retry = False
        self._clear_points()
        self._cie_session = object()

    def cancel(self):
        self._cie_session = object()
        if self.drag:
            self.drag = None
            self.v.request()

    def _block(self, reason, retry=False):
        self.reason, self.retry = reason, retry
        self.pending = self.source = None
        self.v.request()

    def tick(self, now):
        target = Target.read(self.v)
        if target != self.target:
            self.reset()
            self.target = target
            if target is not None:
                self._identify()
            self.v.request()
        elif self.pending and now >= self.pending.until:
            self._block("Délai dépassé · Relire", True)
        elif self.source and self.system == "RGB" and not self.drag and not self.book_only:
            self._base(self.v.data.programmer[3:6])
            if self.white:
                self.white.tick(now)

    def _identify(self):
        d = self.v.data
        if not d.selected:
            return self._block("Sélectionner des projecteurs")
        if self.target.relative:
            return self._block("Passer en absolu pour mélanger les couleurs")
        selected = [f for f in d.fixtures if f.rank]
        # Les trois valeurs de sortie, même nulles, prouvent la présence de RGB.
        rgb = all(None not in f.values[3:6] for f in selected)
        cmy = all(f.mode == "CUSTOM" or set("CMY") <= profiles.parse(f.mode).keys() for f in selected)
        if len(selected) == d.selected:
            if rgb:
                return self._load("RGB")
            if cmy and all(f.mode != "CUSTOM" for f in selected):
                return self._load("CMY")
        eligible = d.selected > 1 and all(
            None not in f.values[3:6] or f.mode == "CUSTOM" or set("CMY") <= profiles.parse(f.mode).keys()
            for f in selected)
        if eligible and len(selected) == d.selected and all(f.mode != "CUSTOM" for f in selected):
            return self._load("MIX")
        self.candidates = [mode for mode, possible in (("RGB", rgb), ("CMY", cmy), ("MIX", eligible))
                           if possible]
        self._probe()

    def _ask(self, read, command):
        self.pending = read
        self.reason = "Lecture du programmeur…"
        try:
            if self.v.desk.dispatch(command) is False:
                raise OSError
        except (OSError, ValueError):
            self._block("Liaison indisponible · Relire", True)

    def _probe(self):
        if not self.candidates:
            return self._block(incompatible_message(self.v.data))
        # Hors page ou personnalité personnalisée. Le moteur vérifie la
        # compatibilité de toute la sélection sur une copie du spectacle.
        body = _batch(self.candidates[0], (0, 0, 0))
        tag = next(action_editor.TAGS)
        self._ask(Read("ACTIONCHECK", tag, time.monotonic()+8, body=body),
                  f"ACTIONCHECK {self.target.revision} {tag} {body}")

    def _load(self, system):
        d = self.v.data
        self.mixed = system == "MIX"
        self.book_only = False
        if self.mixed:
            first = next((row for row in d.fixtures if row.rank == 1), None)
            if first is None:
                # The checked selection is valid but its first mix isn't on this
                # page. A complete swatch is safe, a relative edit is ambiguous.
                self.system, self.source, self.book_only = "RGB", WHITE_MIX, True
                self.reason = "RGB + CMY · Choisir une teinte dans Book"
                self.v.request()
                return
            system = "RGB" if None not in first.values[3:6] else "CMY"
        self.system = system
        if system == "CMY":
            if d.absolute or d.inactive:
                self._program(0)
            else:
                self._base((None, None, None))
        else:
            self._base(d.programmer[3:6])
            if not self.mixed:
                self.white = WhiteFeed(self.v, self.target)

    def _base(self, levels):
        # En aveugle, la sortie directe n'est jamais une valeur de départ.
        first = next((f for f in self.v.data.fixtures if f.rank == 1), None)
        live = (first.values[3:6] if first and not self.target.blind and self.system == "RGB" else ())
        if self.sample == (levels, live):
            return
        self.sample = (levels, live)
        rgb = None
        if any(c is not None for c in levels):
            fallback = live if live and None not in live else (0, 0, 0)
            channels = tuple(c if c is not None else alt for c, alt in zip(levels, fallback))
            rgb = channels if self.system == "RGB" else tuple(MAX-c for c in channels)
            self.reason = "Programmeur"
            if None in levels:
                self.reason = "Programmeur + sortie" if live else "Prog. partiel · manquants à zéro"
        elif live and None not in live and any(live):
            rgb, self.reason = live, "Sortie"
        else:
            self.reason = "Base blanche théorique"
        color = Color.from_rgb(rgb) if rgb else WHITE_MIX
        if self.source is not None and self.source.rgb != color.rgb:
            self._cie_session = object()
            self._clear_points()
        self.source = color
        self.v.request()

    def _program(self, start):
        tag = (next(programmer.REQUESTS)-1) % U32 + 1
        self._ask(Read("PROGRAMMER", tag, time.monotonic()+8, start=start),
                  f"PROGRAMMER {start} {tag}")

    def _page(self, read, fields):
        page = programmer.read_page("PROGRAMMER", fields, read.start)
        t = self.target
        if ((page.revision, page.blind, page.selection, page.ids[:1]) !=
                (t.revision, t.blind, t.selected, (t.first,))
                or list(page.rows) != sorted(page.rows)):
            raise ValueError
        for p in self.pages.values():
            if (p.total != page.total or p.ids != page.ids
                    or (p.start < page.start and max(p.rows) >= min(page.rows))
                    or (p.start > page.start and min(p.rows) <= max(page.rows))):
                raise ValueError
        self.pages[read.start] = page
        levels = []
        for attr in "CMY":
            key = (t.first, attr)
            lo, hi = 0, (page.total-1) // programmer.PAGE
            cell = "-"
            for p in self.pages.values():
                if not p.rows:
                    break
                if key < min(p.rows):
                    hi = min(hi, p.start // programmer.PAGE - 1)
                elif key > max(p.rows):
                    lo = max(lo, p.start // programmer.PAGE + 1)
                else:
                    if key in p.rows:
                        cell = p.rows[key][0]
                    break
            else:
                if lo <= hi:
                    return self._program((lo+hi)//2 * programmer.PAGE)
            if cell != "-" and not cell.isdecimal():
                return self._block("CMY lié ou animé · Ouvrir le programmeur")
            levels.append(None if cell == "-" else int(cell))
        self._base(tuple(levels))

    def receive(self, line):
        if self.white and self.white.receive(line):
            return True
        read = self.pending
        if not read:
            return False
        head = line.split(" ", 3)
        if (len(head) < 3 or head[0] not in ("OK", "ERR")
                or head[1:3] != [read.verb, f"#{read.tag}"]):
            return False
        self.pending = None
        try:
            if (Target.read(self.v) != self.target or time.monotonic() >= read.until
                    or len(line) > 16384 or not line.isprintable()):
                raise ValueError
            if read.verb == "ACTIONCHECK":
                body = read.body[6:].encode("ascii").hex().upper()
                steps = 1 if self.candidates[0] == "MIX" else 3
                expected = (f"OK ACTIONCHECK #{read.tag} op=BATCH id=0 exists=0 steps={steps} "
                            f"body={body} revision={self.target.revision}")
                if line == expected:
                    self._load(self.candidates[0])
                elif steps == 1:
                    error = re.fullmatch(rf"ERR ACTIONCHECK #{read.tag} action 1 refusée \(F([1-9][0-9]{{0,4}}) sans triplet RGB ni CMY\)", line)
                    if not error or int(error[1]) > 65535:
                        raise ValueError
                    self._block(f"Aucun triplet RGB ou CMY sur F{error[1]} · Sélection inchangée")
                elif line in (f"ERR ACTIONCHECK #{read.tag} action {i} refusée (attribut absent de la sélection)"
                              for i in range(1, 4)):
                    self.candidates.pop(0)
                    self._probe()
                else:
                    raise ValueError
            elif head[0] == "OK":
                self._page(read, line.split(" ")[3:])
            else:
                raise ValueError
        except ValueError:
            self._block("Lecture non confirmée · Relire", True)
        self.v.request()
        return True

    def action(self, key):
        if not key or not key.startswith("color:"):
            return False
        if key.startswith("color:w") and ":" in key[7:]:
            key = self._activate(key)
            if not key:
                return True
        name = key[6:]
        if name == "settings":
            if not self.v.modal and self._windows():
                self.cancel()
                self.v.windows.picker_settings(self._focus, self.panel.settings)
        elif name in MODES:
            self.cancel()
            self._change(mode=name)
            self.cie_issue = ""
        elif key.startswith(book.PREFIX):
            if self.mode != "Book" or self.v.modal:
                return True
            self.cancel()
            option = key[len(book.PREFIX):]
            if option == "filter":
                self.v.windows.book_filter(self.book)
            else:
                self.book.setting(option)
                self._change(collection=self.book.group, view=self.book.view, sort=self.book.sort)
        elif self.mode == "CIE" and name in ("cie:constant", "cie:space", "cie:quality"):
            self.cancel()
            self.cie_issue = ""
            if name == "cie:constant":
                self._change(constant=not self.cie_constant)
            elif name == "cie:space":
                self._change(linear=not self.cie_linear)
            else:
                self.cie_issue = cie.NO_QUALITY
        elif name in ("RGB", "CMY", "HSV"):
            self.cancel()
            self._change(faders=name)
        elif name == "retry":
            self.reset()
        self.v.request()
        return True

    def _valid(self):
        return (self.source is not None and self.target is not None
                and (not self.book_only or self.mode == "Book")
                and self.target.process is self.v.process and self.target == Target.read(self.v))

    def _point(self, color):
        return cie.coordinates(color.rgb, self.cie_constant, self.cie_linear, self.panel.black)

    def cie_values(self):
        """x, y, B in fractions. Q has no calibrated model in this mixer."""
        if self.mode != "CIE" or not self._valid():
            return (None,)*4
        drag = self.drag
        point = (drag.point if drag and drag.point and drag.inside and not drag.issue
                 else self._point(self.source))
        return (*point, None)

    def _cie_key(self):
        if (self.mode == "CIE" and self._valid()
                and not getattr(getattr(self.v, "guard", None), "active", False)):
            return self._cie_session, self.panel, self.target, self.system, self.source.rgb, self.cie_constant, self.cie_linear
        return None

    def cie_stamp(self):
        """Snapshot at encoder contact. Do not acquire another at release."""
        return self._cie_key() if self.drag is None else None

    def cie_nudge(self, axis, delta, stamp):
        if (stamp is None or stamp != self.cie_stamp() or axis not in cie.AXES
                or type(delta) not in (int, float) or not -1 <= delta <= 1 or not delta):
            return False
        point = self._point(self.source)
        value = point[cie.AXES.index(axis)]
        if axis == "B" and value > 1:
            # Switching to constant Y can put a bright mix well above 100%.
            # A small detent must not implicitly throw away all that excess.
            self.cie_issue = cie.OVER
            self.v.request()
            return False
        if axis == "B" and (delta > 0 and value >= 1 or delta < 0 and not value):
            return False
        return self.cie_set(axis, _clamp(value+delta) if axis == "B" else value+delta, stamp)

    def cie_set(self, axis, value, stamp):
        if (stamp is None or stamp != self.cie_stamp() or axis not in cie.AXES
                or type(value) not in (int, float) or not 0 <= value <= 1):
            return False
        return self._apply_cie(cie.change(self._point(self.source), axis, value), axis)

    def _apply_cie(self, point, axis):
        try:
            rgb = cie.mix(point, self.cie_constant, self.cie_linear)
        except ValueError as error:
            self.cie_issue = str(error)
            self.v.request()
            return False
        if not point.b and axis != "B":
            self.panel.black = point.x, point.y
            self._cie_session = object()
            self.cie_issue = ""
            self.v.request()
            return False
        self._write(self.target, self.system, Color.from_rgb(rgb).channels(self.system))
        return True

    def _write(self, target, system, channels):
        if self.mixed:
            if system not in ("RGB", "CMY"):
                return
            if system == "CMY":
                channels = tuple(MAX - v for v in channels)
            system = "MIX"
        body = _batch(system, channels)
        self.reset()
        self.v.send(f"SURFEDIT {target.revision} {body}")

    def press(self, key, area, x, y):
        if not key or not key.startswith("color:"):
            return False
        control, key = key, self._activate(key)
        if key is None:
            return True
        if key.startswith(book.CHIP):
            self.cancel()
            item = self.book.lookup(key)
            if (item and self.mode == "Book" and self._valid() and area
                    and _inside(key, area, x, y)):
                self.drag = Gesture(self.target, key, area, self.source,
                                    Color.from_rgb(item.rgb, self.source.h),
                                    swatch=self.book.state, control=control, owner=self.panel)
                self.motion(x, y)
            return True
        special = key in cie.CONTROLS
        if not special and (not key or not key.startswith("color:")
                            or key[6:] not in (*FADERS, "W", "zero", "wheel", "field")):
            return False
        self.cancel()
        if self._valid() and area and _inside(key, area, x, y):
            color = self.source
            if key in WHITE_CONTROLS:
                if not self.white or not self.white.available:
                    return True
                color = replace(color, white=self.white.value)
            stamp = self.cie_stamp() if special else None
            if special and stamp is None:
                return True
            self.cie_issue = ""
            self.drag = Gesture(self.target, key, area, color, color, stamp=stamp,
                                control=control, owner=self.panel)
            self.motion(x, y)
        return True

    def motion(self, x, y):
        d = self.drag
        if not d:
            return False
        if (not self._valid() or d.target != self.target or not math.isfinite(x) or not math.isfinite(y)
                or d.owner is not self.panel
                or not any(area == d.area and name == d.control for area, name, _ in self.v.paint.hot)):
            self.cancel()
            return True
        if d.swatch is not None:
            if (self.mode != "Book" or self.book.state != d.swatch
                    or not self.book.lookup(d.key)):
                self.cancel()
                return True
            d.inside = self.v.paint.hit(x,y)[::2] == (d.control,d.area)
            self.v.request()
            return True
        a, b, c, z = d.area
        if d.key in WHITE_CONTROLS and (not self.white or not self.white.available):
            self.cancel()
            return True
        if d.stamp is not None and d.stamp != self._cie_key():
            self.cancel()
            return True
        if d.key[6:] in FADERS+"W" or d.stamp is not None and d.key != "color:cie:xy":
            margin = _inset(z-b)
            b, z = b+margin, z-margin
        u, v = _clamp((x-a)/(c-a)), _clamp((y-b)/(z-b))
        if d.stamp is not None:
            d.point = cie.aim(self._point(d.origin), d.key, u, v)
            try:
                d.preview = Color.from_rgb(cie.mix(d.point, self.cie_constant, self.cie_linear))
                d.issue = ""
            except ValueError as error:
                d.preview, d.issue = d.origin, str(error)
        else:
            d.preview = (replace(d.origin, white=0) if d.key == "color:zero"
                         else d.origin.adjust(d.key[6:], u, v))
        d.inside = _inside(d.key, d.area, x, y)
        self.v.request()
        return True

    def release(self, x, y):
        if not self.motion(x, y):
            return False
        d, self.drag = self.drag, None
        self.v.focused = None
        if d and d.inside:
            if d.swatch is not None:
                self._write(d.target,self.system,d.preview.channels(self.system))
            elif d.stamp is not None:
                if d.stamp == self.cie_stamp():
                    self._apply_cie(d.point, d.key.rsplit(":", 1)[-1])
            elif (d.key not in WHITE_CONTROLS and d.preview.rgb == d.origin.rgb and d.preview != d.origin
                    and not (d.preview.s and d.preview.v)):
                # Conserver la teinte choisie à saturation nulle sans activer du blanc.
                self.source = d.preview
            else:
                if d.key in WHITE_CONTROLS:
                    self._write(d.target,"W",(d.preview.white,))
                else:
                    self._write(d.target,self.system,d.preview.channels(self.system))
        self.v.request()
        return True


    def draw(self, p, box, *, transient=False, pane=None):
        scale = p.scale
        ident = pane.id if pane else None
        self._drawing = self._panel(ident)
        try:
            if self.mode in ("CIE", "Book") or getattr(self.v.screen, "preset_home", False):
                # Preset peut consacrer quatre colonnes au dialogue, indépendamment
                # du zoom du reste de l'écran. Garder les onglets à la même place.
                a, t, r, b = box
                p.scale = max(.78, min(max(.96, scale), (r-a)/308, (b-t)/176))
            canvas = _Controls(p,ident) if ident and ident != self._primary() else p
            self._draw(canvas, box, transient)
            if ident and ident == self._focus and len(self._windows()) > 1:
                a,t,r,b = box
                p.line(a,t+1,r,t+1,color=YELLOW,w=2)
        finally:
            self._drawing = None
            p.scale = scale

    def _draw(self, p, box, transient):
        drag = self.drag if self.drag and self.drag.owner is self.panel else None
        a, t, r, b = box
        s = p.scale
        w, h = r-a, b-t
        special = self.mode == "CIE"
        dialog = special or self.mode == "Book" or getattr(self.v.screen, "preset_home", False)
        p.box(*box, cie.BACKGROUND if special else PANE)
        if w < 140*s or h < 126*s:
            p.txt((a+r)/2, (t+b)/2, "Agrandir · Color", SOFT, 12, width=w-8)
            return
        valid = self._valid()
        color = drag.preview if drag else self.source if valid else WHITE_MIX
        head, foot = (round(29*s), round(23*s)) if dialog else (round(32*s), round(27*s))
        title_ink = WHITE if dialog else BLACK
        p.box(a, t, r, t+head, BAR if dialog else CAP)
        mid = t+head/2
        length = min(40*s, w*.16) if transient else 0
        frames = getattr(self.v.screen, "frames", None)
        if not transient and frames and frames.current:
            length = frames.title(p, (a,t,r,t+head))
        title = "Special Dialog" if dialog else "Color Picker"
        title_size = 14
        face = p.face(14,True)
        available = w-head-length
        tab_font = p.face(12)
        settings = self.panel.settings
        modes = settings.visible_tabs
        natural = [tab_font.measure(name)+10 for name in modes]
        # Afficher les noms complets avant de réserver une place à la mention Mode.
        title_room = face.measure(title)+13 if dialog else 0
        minimum = max(108,138*s) if length else max(120,145*s)
        room = min(available, max(minimum, available-title_room))
        if special and room >= sum(natural)+52*s:
            room -= 52*s
        if length and not transient:
            # Keep a separate target for dragging, even with five buttons.
            room = min(room, max(0,available-26))
        room = min(74*s*len(modes),room)
        end = r-length-room
        if transient:
            p.button((r-length,t,r,t+head),"screen:done","×",bg=BAR,size=20,tip="Fermer le Color Picker")
        left = end
        short = {"Wheel":"Whl", "Fader":"Fdr", "Book":"Bk"}
        if len(modes) < 2:
            widths = [room] if modes else []
        elif sum(natural) <= room:
            padding = (room-sum(natural))/len(modes)
            widths = [width+padding for width in natural]
        else:
            widths = [room/len(modes)] * len(modes)
            if "CIE" in modes:
                # Give the three-letter tab enough room regardless of its position.
                full = min(room*.36,max(room/len(modes),tab_font.measure("CIE")+8))
                widths = [full if name=="CIE" else (room-full)/(len(modes)-1) for name in modes]
        for name,width in zip(modes,widths):
            right = r-length if name == modes[-1] else left+width
            label = name if p.face(12).measure(name) <= right-left-7 else short.get(name,name)
            if p.face(12).measure(label) > right-left-7:
                label = {"Wheel":"○","Fader":"F","HSB":"H","Book":"B"}.get(name,name)
            p.button((left,t,right,t+head), "color:"+name, label, self.mode == name,
                     size=12, bg=SELECT if name == self.mode else BAR, tip=name)
            left = right
        p.box(a+3,t+3,a+head-3,t+head-3,_hex(color.rgb) if valid else DARK,BLACK)
        if not transient and self._drawing and self._windows():
            for offset in (-1,0,1):
                p.circle(a+head*(.5+offset*.17),mid,head*.052,WHITE,BLACK)
            p.region("color:settings",(a,t,a+head,t+head),"Special Dialog · Color / Edit Title Bar")
        point = issue = None
        if special and valid:
            point = drag.point if drag and drag.point else self._point(color)
            issue = drag.issue if drag else self.cie_issue
            if drag and not drag.inside:
                issue = ""
            elif not issue:
                if point.b > 1:
                    issue = cie.OVER
                elif not point.b:
                    issue = "Noir · xy local, relever B"
        if self.mode not in modes:
            title = self.mode
        mode_label = bool(modes) and special and end-a-head-6 >= face.measure(title)+52*s
        room = end-a-head-6 - (52*s if mode_label else 0)
        if dialog and face.measure(title) > room:
            title_size, face = 12, p.face(12,True)
        if face.measure(title) > room:
            title = "Color"
        if face.measure(title) <= room:
            p.txt(a+head+4, mid, title, title_ink, title_size, "w", True, room)
        if mode_label:
            p.txt(end-8,mid,"Mode",title_ink,13,"e",True)
            if point and end-a > 354*s:
                p.txt(end-60*s,mid,f"x {point.x:.4f}   y {point.y:.4f}",title_ink,13,"e",
                      width=end-a-214*s,mono=True)
        elif valid and end-a > 214*s:
            p.txt(end-8, mid, _hex(color.rgb).upper(), title_ink, 13, "e", True, mono=True)
            if end-a > 445*s:
                hsb = f"H {round(color.h*360)}°   S {round(color.s*100)}%   B {round(color.v*100)}%"
                p.txt(end-91*s,mid,hsb,title_ink,13,"e",width=end-a-230*s,mono=True)
        top, bottom = t+head+2, b-foot-2
        p.box(a, b-foot, r, b, KEY)
        has_white = valid and self.white and self.white.available
        footer = r - (getattr(frames,"handle_side",0) if not transient and frames and frames.current else 0)
        stop = footer-min(94*s, w*.32) if has_white else footer
        note = self.reason if self.target is not None else "En attente du moteur"
        paused = self.v.modal in ("poolcase", "windows") and self.v.live
        if paused:
            note = ("Édition en pause · Menu de case" if self.v.modal == "poolcase"
                    else "Édition en pause · Fenêtres")
        ink = SOFT
        if drag:
            note = "Aperçu local" if drag.inside else "Hors zone · Annulation"
            ink = YELLOW
        if issue:
            note, ink = issue, YELLOW
        if self.retry and not paused:
            p.button((a,b-foot,footer,b),"color:retry",note,fg=YELLOW,size=13)
        else:
            if valid:
                target = self.target
                origin = "Blind" if target.blind else "Direct"
                mix = "RGB + CMY" if self.mixed else self.system
                prefix = f"{origin} · {mix} · F{target.first} → {target.selected}"
                note = prefix + "   /   " + note
                if has_white:
                    note += ("   ·   W à régler", "   ·   W actif", "   ·   W inactif")[self.white.active]
                if target.blind:
                    ink = YELLOW
                if stop-a >= 452*s:
                    caption = "Approximation" if self.mode == "Book" else "Mix théorique"
                    p.txt(stop-7,b-foot/2,caption,DIM,12,"e")
            label = note
            if valid and stop-a < 452*s:
                label = f"{origin} · {mix} · " + (("Aperçu" if drag.inside else "Annuler")
                                                         if drag else "Théorique")
            if valid and drag and drag.swatch is not None and drag.inside:
                item = self.book.lookup(drag.key)
                if item:
                    suffix = "Approximation" if item.reference else "Aperçu"
                    label = f"{origin} · {mix} · {item.code} · {suffix} · {item.name}"
                    note = item.hint
            if issue:
                label = f"{origin} · {issue}" if stop-a >= 265*s else issue
                if issue == cie.NO_QUALITY and p.face(12).measure(label) > stop-a-13:
                    label = f"{origin} · Q indisponible"
            if not valid and w < 220*s and note.startswith("Aucun triplet"):
                label = "Pas de RGB/CMY"
            p.txt(a+7,b-foot/2,label,ink,12,"w",width=stop-a-(110*s if valid and stop-a >= 452*s else 13))
            p.region("color:info",(a,b-foot,stop,b),note)
        if has_white:
            p.button((stop,b-foot,footer,b),"color:zero","W = 0" if footer-stop >= 58*s else "W 0",
                     bool(drag and drag.key == "color:zero"), size=13, bg=BAR, bold=True,
                     tip="Activer le blanc à zéro sur la sélection sans modifier RGB")
            sample = color if drag and drag.key in WHITE_CONTROLS else replace(color, white=self.white.value)
        if special:
            white = cie.draw(p, (a,top,r,bottom), point, self.cie_constant, self.cie_linear, drag,
                             lambda name, width, height: self._image(p.canvas,name,width,height), _inset,
                             white=has_white, show_constant=settings.show_constant, show_space=settings.show_space)
            if has_white:
                _faders(p, white, "W", sample, True, drag)
            return
        if self.mode == "Book":
            self.book.draw(p, (a,top,r,bottom), color.rgb if valid else None,
                           drag.key if drag and drag.inside else "")
            return
        if has_white:
            room = min(72*s, w*.17)
            _faders(p, (r-room, top, r, bottom), "W", sample, True, drag)
            r -= room
            w -= room
        if self.mode == "Fader":
            if w < 338*s:
                for i, group in enumerate(("RGB","CMY","HSV")):
                    p.button((a+w*i/3,top,a+w*(i+1)/3,top+22*s), "color:"+group,
                             "HSB" if group == "HSV" else group, self.group == group, size=12)
                top += 22*s
            names = FADERS if w >= 338*s else self.group
            _faders(p, (a,top,r,bottom), names, color, valid, drag)
            return
        # La roue laisse place aux trois faders physiques sur un panneau large.
        side = min(72*s, w*.16)
        extra = w - side - (bottom-top)
        if self.mode == "Wheel" and extra > 144*s and self.system:
            room = min(extra, w*.44)
            _faders(p,(r-room,top,r,bottom),self.system,color,valid,drag)
            r -= room
        _faders(p,(r-side,top,r,bottom),"V",color,valid,drag)
        r -= side
        inset = math.ceil(6*s+2)
        if self.mode == "Wheel":
            radius = min(r-a, bottom-top)*.5 - inset
            cx, cy = (a+r)/2, (top+bottom)/2
            size = int(radius*2)
            bounds = (round(cx-size/2), round(cy-size/2), size, size)
            x = (1+math.cos(math.tau*color.h)*color.s)*.5
            y = (1-math.sin(math.tau*color.h)*color.s)*.5
            name = "wheel"
        else:
            bounds = (round(a+inset), round(top+inset), int(r-a-2*inset), int(bottom-top-2*inset))
            x, y = (color.h-1/3) % 1, 1-color.s
            name = "field"
        left, upper, width, height = bounds
        p._put("image", (left, upper), image=self._image(p.canvas,name,width,height), anchor="nw")
        if name=="wheel":
            # A native circle masks the nearest-neighbour edge at high magnification.
            stroke=min(2*inset,4*math.ceil(width/240)+2)
            p.circle(cx,cy,radius,stroke=PANE,w=stroke)
            p.circle(cx,cy,radius-stroke/2,stroke="#414149",w=1)
        if valid:
            xx, yy = left+x*(width-1), upper+y*(height-1)
            p.circle(xx,yy,5*s,stroke=BLACK,w=4)
            p.circle(xx,yy,5*s,stroke=WHITE,w=2)
            p.region("color:"+name, (left,upper,left+width-1,upper+height-1),
                     "Teinte et saturation · relâcher dans le champ pour appliquer")

    def _image(self, canvas, name, width, height):
        cache_key = (canvas, name, width, height)
        if cache_key not in self.photos:
            self.photos[cache_key] = _photo(*cache_key)
            while len(self.photos) > 1 and (len(self.photos) > 6 or
                    sum(w*h for _, _, w, h in self.photos) > 8_000_000):
                self.photos.popitem(last=False)
        self.photos.move_to_end(cache_key)
        return self.photos[cache_key]


def _inset(height):
    return min(8, height*.17)


def _gradient(name, value, mix):
    if name == "W":
        return _hex((round(value*MAX),)*3)
    if name == "H":
        return _hex(_rgb(value, 1, 1))
    if name == "S":
        return _hex(_rgb(mix.h, value, 1))
    if name == "V":
        return _hex(_rgb(mix.h, mix.s, value))
    index = FADERS.index(name)
    if index < 3:
        return _hex(tuple(int(value*MAX) if i == index else 0 for i in range(3)))
    return _hex(tuple(int((1-value)*MAX) if i == index-3 else MAX for i in range(3)))


def _faders(p, box, names, color, enabled, drag):
    a, top, r, b = box
    s = p.scale
    gap = min(14*s, (r-a)*.018) if len(names)>3 else 0
    w = (r-a-2*gap)/len(names)
    cap = min(25*s,(b-top)*.21)
    for i, name in enumerate(names):
        l = a + w*i + (i//3)*gap
        if i and not i%3:
            p.line(l-gap/2,top+4,l-gap/2,b-4)
        mid = l+w/2
        half = min(w*.27, 36*s)
        start, end = top+cap,b-cap
        margin = _inset(end-start)
        hi, lo = start+margin, end-margin
        value = color.level(name)
        active = drag and (drag.key == "color:"+name or name == "W" and drag.key == "color:zero")
        p.bevel(l+2, top, l+w-2, b, DARK, 3, LINE if enabled else KEY)
        label = NAMES[name]
        if w < (len(label)*9+12)*s:
            label = ("Bri" if w >= 38*s else "V") if name == "V" else name
        p.txt(mid,top+cap/2,label,YELLOW if active else WHITE,13,bold=True,width=w-4)
        p.box(mid-half-1,hi-1,mid+half+1,lo+1,BLACK)
        count = min(56,max(2,int(lo-hi)))
        for j in range(count):
            tint = _gradient(name, 1-j/(count-1), color)
            p.box(mid-half, hi+(lo-hi)*j/count, mid+half, hi+(lo-hi)*(j+1)/count, tint)
        for j in range(5):
            y = hi + (lo-hi)*j/4
            p.line(mid+half+2,y,mid+half+min(6,w*.16),y,color=DIM)
        if enabled and value is not None:
            y = lo - value*(lo-hi)
            size = min(w*.40, half+10*s)
            p.bevel(mid-size,y-5*s,mid+size,y+5*s,BAR,2,BLACK)
            p.line(mid-size+2,y,mid+size-2,y,color=YELLOW if active else WHITE,w=2)
            text = f"{round(value*360)}°" if name == "H" else f"{round(value*100)}%"
        else:
            text = "—"
        if enabled:
            hint = {"V": "Luminosité du mélange", "W": "White · blanc dédié, sans modifier RGB"}.get(name, name)
            p.region("color:"+name, (l+1,start,l+w-1,end), hint+" · aperçu avant relâchement")
        p.txt(mid,b-cap/2,text,WHITE if enabled else DIM,12,width=w-4)


@lru_cache(maxsize=256)
def _ramp(saturation):
    return bytes(255 - ((255-c)*saturation+127)//255 for c in range(256))


def _photo(canvas, name, width, height):
    """Champs originaux, indépendants de la position du curseur et du niveau."""
    zoom = max(1, math.ceil(max(width,height)/(1800 if name == "field" else 240)))
    cols, rows = max(2, math.ceil(width/zoom)), max(2, math.ceil(height/zoom))
    data = bytearray(f"P6\n{cols} {rows}\n255\n".encode("ascii"))
    if name == "cie":
        data = cie.field(cols, rows)
    elif name == "field":
        spectrum = bytes(int(255*c+.5) for i in range(cols)
                         for c in colorsys.hsv_to_rgb((i/(cols-1)+1/3) % 1, 1, 1))
        for j in range(rows):
            data.extend(spectrum.translate(_ramp(255-round(255*j/(rows-1)))))
    else:
        background = bytes.fromhex(PANE[1:])
        for j in range(rows):
            y = 1 - 2*j/(rows-1)
            for i in range(cols):
                x = 2*i/(cols-1)-1
                sat = math.hypot(x,y)
                if sat > 1:
                    data.extend(background)
                    continue
                h = math.atan2(y,x)/math.tau % 1
                r, g, b = colorsys.hsv_to_rgb(h,sat,1)
                data.extend((int(255*r+.5), int(255*g+.5), int(255*b+.5)))
    image = tk.PhotoImage(master=canvas, format="PPM", data=bytes(data))
    if zoom == 1:
        return image
    full = tk.PhotoImage(master=canvas, width=width, height=height)
    full.tk.call(str(full), "copy", str(image), "-zoom", zoom, zoom)
    return full


def _inside(key, area, x, y):
    a, b, c, z = area
    if not (a < c and b < z and a <= x <= c and b <= y <= z):
        return False
    return key != "color:wheel" or math.hypot(2*(x-a)/(c-a)-1, 2*(y-b)/(z-b)-1) <= 1.00001
