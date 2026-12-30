"""Bibliothèque locale de types simples. Aucun accès au moteur ni au spectacle."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import tkinter as tk
from tkinter import ttk

if __package__:
    from . import fixture_library as lib, local_files, patchbay, profiles, sceneio, surface_views
    from .local_files import LocalSetting, writer
else:
    import fixture_library as lib, local_files, patchbay, profiles, sceneio, surface_views
    from local_files import LocalSetting, writer

SOURCE = "Utilisateur"
FORMAT = "lanterne-user-fixtures"
LIMIT, CAPACITY = 2 * 1024 * 1024, 1024
GDTF_LIMIT = 16 * 1024 * 1024
FIELDS = ("manufacturer", "model", "mode")
TITLES = ("Fabricant", "Modèle", "Mode")
CONFLICT = "Ce fabricant, ce modèle et ce mode existent déjà. Choisis un autre nom."
CHANGED = "Bibliothèque modifiée ailleurs. Relis-la avant d’enregistrer."
STALE = "Le profil à modifier a changé. Rouvre-le depuis la bibliothèque."


def default_path():
    return surface_views.default_path().with_name("user-fixtures.json")


def _key(entry):
    return tuple(map(lib.normalized, entry.fields))


def profile(manufacturer, model, mode, token, note=""):
    """The stored fields must round-trip as L1 identity text in a future patch."""
    for title, value in zip(TITLES, (manufacturer, model, mode)):
        try:
            if (type(value) is not str or not 1 <= len(value) <= 192 or not value.isprintable()
                    or not lib.normalized(value)):
                raise ValueError
            sceneio.library_text(value.encode("utf-8").hex().upper(), 192)
        except ValueError:
            raise ValueError(f"{title} attendu, texte lisible de 1 à 192 octets.") from None
    if (type(note) is not str or len(note) > 1024 or not note.isprintable()
            or len(note.encode("utf-8")) > 1024 or note != note.strip()):
        raise ValueError("Note facultative sur une ligne, 1 024 octets au maximum.")
    if type(token) is not str:
        raise ValueError("Plan des canaux absent.")
    profiles.span(token)
    return lib.Model(manufacturer, model, mode, token, note=note, source=SOURCE)


def with_span(token, span):
    """ModeEditor edits mapped slots. A reserved tail is a separate choice."""
    mapping = profiles.parse(token)
    last = max(n for pair in mapping.values() for n in pair)
    width = patchbay.number(span, "Empreinte", 512) if span.strip() else last
    if width < last:
        raise ValueError(f"Le dernier canal utilisé est le {last}. Augmente l’empreinte ou laisse-la vide.")
    if width == profiles.span(token):
        return token
    body = token.partition(",RESERVED=")[0]
    if width > last:
        body = profiles.BUILTINS.get(body, body) + f",RESERVED={width}"
    profiles.span(body)
    return body


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Champ en double dans la bibliothèque.")
    return obj


def _version(raw):
    if raw != "1":
        raise ValueError("Version ou valeur numérique inconnue. Fichier conservé.")
    return 1


class _Truncated(ValueError):
    pass


def _decode(raw, taken):
    try:
        doc = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique, parse_int=_version,
                         parse_float=_version, parse_constant=_version)
    except (json.JSONDecodeError, UnicodeError, RecursionError):
        raise _Truncated("Fichier de profils illisible ou incomplet.") from None
    if (type(doc) is not dict or doc.keys() != {"format", "version", "profiles"}
            or doc["format"] != FORMAT or type(doc["version"]) is not int or doc["version"] != 1):
        raise ValueError("Format de bibliothèque inconnu. Fichier conservé.")
    rows = doc["profiles"]
    if type(rows) is not list or len(rows) > CAPACITY:
        raise ValueError(f"Liste de {CAPACITY} modes au maximum attendue.")
    entries = []
    used = set()
    for i, row in enumerate(rows, 1):
        try:
            if type(row) is not dict or row.keys() - {"note"} != {*FIELDS, "token"}:
                raise ValueError("Champs du profil incomplets ou inconnus.")
            entry = profile(**row)
            key = _key(entry)
            if key in used or key in taken:
                raise ValueError(CONFLICT)
            used.add(key)
            entries.append(entry)
        except ValueError as error:
            raise ValueError(f"Profil {i} · {error}") from None
    return tuple(entries)


def _encode(entries):
    entries = tuple(entries)
    if any(getattr(m, "cells", 1) != 1 for m in entries):
        raise ValueError("Une matrice ne peut pas être exportée comme une fiche simple.")
    rows = [dict(zip(FIELDS, m.fields), token=m.token, note=m.note) for m in entries]
    doc = {"format": FORMAT, "version": 1, "profiles": rows}
    data = (json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    if len(data) > LIMIT:
        raise ValueError("Bibliothèque trop volumineuse. Limite de 2 Mio.")
    return data


@dataclass(frozen=True)
class Incoming:
    file: LocalSetting
    data: bytes
    entries: tuple
    conflicts: frozenset
    skipped: tuple = ()

    @property
    def format_name(self):
        return self.file.path.suffix[1:].upper()


def _from_gdtf(data):
    """Réutiliser les mêmes critères que la copie individuelle d'un mode GDTF."""
    if __package__:
        from .exchange import inspect_fixture
    else:
        from exchange import inspect_fixture
    report = inspect_fixture(data)
    if not report.manufacturer.strip() or not report.model.strip():
        raise ValueError("Fabricant ou modèle absent du GDTF. Utilise l’import du patch pour "
                         "compléter la fiche d’un mode.")
    accepted, skipped, keys = [], [], {}
    for index, mode in enumerate(report.items):
        try:
            draft = lib.gdtf_draft(report, index)
            entry = profile(*draft.fields, draft.token, draft.note)
        except ValueError as problem:
            reason = mode.error or str(problem)
            skipped.append((mode.mode, " ".join(reason.split())[:250]))
        else:
            keys[_key(entry)] = keys.get(_key(entry), 0) + 1
            accepted.append(entry)
    rows = []
    for entry in accepted:
        if keys[_key(entry)] != 1:
            skipped.append((entry.mode, "Nom de mode ambigu dans ce GDTF."))
        else:
            rows.append(entry)
    if not rows:
        reasons = " · ".join(f"{name} — {why}" for name, why in skipped[:3])
        raise ValueError("Aucun mode simple à enregistrer. Conserve le GDTF pour l’import du patch. "
                         + reasons)
    return tuple(rows), tuple(skipped)


