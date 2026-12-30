"""Local public-fixture preferences and cancellable refresh from the Library page."""
from dataclasses import dataclass
import queue
import re
import threading
import time

if __package__:
    from . import fixture_form as form, fixture_library as lib, fixture_ofl as shipped
    from . import local_files, surface_views
else:
    import fixture_form as form, fixture_library as lib, fixture_ofl as shipped
    import local_files, surface_views


DAY = 24*60*60
PREFS = re.compile(rb"ofl1 ([01]) ([01]) (0|[1-9][0-9]{0,11})\n")
NOT_READ = "Réglages OFL illisibles. Aucune connexion automatique."


def path():
    return surface_views.default_path().with_name("public-ofl")


@dataclass(frozen=True)
class Preferences:
    auto: bool = False
    cache: bool = False
    checked: int = 0

    def encode(self):
        return f"ofl1 {int(self.auto)} {int(self.cache)} {self.checked}\n".encode("ascii")

    def due(self, now):
        return self.auto and (not self.checked or now < self.checked or now-self.checked >= DAY)


class Options:
    def __init__(self, directory):
        self.file = local_files.LocalSetting(directory/"updates.txt", 64)
        self.value = Preferences()
        self.original = None
        self.valid = False

    def read(self):
        self.valid = False
        try:
            data = self.file.read()
        except FileNotFoundError:
            data = None
        if data is not None:
            match = PREFS.fullmatch(data)
            if not match:
                raise ValueError(NOT_READ)
            a, c, last = map(int, match.groups())
            self.value = Preferences(bool(a), bool(c), last)
        else:
            self.value = Preferences()
        self.original = data
        self.valid = True
        return self.value

    def save(self, auto, cache, checked):
        if not self.valid:
            raise ValueError(NOT_READ)
        pref = Preferences(auto, cache, checked)
        if not PREFS.fullmatch(pref.encode()):
            raise ValueError("Date de vérification OFL invalide.")
        surface_views._create_parent(self.file.path.parent)
        self.file.publish(pref.encode(), self.original)
        self.value, self.original = pref, pref.encode()


@dataclass(frozen=True)
class Public:
    commit: str
    sha256: str
    modes: tuple
    accepted: int
    pending: int
    source: str
    credits: tuple


def project(data):
    if data is None or not data.modes:
        raise ValueError("Aucun mode exploitable dans cette copie OFL.")
    return Public(data.commit, data.sha256, lib.supplied(data), len(data.modes),
                  len(data.unsupported), data.source, data.credits)


def work(directory, online, stop, mailbox):
    """Only plain data crosses the thread boundary. No references to Tk owners."""
    try:
        if __package__:
            from . import fixture_ofl_update as update
        else:
            import fixture_ofl_update as update
        if stop.is_set():
            return
        if online:
            data = update.update(directory, enabled=True, cancelled=stop.is_set)
        else:
            data = update.load(directory)
        result = project(data)
        note = ""
    except Exception as exc:
        result = None
        note = (str(exc)[:130] if isinstance(exc, ValueError) or type(exc) in (OSError, TimeoutError)
                else "Lecture OFL interrompue. Catalogue précédent conservé.")
    if not stop.is_set():
        mailbox.put((result, note))