def _from_qxf(data):
    if __package__:
        from . import fixture_qxf
    else:
        import fixture_qxf
    fixture = fixture_qxf.read(data)
    skipped = fixture.skipped + tuple(
        (item.name, "Plusieurs FID requis, import de fiche simple impossible.")
        for item in fixture.strips)
    if not fixture.modes:
        raise ValueError("Aucun mode QXF utilisable. " + " · ".join(
            f"{mode} — {reason}" for mode, reason in skipped[:4]))
    entries = tuple(profile(fixture.make, fixture.model, item.name, item.token, item.detail)
                    for item in fixture.modes)
    return entries, skipped


def _selection(available, selected):
    """Always publish the exact inspected rows in file order."""
    selected = tuple(selected)
    wanted = set(selected)
    rows = tuple(m for m in available if m in wanted)
    if not rows or len(rows) != len(selected):
        raise ValueError("Sélection vide, en double ou modifiée. Vérifie les fiches.")
    return rows


def _write_new(target, data):
    # A save dialog's existence check can race another creator. Never
    # replace a destination or create a permanent lock alongside an export.
    name = target.path.name
    with target._open() as folder:
        fd = folder.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
        identity = None
        try:
            with os.fdopen(fd, "wb") as stream:
                try:
                    if stream.write(data) != len(data):
                        raise OSError("Export incomplet.")
                    stream.flush()
                    os.fsync(fd)
                except OSError:
                    # On exFAT the provisional identifier can change on close.
                    # Only unlink our open file, never a replacement.
                    identity = local_files._regular(os.fstat(fd))
                    if folder.fd is not None:
                        local_files._discard(folder, name, identity)
                        identity = None
                    raise
                identity = local_files._regular(os.fstat(fd))
            if folder.fd is not None:
                os.fsync(folder.fd)
            if (local_files._regular(folder.meta(name)) != identity
                    or local_files._read(folder, name, LIMIT) != data):
                raise ValueError("Export non confirmé à la relecture.")
        except (OSError, ValueError):
            if identity is not None:
                local_files._discard(folder, name, identity)
            raise