class Panel:
    def __init__(self, owner):
        self.owner = owner
        self.options = Options(path())
        self.folder = path()/"cache"
        self.shown = False
        self.notice = ""
        self.pending = self.timer = None
        self.last_failed = False
        try:
            settings = self.options.read()
        except (OSError, ValueError):
            self.notice = NOT_READ
            return
        if settings.due(int(time.time())):
            self.begin(True)
        elif settings.cache and not lib.public():
            self.begin(False)

    def cancel(self):
        if self.pending:
            self.pending[0].set()
            self.pending = None
        if self.timer:
            self.owner.win.after_cancel(self.timer)
            self.timer = None

    def begin(self, online):
        if self.pending or not self.options.valid:
            return
        prefs = self.options.value
        try:
            if online:
                # Record the attempt so repeated openings during a network
                # failure will not contact the service every few seconds.
                self.options.save(prefs.auto, prefs.cache, int(time.time()))
            mailbox = queue.Queue(maxsize=1)
            stop = threading.Event()
            job = threading.Thread(target=work, args=(self.folder, online, stop, mailbox),
                                   daemon=True, name="Lanterne-OFL")
            job.start()
            self.pending = stop, mailbox, online
            self.timer = self.owner.win.after(80, self.poll)
        except (RuntimeError, ValueError, OSError):
            self.cancel()
            self.notice = "Vérification impossible. Relis les réglages de la bibliothèque."
            return
        self.notice = "Vérification Internet en cours…" if online else "Relecture de la copie locale…"

    def poll(self):
        self.timer = None
        v = self.owner
        if not self.pending or v.closed:
            return
        stop, mailbox, online = self.pending
        try:
            result, note = mailbox.get_nowait()
        except queue.Empty:
            self.timer = v.win.after(80, self.poll)
            return
        self.pending = None
        if stop.is_set():
            return
        self.notice = note
        pref = self.options.value
        if result:
            try:
                if self.options.file.read() != self.options.original:
                    raise ValueError("Réglages modifiés ailleurs.")
                if online and not pref.cache:
                    self.options.save(pref.auto, True, pref.checked)
                self.install(result)
                if online:
                    self.notice = "Catalogue public à jour. Fiches personnelles et spectacle conservés."
                else:
                    self.notice = "Copie locale relue." if not self.last_failed else self.last_failed
            except (OSError, ValueError):
                self.notice = "Catalogue non appliqué. Rouvre Library pour relire les réglages."
        elif online and pref.cache and not lib.public():
            self.last_failed = note
            self.begin(False)
        v.request()

    def install(self, catalog):
        v = self.owner
        lib.set_public(catalog)
        # Never reinterpret a prepared show proposal, an open profile editor,
        # or an exchange that has already been reviewed. Re-bind a list cursor
        # only to exactly the same entry, even if a new item sorts before it.
        if not v.job.plan and not v.current and v.field == "filter":
            selected = v.visible[v.index] if 0 <= v.index < len(v.visible) else None
            fold, brands = set(v.fold), dict(v.brands)
            v.refilter = True
            v.update()
            v.fold, v.brands = fold, brands
            v.collapse()
            if selected is not None:
                v.index = v.visible.index(selected) if selected in v.visible else -1
                v.first = max(0, v.index-v.lines//2)
        else:
            v.refilter = True
        desk = v.desk
        if getattr(desk, "surface", None):
            for view in desk.surface.displays.all():
                view.patch.refresh_types(None)

    def action(self, key):
        v = self.owner
        if key == "ofl" and not self.shown:
            if v.job.plan or v.field != "filter" or v.current or v.picker or v.files:
                return
            self.shown = True
            v.entry.place_forget()
            v.canvas.focus_set()
        elif not self.shown:
            return
        elif key in ("cancel", "ofl:back"):
            self.shown = False
            v.win.after_idle(v.focus)
        elif not self.options.valid:
            self.notice = NOT_READ
        elif key == "ofl:stop" and self.pending:
            self.cancel()
            self.notice = "Vérification interrompue."
        elif key == "ofl:check" and not self.pending:
            self.last_failed = False
            self.begin(True)
        elif key in ("ofl:auto", "ofl:shipped"):
            prefs = self.options.value
            self.cancel()
            self.last_failed = False
            try:
                if key == "ofl:shipped":
                    self.options.save(False, False, 0)
                    self.install(None)
                    self.notice = "Catalogue fourni restauré. Mise à jour automatique désactivée."
                else:
                    self.options.save(not prefs.auto, prefs.cache, prefs.checked)
                    if prefs.auto:
                        self.notice = "Vérification automatique désactivée."
                    elif self.options.value.due(int(time.time())):
                        self.begin(True)
                    else:
                        self.notice = "Vérification automatique activée pour les prochaines ouvertures."
            except (OSError, ValueError):
                self.notice = "Choix non confirmé. Rouvre Library pour relire les réglages."
        v.request()

    def draw(self, w, h, step):
        p = self.owner.paint
        form.header(p, (1, 1, w-1, step+3), "Insert New Fixtures    /    Library", "Open Fixture Library")
        x, r = 14, w-14
        y = step+8
        form.key(p, (x, y, x+126, y+step), "ofl:back", "‹   Library")
        p.txt(x+145, y+step/2, "Catalogue public   ·   OFL", form.YELLOW, 18, "w", True)
        y += step+9
        current = lib.public()
        if current:
            mode = "Copie locale"
            commit = current.commit
            accepted, pending = current.accepted, current.pending
        else:
            mode = "Fourni avec GrandFA"
            commit = shipped.SOURCE.rsplit("/",1)[-1]
            accepted, pending = len(shipped.MODES), len(shipped.UNSUPPORTED)
        p.box(x, y, r, y+2*step, form.HEAD)
        p.txt(x+13, y+step*.51, f"{mode}    /    {commit[:12]}", form.WHITE, 16, "w", True)
        p.txt(x+13, y+step*1.5, f"{accepted} modes lisibles    ·    {pending} modes non pris en charge",
              form.SOFT, 14, "w", width=r-x-30)
        y += step*2+9
        rows = (
            "La mise à jour vérifie le catalogue public sur GitHub, puis garde une copie sur cet ordinateur.",
            "GrandFA ne transmet ni spectacle ni profil personnel. Ton patch garde le mode DMX que tu as choisi.",
            "En mode automatique, GrandFA vérifie à l’ouverture de Library, une fois par 24 h au maximum.",
            "Une fiche OFL est une contribution. Compare ses canaux avec la notice avant d’armer une sortie.",
        )
        for text in rows:
            form.wrap(p, x+6, y+8, r-x-18, text, form.SOFT, 13, 2)
            y += 37
        bh = step+6
        b = h-12
        prefs = self.options.value
        p.box(x, b-3*bh, r, b-bh-5, form.KEY)
        checked = (time.strftime("%d.%m.%Y   %H:%M",time.localtime(prefs.checked))
                   if 0 < prefs.checked <= 2147483647 else "Aucune")
        p.txt(x+12,b-2.57*bh, "Dernière tentative    "+checked, form.SOFT, 13, "w")
        p.txt(x+12,b-1.6*bh, self.notice or "Fonctionne également hors ligne.", form.CYAN, 14, "w",
              width=r-x-20)
        delta = (r-x)/3
        form.key(p, (x,b-bh,x+delta,b), "ofl:auto" if self.options.valid else "",
                 "Auto   ·   "+("On" if prefs.auto else "Off"), prefs.auto)
        form.key(p, (x+delta,b-bh,x+2*delta,b),
                 ("ofl:stop" if self.pending else "ofl:check") if self.options.valid else "",
                 "Interrompre" if self.pending else "Vérifier maintenant")
        form.key(p, (x+2*delta,b-bh,r,b), "ofl:shipped" if self.options.valid else "", "Catalogue fourni")