class Library:
    """Un aperçu épingle le dossier et les octets lus, y compris pour la reprise."""
    def __init__(self, base, *, path=None):
        path = default_path() if path is None else Path(path)
        if (not path.is_absolute() or ".." in path.parts or str(path).startswith(("//", "\\\\"))
                or path.suffix != ".json"):
            raise ValueError("Fichier JSON local absolu attendu.")
        self.main = LocalSetting(path, LIMIT)
        self.previous = LocalSetting(path.with_suffix(".previous.json"), LIMIT)
        self.taken = {_key(m) for m in base}
        # Une nouvelle fiche livrée ne doit jamais invalider la collection
        # locale ou sa copie de reprise. Les nouveaux imports restent filtrés.
        self._original_keys = ({_key(m) for m in lib.original_catalog()}
                               if base is lib.builtins() else self.taken)
        self.entries = ()
        self._incoming = None
        self.ready = False
        self._original = self._copy = None
        self.recovery = ()

    @staticmethod
    def _read(setting):
        try:
            return setting.read()
        except FileNotFoundError:
            if setting.directory is not None:
                raise
            return None

    def load(self):
        self.ready = False
        self._incoming = None
        self.entries = self.recovery = ()
        self._original = self._copy = None
        raw = self._read(self.main)
        self._original = raw
        if raw is not None:
            try:
                self.entries = _decode(raw, self._original_keys)
            except _Truncated:
                self._offer_recovery()
                raise
        else:
            self._offer_recovery()
            if self._copy is not None:
                raise ValueError("Bibliothèque absente. Une copie de reprise est disponible.")
        self.ready = True
        return self.entries

    def _offer_recovery(self):
        backup = self._read(self.previous)
        if backup is not None:
            self.recovery = _decode(backup, self._original_keys)
            self._copy = backup

    @property
    def can_restore(self):
        return self._copy is not None and not self.ready

    def restore(self):
        """Only an explicit recovery can publish a previously inspected copy."""
        if not self.can_restore:
            raise ValueError("Aucune copie vérifiée à reprendre.")
        data, self._copy = self._copy, None
        with writer(self.main.path.with_suffix(".guard")):
            if self.previous.read() != data or self.main.read() != self._original:
                raise ValueError(CHANGED)
            self.main.publish(data, self._original)
        return self.load()

    def save(self, entry, *, original=None):
        if not self.ready:
            raise ValueError("Relis la bibliothèque avant d’enregistrer.")
        if (not isinstance(entry, lib.Model) or entry.source != SOURCE
                or entry != profile(*entry.fields, entry.token, entry.note)):
            raise ValueError("Seuls les profils utilisateur peuvent être enregistrés.")
        if original is not None and original not in self.entries:
            raise ValueError(STALE)
        key = _key(entry)
        if (key in self.taken and (original is None or key != _key(original))
                or any(key == _key(m) for m in self.entries if m != original)):
            raise ValueError(CONFLICT)
        rows = tuple(entry if m == original else m for m in self.entries)
        if original is None:
            rows += (entry,)
        self._publish(rows)
        return entry

    def delete(self, entry):
        if not self.ready or entry not in self.entries:
            raise ValueError("Fiche utilisateur absente ou modifiée. Relis la bibliothèque.")
        self._publish(tuple(m for m in self.entries if m != entry))

    def _transfer(self, path, *, importing=False):
        path = Path(path)
        valid = (".json", ".qxf", ".gdtf") if importing else (".json",)
        if (not self.ready or not path.is_absolute() or ".." in path.parts
                or path.suffix.lower() not in valid or ":" in path.name
                or str(path).startswith(("//", "\\\\"))):
            if importing:
                raise ValueError("Relis la bibliothèque et choisis un fichier JSON, GDTF ou QXF local.")
            raise ValueError("Relis la bibliothèque et choisis un fichier JSON local.")
        if any(str(path).casefold() == str(s.path).casefold() for s in (self.main, self.previous)):
            raise ValueError("Choisis un fichier distinct de la bibliothèque et de sa copie.")
        return LocalSetting(path, GDTF_LIMIT if path.suffix.lower() == ".gdtf" else LIMIT)

    def export_profiles(self, path, selected):
        target = self._transfer(path)
        rows = _selection(self.entries, selected)
        data = _encode(rows)
        with writer(self.main.path.with_suffix(".guard")):
            if self.main.read() != self._original:
                self.ready = False
                raise ValueError(CHANGED)
        # Slow removable media must not hold the library writer lock.
        _write_new(target, data)

    def preview_import(self, path):
        self._incoming = None
        source = self._transfer(path, importing=True)
        data = source.read()
        if data is None:
            raise ValueError("Fichier introuvable.")
        if source.path.suffix.lower() == ".qxf":
            rows, skipped = _from_qxf(data)
        elif source.path.suffix.lower() == ".gdtf":
            rows, skipped = _from_gdtf(data)
        else:
            rows, skipped = _decode(data, set()), ()
        if not rows:
            raise ValueError("Le fichier ne contient aucune fiche.")
        used = self.taken | {_key(m) for m in self.entries}
        conflicts = frozenset(m for m in rows if _key(m) in used)
        self._incoming = Incoming(source, data, rows, conflicts, skipped)
        return self._incoming

    def import_profiles(self, incoming, selected):
        if not self.ready or incoming is None or incoming is not self._incoming:
            raise ValueError("Rouvre le fichier avant de confirmer l’import.")
        rows = _selection(incoming.entries, selected)
        if incoming.conflicts.intersection(rows):
            raise ValueError("Décoche les modes déjà présents. Aucune fiche remplacée.")
        if incoming.file.read() != incoming.data:
            self._incoming = None
            raise ValueError("Fichier modifié depuis l’aperçu. Rouvre-le.")
        self._publish(self.entries + rows)
        return rows

    def _publish(self, rows):
        if len(rows) > CAPACITY:
            raise ValueError(f"Limite de {CAPACITY} modes utilisateur atteinte.")
        data = _encode(rows)
        if _decode(data, self._original_keys) != rows:
            raise ValueError("Écart dans les profils à enregistrer.")

        # Serialize the two publications. A failed primary replacement leaves
        # the previous good version. A failed first save is never auto-applied.
        self.ready = False
        if self.main.directory is None:
            surface_views._create_parent(self.main.path.parent)
        with writer(self.main.path.with_suffix(".guard")):
            if self.main.read() != self._original:
                raise ValueError(CHANGED)
            previous = self.previous.read()
            if previous is not None:
                if self._original is None:
                    raise ValueError(CHANGED)
                _decode(previous, self.taken)
            backup = self._original or data
            if previous is None or (previous != backup and data != self._original):
                self.previous.publish(backup, previous)
            if data != self._original:
                self.main.publish(data, self._original)
        self.entries, self._original, self.ready = rows, data, True
        self._incoming = None


def models(base, *, path=None):
    """Read only. No directory or files are created when starting a new desk."""
    try:
        return Library(base, path=path).load()
    except (OSError, ValueError) as error:
        reason = str(error) if isinstance(error, ValueError) else "Accès aux profils impossible."
        raise ValueError(f"Bibliothèque utilisateur · {reason}") from error


def _copy_name(name):
    suffix = " · Copie"
    while len((name + suffix).encode("utf-8")) > 192:
        name = name[:-1]
    return name.rstrip() + suffix


class Editor:
    """Only a successful explicit save returns a Model to the caller."""
    def __init__(self, desk, model=None, *, duplicate=False, imported=False, on_saved=None, path=None):
        self.desk, self.on_saved = desk, on_saved
        self.source = model
        self.imported = imported
        self.original = model if model and model.source == SOURCE and not duplicate and not imported else None
        self.library = Library(lib.builtins(), path=path)
        self.closed = self.confirm_restore = False
        self.editor = None
        self.token = model.token if model else "DIM"
        fields = dict(zip(FIELDS, model.fields if model else ("", "", "")))
        fields["span"] = self.token.partition(",RESERVED=")[2]
        fields["note"] = model.note if model else ""
        title, first = "Créer un type de projecteur", "manufacturer"
        if self.original:
            title, first = "Modifier le profil utilisateur", "mode"
        elif model and imported:
            title = "Enregistrer le mode GDTF dans Library"
            first = next((k for k in FIELDS if not fields[k]), "mode")
        elif model:
            title, first = "Dupliquer le profil", "mode"
            fields["mode"] = _copy_name(model.mode)
        self.win = tk.Toplevel(desk.root, bg=patchbay.BG)
        self.win.title("GrandFA   /   " + title)
        self.win.minsize(700, 452)
        self.win.geometry(f"{min(932,max(700,self.win.winfo_screenwidth()-68))}x"
                          f"{min(566,max(452,self.win.winfo_screenheight()-116))}")
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Destroy>", self._destroy)
        self.win.bind("<Escape>", lambda _: self.close())
        self.win.bind("<Control-s>", lambda _: self.save())
        self.win.bind("<Command-s>", lambda _: self.save())
        self.vars = {key: tk.StringVar(self.win, value) for key, value in fields.items()}
        self.entries = {}
        self._build(title)
        self._span_watch = self.vars["span"].trace_add("write", self.preview)
        self.reload()
        self.entries[first].focus_set()
        if first == "mode":
            self.entries[first].selection_range(0, "end")

    def _build(self, title):
        p, win = patchbay, self.win
        style = ttk.Style(win)
        style.configure("Fixture.TButton", font=("Helvetica", -13, "bold"), padding=(8, 5),
                        width=-2, anchor="center")
        style.map("Save.Fixture.TButton",
                  background=[("disabled", p.PANEL), ("pressed", p.INK), ("!disabled", p.ACCENT)],
                  foreground=[("disabled", p.DIM), ("!disabled", p.BG)])
        top = tk.Frame(win, bg=p.CAP, padx=10, pady=7)
        top.pack(fill="x")
        p.text(top, title, p.INK, -17).pack(side="left")
        p.text(top, "Bibliothèque utilisateur", p.DIM, -14).pack(side="right")

        foot = tk.Frame(win, bg=p.DARK, padx=8, pady=7)
        foot.pack(side="bottom", fill="x")
        ttk.Button(foot, text="Relire", command=self.reload, style="Fixture.TButton").pack(side="left")
        self.restore_button = ttk.Button(foot, text="Reprendre la copie", command=self.restore,
                                         style="Fixture.TButton")
        self.publish = ttk.Button(foot, text="Enregistrer", command=self.save, style="Save.Fixture.TButton")
        self.publish.pack(side="right")
        ttk.Button(foot, text="Annuler", command=self.close, style="Fixture.TButton").pack(side="right", padx=6)
        self.hint = p.text(win, color=p.DIM, size=-13, wraplength=665, justify="left", anchor="w", height=2)
        self.hint.pack(side="bottom", fill="x", padx=10, pady=3)

        note = tk.Frame(win, bg=p.PANEL, padx=8, pady=5)
        note.pack(side="bottom", fill="x", padx=6)
        p.text(note, "Note", p.INK, -14).pack(side="left", padx=(0, 10))
        self.entries["note"] = p.edit_field(note, self.vars["note"], 20)
        self.entries["note"].pack(side="left", fill="x", expand=True, ipady=5)

        body = tk.Frame(win, bg=p.BG)
        body.pack(fill="both", expand=True, padx=6, pady=6)
        body.columnconfigure((0, 1), weight=1, uniform="halves")
        body.rowconfigure(0, weight=1)
        left = tk.Frame(body, bg=p.PANEL, padx=10, pady=8)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 3))
        left.columnconfigure(1, weight=1)
        for i, (key, text) in enumerate(zip((*FIELDS, "span"), (*TITLES, "Empreinte"))):
            p.text(left, text, p.DIM, -14).grid(row=i, column=0, sticky="w", padx=(0, 12))
            self.entries[key] = p.edit_field(left, self.vars[key], 16)
            self.entries[key].grid(row=i, column=1, sticky="ew", ipady=5, pady=4)
        p.text(left, "Vide = dernier canal utilisé. Augmente la valeur pour réserver la fin du mode.",
               p.DIM, -12, anchor="w", justify="left", wraplength=306).grid(
                   row=4, column=0, columnspan=2, sticky="ew", pady=4)
        self.channels_button = ttk.Button(left, text="Modifier les canaux…", command=self.channels,
                                          style="Fixture.TButton")
        self.channels_button.grid(row=5, column=0, columnspan=2, sticky="ew", pady=5)
        caution = ("Mode de départ · DIM sur le canal 1" if not self.source else
                   "Copie du plan DMX uniquement. Le fichier GDTF d’origine est conservé." if self.imported else
                   "Seule cette fiche utilisateur sera modifiée." if self.original else
                   "Copie locale · original conservé")
        p.text(left, caution, p.ACCENT, -12, wraplength=306, justify="left").grid(
            row=6, column=0, columnspan=2, sticky="w", pady=3)

        right = tk.Frame(body, bg=p.PANEL)
        right.grid(row=0, column=1, sticky="nsew", padx=(3, 0))
        self.summary = p.text(right, "", p.ACCENT, -13, anchor="w")
        self.summary.pack(fill="x", padx=8, pady=6)
        self.tree = p.table(right, [("channel", "Canal", 64), ("attr", "Attribut", 122),
                                     ("part", "Résolution", 112)], selectmode="browse", height=7)
        self.tree.tag_configure("unused", foreground=p.DIM)
        self.tree.tag_configure("even", background=p.DARK)
        self.tree.bind("<Double-Button-1>", lambda _: self.channels())
        self.tree.bind("<Return>", lambda _: self.channels())

    def _destroy(self, event):
        if event.widget is self.win:
            self.closed = True
            self.editor = None
            if getattr(self, "_span_watch", None):
                self.vars["span"].trace_remove("write", self._span_watch)
                self._span_watch = None
            if getattr(self.desk, "user_fixture", None) is self:
                self.desk.user_fixture = None

    def close(self):
        if not self.closed:
            self.win.destroy()
        return "break"

    def _error(self, error):
        message = (str(error) if isinstance(error, ValueError) else
                   "Opération non confirmée. Vérifie l’accès aux fichiers et choisis Relire.")
        self.hint.configure(text="Bibliothèque utilisateur · " + message, fg=patchbay.ERROR)
        if not self.library.ready:
            self.publish.configure(state="disabled")

    def _hint(self):
        self.hint.configure(fg=patchbay.DIM, text="Disponible dans tous tes spectacles sur ce poste. "
                            "Aucun patch existant ne change.\nVérifie les canaux et le mode sur le projecteur.")

    def _locked(self):
        surface = getattr(self.desk, "surface", None)
        if surface and surface.guard.active:
            self.hint.configure(text="Déverrouille le pupitre avant de continuer.", fg=patchbay.GOLD)
            return True
        return False

    def reload(self):
        if self.closed:
            return
        self.confirm_restore = False
        self.restore_button.pack_forget()
        self.publish.configure(state="disabled")
        try:
            rows = self.library.load()
            if self.original and self.original not in rows:
                raise ValueError(STALE)
            if not self.token:
                raise ValueError("Pas de canaux à copier. Crée un type depuis la notice du projecteur.")
        except (ValueError, OSError) as error:
            self.preview()
            self._error(error)
            if self.library.can_restore:
                self.restore_button.configure(text="Reprendre la copie")
                self.restore_button.pack(side="left", padx=5)
            return
        self.publish.configure(state="normal")
        self.preview()

    def restore(self):
        if self.closed or not self.library.can_restore or self._locked():
            self.confirm_restore = False
            return
        if not self.confirm_restore:
            self.confirm_restore = True
            self.restore_button.configure(text="Confirmer la reprise")
            self.hint.configure(fg=patchbay.GOLD,
                                text=f"Remplacer le fichier par la copie de {len(self.library.recovery)} mode(s) ? "
                                     "Les modifications plus récentes peuvent manquer. Relire pour annuler.")
            return
        self.confirm_restore = False
        self.restore_button.pack_forget()
        try:
            self.library.restore()
        except (ValueError, OSError) as error:
            self._error(error)
            return
        refresh = getattr(self.desk, "refresh_fixture_library", None)
        if refresh:
            refresh()
        else:
            lib.reload_library()
        self.reload()

    def _planned(self):
        return with_span(self.token, self.vars["span"].get())

    def preview(self, *_):
        if self.closed:
            return
        self.tree.delete(*self.tree.get_children())
        if not self.token:
            self.summary.configure(text="Canaux non disponibles")
            self.channels_button.configure(state="disabled")
            return
        try:
            token = self._planned()
        except ValueError as error:
            self.summary.configure(text="Empreinte à corriger")
            self._error(error)
            return
        if self.library.ready and self.publish.instate(("!disabled",)):
            self._hint()
        self.summary.configure(text=patchbay.description(token))
        assigned = {}
        for attr, offsets in profiles.parse(token).items():
            for i, n in enumerate(offsets):
                assigned[n] = attr, ("8 bits" if len(offsets) == 1 else ("16 bits · fort", "16 bits · fin")[i])
        for n in range(1, profiles.span(token)+1):
            attr, part = assigned.get(n, ("Réservé", "—"))
            tags = ("even",) if n % 2 == 0 else ()
            if n not in assigned:
                tags += ("unused",)
            self.tree.insert("", "end", iid=str(n), values=(n, attr, part), tags=tags)

    def channels(self):
        if self.closed or not self.token:
            return
        if self.editor:
            self.editor.win.lift()
            return
        self.editor = patchbay.ModeEditor(self, self.token, "Utiliser ces canaux")
        self.editor.win.transient(self.win)
        self.editor.win.bind("<Escape>", lambda _: self.editor and self.editor.close())
        selection = self.tree.selection()
        if selection:
            attr = self.tree.item(selection[0], "values")[1]
            if attr in self.editor.mapping:
                self.editor.tree.selection_set(attr)
                self.editor.tree.see(attr)
            else:
                self.editor.coarse.delete(0, "end")
                self.editor.coarse.insert(0, selection[0])

    def use_mode(self, token):
        if not self.closed:
            if profiles.parse(token) != profiles.parse(self.token):
                self.token = token
            if ",RESERVED=" in token:
                self.vars["span"].set(str(profiles.span(token)))
            else:
                self.preview()

    def save(self):
        if self.closed or self._locked():
            return "break"
        if self.editor:
            self.editor.win.lift()
            self.hint.configure(text="Valide ou annule le plan des canaux avant d’enregistrer.", fg=patchbay.GOLD)
            return "break"
        try:
            fields = tuple(self.vars[key].get().strip() for key in FIELDS)
            entry = profile(*fields, self._planned(), self.vars["note"].get().strip())
            if self.source and not self.original and not self.imported and _key(entry) == _key(self.source):
                raise ValueError(CONFLICT)
            self.library.save(entry, original=self.original)
        except (ValueError, OSError) as error:
            self._error(error)
            return "break"
        self.close()
        if self.on_saved:
            self.on_saved(entry)
        return "break"
