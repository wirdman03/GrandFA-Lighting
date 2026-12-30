"""Paramètres d’une cue MadMapper. Le transport et l’armement restent dans MapperLink."""
from itertools import count
from math import ceil
import re
import time
import tkinter as tk
from tkinter import ttk

if __package__:
    from . import surface_cue_number as cues3
    from . import mapper_bindings as maps
    from .gridview import (BG, PANEL, INK, DIM, LIVE, GOLD, ERROR, _button, _field, _label,
                           _row, _caption, edited, number, watch_write)
else:
    import surface_cue_number as cues3
    import mapper_bindings as maps
    from gridview import (BG, PANEL, INK, DIM, LIVE, GOLD, ERROR, _button, _field, _label,
                          _row, _caption, edited, number, watch_write)


REQUESTS = count(1)
LABELS = {"F2": "2 réels", "F3": "3 réels", "F4": "4 réels",
          "I": "Entier", "F": "Réel", "T": "Vrai", "B": "Faux", "S": "Texte", "IMP": "Impulsion"}


def _short(text, length):
    return text if len(text) <= length else text[:length-1] + "…"


def _value(binding):
    if binding.kind == "IMP":
        return "—"
    if binding.kind == "S":
        return repr(binding.text)
    return binding.payload if binding.kind == "F" or binding.kind in maps.VECTORS else binding.text


class MapperCues:
    def __init__(self, bridge):
        self.bridge = bridge
        self.desk = bridge.desk
        self.win = tk.Toplevel(bridge.win, bg=BG, padx=13, pady=10)
        self.win.title("GrandFA   /   MadMapper · paramètres de cue")
        width = max(1020, min(1150, self.win.winfo_screenwidth() - 40))
        height = max(645, min(724, self.win.winfo_screenheight() - 90))
        self.win.geometry(f"{width}x{height}")
        self.win.minsize(1020, 645)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.closed = self.syncing = False
        self.review = self.plan = self.from_plan = None
        self.target = self.snapshot = self.pending = self.sending = self.feedback = None
        self.timer = self.watch = self.reload_task = self.focus_task = self.confirm = None
        self.verifying = self.wait_at = None
        self.admitted = self.inspection = self.checked = None
        self.pages, self.rows, self.selected = [], {}, set()
        self.source_key = self.edit_key = self.access_key = None
        self.seq = tk.StringVar(self.win, "1")
        self.cue = tk.StringVar(self.win)
        self.index = tk.StringVar(self.win, "1")
        self._layout()
        for field in (self.seq, self.cue):
            watch_write(self.win, field, self._address_changed)
        watch_write(self.win, self.index, self._index_changed)
        self.win.bind("<Escape>", self.cancel)
        self.win.bind("<Deactivate>", self.cancel)
        self.win.bind("<FocusOut>", self._focus_out)
        self._synchronize()
        self._enable()
        self.say("Saisir la séquence et la cue puis choisir Ouvrir. Aucun départ n’est déclenché.")
        self.watch = self.win.after(250, self._tick)

    def _layout(self):
        row = _row(self.win)
        _label(row, "Paramètres de cue", size=18).pack(side="left", padx=(0, 15))
        _caption(row, "Séquence")
        self.seq_box = _field(row, self.seq, 5)
        _caption(row, "Cue")
        self.cue_box = _field(row, self.cue, 5)
        self.open_button = _button(row, "Ouvrir", self.open)
        self.refresh_button = _button(row, "Actualiser", self.refresh)
        self.status = _label(row, "Aucune cue ouverte", GOLD, 13, anchor="w", wraplength=280, height=2)
        self.status.pack(side="left", expand=True, fill="x", padx=7)
        self.off_button = _button(row, "Arrêt total", self.off)
        self.off_button.pack_configure(before=self.status, side="right")
        self.notice = _label(self.win, color=GOLD, size=13, justify="left", anchor="w",
                             wraplength=960, height=2)
        self.notice.pack(fill="x", pady=(0, 4))
        self.hint = _label(self.win, color=DIM, size=13, justify="left", anchor="w",
                           wraplength=960, height=2)
        self.hint.pack(side="bottom", fill="x", pady=(7, 0))
        main = tk.Frame(self.win, bg=BG)
        main.pack(expand=True, fill="both")
        left = tk.Frame(main, bg=PANEL, padx=10, pady=8)
        right = tk.Frame(main, bg=PANEL, padx=10, pady=8, width=352)
        right.pack(side="right", fill="y", padx=(10, 0))
        left.pack(side="left", expand=True, fill="both")
        header = _row(left, pady=0)
        _label(header, "Lignes enregistrées", size=16, anchor="w").pack(side="left")
        self.review_button = _button(header, "Relire via OSCQuery", self.review_values)
        self.review_button.pack_configure(side="right")
        self.plan_button = _button(header, "Plusieurs cues…", self.open_plan)
        self.plan_button.pack_configure(side="right")
        self.summary = _label(left, color=DIM, size=12, anchor="w", height=2, wraplength=550, justify="left")
        self.summary.pack(fill="x")
        self.detail = _label(left, color=DIM, size=12, anchor="w", height=3, wraplength=550, justify="left")
        self.detail.pack(side="bottom", fill="x")
        actions = _row(left)
        actions.pack_configure(side="bottom")
        self.toggle_button = _button(actions, "Retenir / retirer", self.toggle, True)
        self.all_button = _button(actions, "Tout retenir", self.select_all, True)
        self.clear_button = _button(actions, "Vider le choix", self.clear, True)
        box = tk.Frame(left, bg=PANEL)
        box.pack(expand=True, fill="both", pady=3)
        columns = (("Choix", 48), ("Actif", 45), ("N°", 34), ("Chemin", 193), ("Type", 72),
                   ("Valeur", 75), ("Contrat", 81))
        ttk.Style(self.win).configure("MapCues.Treeview", rowheight=30, font=("Helvetica", 13))
        self.table = ttk.Treeview(box, show="headings", columns=tuple(k for k, _ in columns),
                                  style="MapCues.Treeview", selectmode="browse", height=5)
        for name, width in columns:
            self.table.heading(name, text=name)
            self.table.column(name, width=width, anchor="w" if name == "Chemin" else "center", minwidth=30)
        scrollbar = ttk.Scrollbar(box, orient="vertical", command=self.table.yview)
        scrollbar.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=scrollbar.set)
        self.table.pack(fill="both", expand=True)
        self.table.bind("<<TreeviewSelect>>", self._pick)
        self.table.bind("<Button-1>", self._check)
        self.table.bind("<space>", self.toggle)
        self.table.tag_configure("blocked", foreground=BG, background=GOLD)
        self.table.tag_configure("included", foreground=BG, background=LIVE)
        self.table.tag_configure("active", foreground=BG, background="#9dd3ed")

        _label(right, "Depuis la passerelle", size=16, anchor="w").pack(fill="x")
        self.source = _label(right, color=DIM, size=12, anchor="w", wraplength=330, height=3, justify="left")
        self.source.pack(fill="x", pady=(3, 0))
        row = _row(right)
        _caption(row, "N°")
        self.index_box = _field(row, self.index, 4)
        self.free_button = _button(row, "N° libre", self.free)
        self.save_button = _button(row, "Ajouter", self.save, True)
        row = _row(right)
        self.remove_button = _button(row, "Supprimer la ligne", self.remove, True)
        _label(right, "Départs automatiques", size=16, anchor="w").pack(fill="x", pady=(10, 0))
        self.authorization = _label(right, color=GOLD, size=12, anchor="w", height=3, wraplength=330,
                                    justify="left")
        self.authorization.pack(fill="x")
        self.activate_button = _button(_row(right), "Activer le choix", self.activate, True)
        self.revoke_button = _button(_row(right), "Couper les paramètres de cette cue", self.revoke, True)
        self.revoke_all_button = _button(_row(right), "Couper tous les paramètres", self.revoke_all, True)
        _label(right, "Les départs autorisés restent actifs après fermeture ou expiration de la lecture.",
               GOLD, 12, wraplength=330, anchor="w", justify="left", height=3).pack(fill="x")

    def say(self, text, color=DIM):
        self.hint.configure(text=text, fg=color)

    def _cancel_remap(self):
        # La relecture peut finir avant le prochain passage du minuteur.
        if self.plan and self.plan.remap:
            self.plan.remap.cancel()

    def review_values(self):
        if __package__:
            from .mapper_review import Review, arguments
        else:
            from mapper_review import Review, arguments
        try:
            arguments(self)
        except ValueError as exc:
            self.say(str(exc), GOLD)
            return
        self._cancel_remap()
        if self.review is None:
            self.review = Review(self, on_activity=self._enable)
        else:
            self.review.win.lift()
        self.review.read()

    def open_plan(self):
        if self.closed:
            return
        if __package__:
            from .mapper_plan import MapperPlan
        else:
            from mapper_plan import MapperPlan
        self.cancel()
        if self.plan is None:
            self.plan = MapperPlan(self)
        else:
            if self.plan.win.state() == "iconic":
                self.plan.win.deiconify()
            self.plan.win.lift()

    def open_from_plan(self, snapshot, index):
        """Relecture unitaire. Le choix des prochaines admissions reste vide."""
        if (not self._online() or not self.plan or not self.plan.report or not self.plan.verify()
                or self.pending or self.sending or self.verifying or self.reload_task
                or not snapshot.exists or index is not None and index not in maps._rows(snapshot)):
            raise ValueError("Attendre la fin de l’opération en cours ou choisir une cue existante.")
        sequence, cue = snapshot.cue.split(":")
        self.seq.set(sequence)
        self.cue.set(cue)
        self.target = snapshot.cue
        self.from_plan = snapshot, index
        if self.win.state() == "iconic":
            self.win.deiconify()
        self.win.lift()
        self._page(0)

    def abandon_handoff(self):
        if self.from_plan and not self.closed:
            self.target = None
            self._failed("Revue interrompue. Reprendre la lecture de la cue.")

    def _online(self):
        return (not self.closed and self.bridge.current_session() and self.bridge._online()
                and self.desk.mapper_link is self.bridge and self.bridge.cues is self)

    def _stop(self, name):
        task = getattr(self, name)
        if task:
            self.win.after_cancel(task)
            setattr(self, name, None)

    def close(self):
        if self.closed:
            return
        self.closed = True
        if self.plan:
            self.plan.close()
        self.from_plan = None
        if self.review:
            self.review.close()
        self._abort_edit()
        for name in ("timer", "watch", "reload_task", "focus_task"):
            self._stop(name)
        self.snapshot = self.sending = self.confirm = self.pending = None
        self.source_key = self.edit_key = self.access_key = None
        self.admitted = self.inspection = self.checked = None
        self.rows.clear()
        self.pages.clear()
        self.selected.clear()
        if self.bridge.cues is self:
            self.bridge.cues = None
        self.win.destroy()

    def _focus_out(self, _):
        if self.confirm and not self.focus_task and not self.closed:
            self.focus_task = self.win.after_idle(self._check_focus)

    def _check_focus(self):
        self.focus_task = None
        try:
            widget = self.win.focus_displayof()
        except KeyError:
            widget = None
        if not widget or widget.winfo_toplevel() != self.win:
            self.cancel()

    def cancel(self, _=None):
        if self.confirm and not self.closed:
            self.confirm = None
            self.say("Confirmation annulée. Aucune commande envoyée.")
            self._enable()

    def _confirm(self, verb, value, warning):
        self.cancel()
        self.confirm = verb, value, time.monotonic() + maps.CONFIRMATION
        self.say(warning + " Confirmer sous huit secondes.", GOLD)
        self._enable()

    def _address(self):
        return f"{number(self.seq.get(), 'Séquence', 1)}:{cues3.parse_input(self.cue.get().strip(' '))}"

    def _address_changed(self, *_):
        self.target = self.feedback = None
        self._reset()
        self.status.configure(text="Aucune cue ouverte", fg=GOLD)
        self._enable()

    def _index_changed(self, *_):
        if not self.syncing:
            self.cancel()
            self._enable()

    def _index(self):
        return number(self.index.get(), "Numéro de ligne", 1, maps.LIMIT)

    @property
    def ready(self):
        return bool(self.snapshot and self.snapshot.exists and self._online()
                    and self.snapshot.revision >= self.last_revision
                    and not self.pending and not self.sending and not self.reload_task)

    def _guard(self):
        if not self.ready or self.snapshot.cue != self.target or self.target != self._address():
            raise ValueError("Ouvrir une cue existante et attendre une lecture complète.")

    def _abort_edit(self):
        if self.sending and self.sending[0] in ("MAPSET", "MAPDROP"):
            self.bridge.finish_edit(self, self.sending[3], False)
        if self.verifying:
            self.bridge.finish_edit(self, self.verifying[0], False)
            self.verifying = None

    def _reset(self):
        self.from_plan = None
        if self.review:
            self.review.close()
        self._abort_edit()
        self._stop("timer")
        self._stop("reload_task")
        self.confirm = self.snapshot = self.pending = self.sending = None
        self.admitted = self.inspection = self.checked = None
        self.pages.clear()
        self.rows.clear()
        self.selected.clear()
        self.table.delete(*self.table.get_children())
        self.detail.configure(text="")
        self.summary.configure(text="Lecture d’une cue requise.", fg=DIM)
        self.syncing = True
        self.index.set("1")
        self.syncing = False

    def _failed(self, reason):
        self._reset()
        self.feedback = None
        self.status.configure(text="État à vérifier", fg=ERROR)
        self.say(reason, ERROR)
        self._enable()

    def expire(self):
        self._failed("Pas d’accusé. Vérifier l’état de la cue et de la passerelle. Aucune action ne sera répétée.")

    def _wait_reply(self):
        self.wait_at = time.monotonic()
        self.timer = self.win.after(3000, self.expire)

    def _timely(self):
        if self.timer and self._online() and 0 <= time.monotonic() - self.wait_at < 3:
            return True
        self._failed("Réponse tardive ou liaison perdue. Actualiser la cue avant de reprendre.")
        return False

    def open(self):
        if self.sending or self.closed:
            return
        try:
            self.target = self._address()
            self.refresh()
        except ValueError as exc:
            self.say(str(exc), ERROR)

    def refresh(self):
        if self.target and not self.sending and not self.closed:
            self.feedback = None
            self._read()

    def _read(self):
        self._reset()
        self._page(0)

    def _page(self, start):
        if not self._online() or not self.target:
            self._failed("Liaison avec le moteur indisponible.")
            return
        self._stop("timer")
        self._cancel_remap()
        tag = next(REQUESTS)
        self.pending = start, tag
        self.status.configure(text=f"Cue {self.target}  ·  Lecture…", fg=GOLD)
        self._enable()
        self._wait_reply()
        self.desk.dispatch(maps.mapview(self.target, start, tag))

    def _reload(self, message, color=GOLD):
        self._reset()
        self.feedback = message, color
        self.reload_task = self.win.after_idle(self._external_read)
        self._enable()

    def _external_read(self):
        # Une édition extérieure peut avoir retiré des admissions. Demander
        # l’état local avant les lignes pour contrôler la génération actuelle.
        self.reload_task = None
        if self.bridge.state and self.bridge.state.mapped:
            self.bridge.refresh()
        self._read()

    def _accept_page(self, msg):
        start, tag = self.pending
        self._stop("timer")
        self.pending = None
        page = maps.read_page(msg, self.target, start, tag)
        if page.revision < self.last_revision:
            raise ValueError("Révision périmée. Actualiser la cue.")
        self.last_revision = page.revision
        if self.pages:
            first = self.pages[0]
            if (page.identity, page.revision, page.total) != (first.identity, first.revision, first.total):
                raise ValueError("La cue a changé entre deux pages. Actualiser avant de poursuivre.")
        self.pages.append(page)
        more = start + len(page.rows) < page.total
        # La dernière page d’une ligne ouverte depuis la revue a son
        # contrôle complet ci-dessous. Sur les autres, écarter un conflit
        # avant de poursuivre, même si la relecture est ensuite annulée.
        if self.plan and self.plan.report and (more or not self.from_plan):
            self.plan.verify()
            if not self.target:  # La revue a interrompu sa relecture.
                return
        if more:
            self._page(start + maps.PAGE)
            return
        self.snapshot = maps.assemble(self.pages)
        if self.verifying:
            ticket, expected = self.verifying
            if self.snapshot != expected:
                raise ValueError("Le contenu relu diffère de l’édition. Vérifier la cue et la passerelle.")
            self.verifying = None
            self.bridge.finish_edit(self, ticket, True)
        self.pages.clear()
        self.status.configure(text=f"Cue {self.target}  ·  " + (
            f"rév. {self.last_revision}" if self.snapshot.exists else "Adresse libre"),
            fg=LIVE if self.snapshot.exists else GOLD)
        self._synchronize(force=True)
        self.free()
        if self.from_plan:
            expected, index = self.from_plan
            self.from_plan = None
            if self.snapshot != expected:
                if self.plan:
                    self.plan.cancel()
                self.say("La cue a changé depuis la revue. Vérifier son contenu de nouveau.", ERROR)
            elif index is not None:
                self.table.selection_set(str(index))
                self.table.focus(str(index))
                self.table.see(str(index))
                self._pick()
                self.say(f"Ligne {index} relue. Aucune ligne retenue pour activation.", GOLD)
            else:
                self.say("Cue relue. Aucune ligne retenue pour activation.")
        elif self.feedback:
            self.say(*self.feedback)
            self.feedback = None
        elif self.snapshot.exists:
            self.say("Choisir une ligne à examiner. La colonne Actif indique les admissions vérifiées du moteur.")
        else:
            self.say("Créer d’abord cette cue dans le pupitre puis actualiser.", GOLD)
        self._enable()

    @property
    def last_revision(self):
        return self.bridge.last_revision

    @last_revision.setter
    def last_revision(self, revision):
        self.bridge.last_revision = revision

    def observe_revision(self):
        if self.closed:
            return
        if self.plan:
            self.plan.verify()
        source = self.snapshot or (self.pages[0] if self.pages else None)
        if source and source.revision < self.last_revision:
            self._failed("Le spectacle a changé. Actualiser la cue.")

    def receive(self, msg):
        if self.closed or self.desk.closing:
            return False
        revision_seen = self.bridge.note_revision(msg)
        # La revue et la cue partagent la révision de cette connexion.
        # Une ancienne notification ne peut pas interrompre leur reprise.
        # Un chargement ou un échec de sauvegarde garde son traitement prioritaire.
        if (revision_seen is not None and revision_seen < self.last_revision
                and msg.startswith(("OK page=", "OK MAPSET ", "OK MAPDROP ", "OK MAPCHANGE ", "OK MAPRENAME "))):
            return False
        consumed = self.plan and self.plan.receive(msg)
        if consumed:
            if self.snapshot and self.snapshot.revision < self.last_revision:
                self._failed("La revue a vu une révision plus récente. Actualiser la cue.")
            return True
        if not self.target:
            return False
        parts = msg.split()
        if len(parts) < 2:
            return False
        state, verb = parts[:2]
        if verb == "BRIDGE" and parts[2:3] == ["MAPPED"]:
            return self._admission_response(msg, parts)
        if verb == "MAPVIEW":
            if not self.pending or parts[2:3] != [f"#{self.pending[1]}"]:
                return False
            if not self._timely():
                return True
            if self.from_plan and (not self.plan or not self.plan.report or not self.plan.verify()):
                self.abandon_handoff()
                return True
            try:
                if state != "OK":
                    raise ValueError(" ".join(parts[3:])[:180] or "Lecture refusée.")
                self._accept_page(msg)
            except ValueError as exc:
                self._failed(str(exc))
            return True
        writing = self.sending and self.sending[0] in ("MAPSET", "MAPDROP")
        if msg.startswith("ERR commande appliquée"):
            # L’écriture peut avoir réussi même si la sauvegarde de secours
            # échoue. Cela concerne aussi les corrections faites ailleurs.
            self._failed("Édition appliquée avec erreur. Vérifier la sauvegarde et actualiser la cue.")
        elif state == "ERR" and writing and verb == "MAPEDIT":
            self._failed(" ".join(parts[1:])[:190] + " Actualiser pour vérifier le résultat.")
        elif state == "OK":
            if writing and verb == self.sending[0]:
                if not self._timely():
                    return False
                _, index, revision, ticket, expected = self.sending
                if (parts[2:] != [self.target, str(index), f"revision={revision+1}"]
                        or revision+1 < self.last_revision):
                    self._failed("Accusé d’édition inattendu. Vérifier la cue avant de reprendre.")
                else:
                    self.sending = None
                    self._reset()
                    self.verifying = ticket, expected
                    self.last_revision = revision+1
                    label = "Ligne enregistrée." if verb == "MAPSET" else "Ligne supprimée."
                    self.feedback = label + " Choisir explicitement les lignes à activer.", LIVE
                    self._page(0)
            elif verb.startswith("page="):
                if self.snapshot and revision_seen is not None and revision_seen != self.snapshot.revision:
                    self._reload("Le spectacle a changé. Vérifier de nouveau le choix.")
            elif edited(parts):
                self._reload("Modification extérieure. Vérifier les lignes après relecture.")
        return False

    def _admission_key(self):
        state = self.bridge.state
        if (not self.ready or not state or state.mapped is None
                or self.bridge.pending or self.bridge.expected):
            return None
        return state.generation, self.snapshot.cue, self.snapshot.identity, self.snapshot.revision

    def _mark_admitted(self, indices):
        if indices != self.admitted:
            self.admitted = indices
            for i in self.rows:
                self._render_row(i)

    def _check_admissions(self):
        key = self._admission_key()
        if key == self.checked or (key and self.bridge.tag and not self.checked):
            return
        self.checked = key
        self.inspection = None
        self._mark_admitted(None)
        if key is None:
            return
        if not self.bridge.state.mapped:
            self._mark_admitted(frozenset())
            return
        tag = next(REQUESTS)
        self.inspection = tag, key, time.monotonic() + 3
        self.desk.dispatch(maps.mapped(self.target, tag))

    def _admission_response(self, msg, parts):
        if not self.inspection or parts[3:4] != [f"#{self.inspection[0]}"]:
            return False
        tag, key, deadline = self.inspection
        self.inspection = None
        try:
            if parts[0] != "OK":
                raise ValueError(" ".join(parts[4:])[:180] or "Admissions non vérifiées.")
            if key != self._admission_key() or time.monotonic() >= deadline:
                raise ValueError("Admissions périmées. Vérifier la passerelle puis actualiser la cue.")
            self._mark_admitted(maps.admitted(msg, self.snapshot, key[0], tag))
        except ValueError as exc:
            self._mark_admitted(None)
            self.cancel()
            self.say(str(exc), ERROR)
        self._enable()
        return True

    def sync_status(self, *, catalog_only=False):
        if not self.closed:
            if self.plan:
                self.plan.verify()
            self._synchronize(catalog_only=catalog_only)
            self._enable()

    def _catalog(self):
        bridge = self.bridge
        if bridge.mode.get() != "OSCQuery" or bridge.job:
            raise ValueError("Lire et vérifier le catalogue OSCQuery dans la passerelle.")
        bridge._candidate()
        return bridge.catalog

    def _check_write(self, *, drop=False):
        # Un relevé déjà en file Tk peut encore invalider tout le catalogue.
        # Un MAPSET ou MAPDROP fermerait le relevé avant son examen.
        if self.bridge._reading():
            raise ValueError("Attendre le résultat de la lecture OSCQuery.")
        if not drop and self.bridge.blocked:
            raise ValueError("Dans la passerelle, choisir Lire puis vérifier le chemin et sa valeur.")

    def _draft(self):
        self._check_write()
        source = self._catalog()
        entry = self.bridge._entry()
        if not entry:
            raise ValueError("Choisir un chemin et saisir sa valeur dans la passerelle.")
        return maps.prepare(source, self._index(), entry.path, self.bridge.value.get())

    def _context(self):
        self._check_write()
        bridge = self.bridge
        if bridge.pending or bridge.expected:
            raise ValueError("Attendre la réponse de la passerelle.")
        if not bridge._authorized() or not bridge.state or bridge.state.mapped is None:
            raise ValueError("Confirmer et armer une passerelle compatible depuis ce catalogue.")
        return maps.context(bridge.state, bridge.bound, bridge.authorized_generation, bridge.read_at)

    def _synchronize(self, *, force=False, catalog_only=False):
        bridge = self.bridge
        state = bridge.state
        # L'ancien catalogue demeure accessible au diagnostic, jamais à
        # l'aperçu d'une activation après une rupture du contrat.
        try:
            source = None if bridge.blocked else self._catalog()
        except ValueError:
            source = None
        key = id(source), bridge.read_at, bridge.mode.get(), bool(bridge.job), bridge.blocked
        access = (state.generation if state else None, bridge.authorized_generation, bridge.serial,
                  bool(bridge.pending or bridge.expected))
        edit = bridge.path.get(), bridge.kind.get(), bridge.value.get()
        if (key, access, edit) != (self.source_key, self.access_key, self.edit_key):
            self.cancel()
        if force or key != self.source_key:
            self.selected.clear()
            self.rows = {r.binding.index: r for r in maps.preview(self.snapshot, source)} if (
                self.snapshot and self.snapshot.exists) else {}
            self._draw()
        self.source_key, self.access_key, self.edit_key = key, access, edit
        if not catalog_only:
            self._check_admissions()

    def _tick(self):
        self.watch = None
        if self.closed:
            return
        if not self._online():
            if self.snapshot or self.pending or self.sending or self.confirm:
                self._failed("Liaison perdue. Aucun nouvel envoi. Vérifier la passerelle avant de reprendre.")
        else:
            self._synchronize()
            if self.confirm and time.monotonic() >= self.confirm[2]:
                self.cancel()
            if self.inspection and time.monotonic() >= self.inspection[2]:
                self.inspection = None
                self.say("Admissions non vérifiées. Actualiser la cue.", ERROR)
        self._enable()
        self.watch = self.win.after(250, self._tick)

    def _focus(self):
        selected = self.table.selection()
        return int(selected[0]) if selected and int(selected[0]) in self.rows else None

    def _detail(self):
        focused = self._focus()
        if focused is None:
            self.detail.configure(text="Choisir une ligne pour voir sa valeur et son contrat.", fg=DIM)
            return
        check = self.rows[focused]
        row = check.binding
        message = check.reason or "Contrat compatible. Activation séparée requise."
        if self.bridge.blocked and row.token != "-":
            message = "Contrat à vérifier. Relire le catalogue avant toute nouvelle activation."
        self.detail.configure(text=(f"N° {focused}  ·  {_short(row.path, 65)}  ·  {_short(_value(row), 42)}"
                                    f"\n{message}"), fg=LIVE if check.compatible else GOLD)

    def _render_row(self, index):
        check = self.rows[index]
        row = check.binding
        chosen = index in self.selected
        status = "Valide" if check.compatible else "Aperçu" if row.token == "-" else "Bloqué"
        mark = "✓" if chosen else "·"
        active = "?" if self.admitted is None else "Oui" if index in self.admitted else "—"
        values = (mark, active, index, row.path, LABELS[row.kind], _short(_value(row), 40), status)
        tags = (("blocked",) if not check.compatible else ("included",) if chosen else
                ("active",) if active == "Oui" else ())
        if self.table.exists(str(index)):
            self.table.item(str(index), values=values, tags=tags)
        else:
            self.table.insert("", "end", iid=str(index), values=values, tags=tags)

    def _draw(self):
        self.table.delete(*self.table.get_children())
        for index in self.rows:
            self._render_row(index)
        self._detail()

    def _pick(self, _=None):
        focused = self._focus()
        if self.ready and focused:
            self.cancel()
            self.index.set(str(focused))
        self._detail()
        self._enable()

    def _check(self, event):
        if not self.ready or self.table.identify_column(event.x) != "#1":
            return
        row = self.table.identify_row(event.y)
        if row:
            self.table.selection_set(row)
            self.toggle()
            return "break"

    def toggle(self, _=None):
        focused = self._focus()
        if self.ready and focused and not self.bridge.blocked:
            self.cancel()
            self.selected.symmetric_difference_update((focused,))
            self._render_row(focused)
            self._enable()
        return "break"

    def _select(self, indices):
        if self.ready and not self.bridge.blocked:
            self.cancel()
            self.selected = set(indices)
            for index in self.rows:
                self._render_row(index)
            self._enable()

    def select_all(self):
        self._select(self.rows)

    def clear(self):
        self._select(())

    def free(self):
        if not self.ready:
            return
        self.cancel()
        available = next((i for i in range(1, maps.LIMIT+1) if i not in self.rows), None)
        self.table.selection_remove(*self.table.selection())
        self.index.set(str(available) if available else "")
        if not available:
            self.say("Les 32 lignes sont occupées. Choisir la ligne à remplacer.", GOLD)
        self._detail()
        self._enable()

    def _enable(self):
        online = self._online()
        bridge = self.bridge
        state = bridge.state
        valid = self.ready
        choose = valid and not bridge.blocked
        busy = bool(self.sending)
        focused = self._focus()
        ready = online and not busy and not bridge.pending and not bridge.expected
        mapped = state.mapped if state else None
        can_revoke = bool(ready and mapped and state.state == "ARMED")
        for box in (self.seq_box, self.cue_box, self.index_box):
            box.state(["disabled" if busy else "!disabled"])
        if state:
            links = "inconnu" if mapped is None else str(mapped)
            if self.admitted is None:
                active = "à vérifier"
            else:
                count_active = len(self.admitted)
                active = "1 paramètre actif" if count_active == 1 else f"{count_active} paramètres actifs"
            counts = f"Cues admises dans le moteur  {links}  ·  Cette cue  {active}."
            note = (" Les départs déjà admis restent possibles." if bridge.blocked
                    else " Le choix affiché prépare la prochaine activation.")
            self.notice.configure(text=counts + note, fg=GOLD if mapped else DIM)
        else:
            self.notice.configure(text="Passerelle à vérifier. Arrêt total coupe aussi les GO liés.", fg=GOLD)
        if self.snapshot and bridge.blocked:
            self.summary.configure(text="Catalogue à relire. Choix local effacé. Vérifier les lignes actives.", fg=GOLD)
        elif self.snapshot:
            count_ok = sum(item.compatible for item in self.rows.values())
            self.summary.configure(text=f"Lignes {len(self.rows)}  ·  Compatibles {count_ok}  ·  "
                                   f"Choix {len(self.selected)}. Un clic dans Choix ajoute ou retire une ligne.", fg=DIM)
        existing = can_save = can_activate = False
        index = None
        try:
            index = self._index()
            existing = index in self.rows
            draft = self._draft()
            self.source.configure(text=(f"{_short(draft.path, 70)}\n"
                                        f"{LABELS[draft.kind]}   ·   {_short(_value(draft), 34)}"), fg=INK)
            can_save = valid and ready
        except ValueError as exc:
            self.source.configure(text=str(exc), fg=GOLD)
        try:
            self._catalog()
            context = self._context()
            if self.admitted is None:
                raise ValueError("Vérifier les admissions de cette cue avant de l’activer.")
            problem = next((self.rows[i].reason for i in sorted(self.selected)
                            if not self.rows[i].compatible), None)
            if problem:
                raise ValueError(problem)
            self.authorization.configure(text=(f"UDP  {context.host.osc_ip}:{context.host.osc_port}\n"
                                               "Activer remplace le choix précédemment admis pour cette cue."),
                                         fg=LIVE)
            can_activate = bool(valid and ready and self.selected)
        except ValueError as exc:
            text = "Activation suspendue. Vérifier les admissions avant de reprendre." if bridge.blocked else str(exc)
            self.authorization.configure(text=text, fg=GOLD)
        try:
            can_read = bool(valid and ready and self.rows and not bridge.tag and not bridge.job
                            and bridge.mode.get() == "OSCQuery"
                            and getattr(bridge, "_read_authorized", bridge._authorized)())
        except ValueError:
            can_read = False
        for button, enabled in (
                (self.review_button, can_read),
                (self.plan_button, online and not busy),
                (self.open_button, online and not busy),
                (self.refresh_button, online and self.target and not busy),
                (self.off_button, online), (self.toggle_button, choose and focused),
                (self.all_button, choose and self.rows), (self.clear_button, valid and self.selected),
                (self.free_button, valid and len(self.rows) < maps.LIMIT), (self.save_button, can_save),
                (self.remove_button, valid and ready and not bridge._reading() and existing and focused == index),
                (self.activate_button, can_activate), (self.revoke_button, valid and can_revoke and self.admitted),
                (self.revoke_all_button, can_revoke)):
            button.state(["!disabled" if enabled else "disabled"])
        for button, verb, label in (
                (self.save_button, "MAPSET", "Remplacer" if existing else "Ajouter"),
                (self.remove_button, "MAPDROP", "Supprimer la ligne"),
                (self.activate_button, "MAP", "Activer le choix")):
            if self.confirm and verb == self.confirm[0]:
                label = f"Confirmer · {max(1, ceil(self.confirm[2] - time.monotonic()))} s"
            button.configure(text=label)

    def _write(self, verb, index, command, warning, binding=None):
        self._guard()
        if self.bridge.pending or self.bridge.expected:
            raise ValueError("Attendre la réponse de la passerelle.")
        if warning and (not self.confirm or self.confirm[:2] != (verb, command)
                        or time.monotonic() >= self.confirm[2]):
            self._confirm(verb, command, warning)
            return
        self.confirm = None
        rows = {row.index: row for row in self.snapshot.rows}
        if binding is None:
            del rows[index]
        else:
            rows[index] = binding
        expected = maps.Snapshot(self.target, self.snapshot.identity, self.snapshot.revision+1,
                                 tuple(rows[i] for i in sorted(rows)))
        ticket = next(REQUESTS)
        self.bridge.begin_edit(self, ticket)
        if self.review:
            self.review.close()
        self.sending = verb, index, self.snapshot.revision, ticket, expected
        self.status.configure(text=f"Cue {self.target}  ·  édition…", fg=GOLD)
        self._wait_reply()
        self.say("Enregistrement dans le spectacle. Aucun départ demandé.")
        self._enable()
        self.desk.dispatch(command)

    def save(self):
        if self.closed:
            return
        try:
            self._synchronize()
            self._guard()
            item = self._draft()
            exists = item.index in self.rows
            line = maps.mapset(self.snapshot, item, overwrite=exists)
            warning = (f"Cue {self.target}  ·  Remplacer la ligne {item.index} par "
                       f"{_short(item.path, 55)} ? Vérifier ensuite les admissions.") if exists else None
            self._write("MAPSET", item.index, line, warning, item)
        except ValueError as exc:
            self.cancel()
            self.say(str(exc), ERROR)

    def remove(self):
        if self.closed:
            return
        try:
            self._guard()
            self._check_write(drop=True)
            index = self._index()
            if self._focus() != index:
                raise ValueError("Sélectionner la ligne à supprimer.")
            command = maps.mapdrop(self.snapshot, index)
            self._write("MAPDROP", index, command,
                        f"Supprimer la ligne {index} de la cue {self.target} ? Vérifier ensuite les admissions.")
        except ValueError as exc:
            self.cancel()
            self.say(str(exc), ERROR)

    def activate(self):
        if self.closed:
            return
        try:
            self._synchronize()
            self._guard()
            source, context = self._catalog(), self._context()
            if self.admitted is None:
                raise ValueError("Admissions inconnues. Vérifier la passerelle puis actualiser la cue.")
            indices = sorted(self.selected)
            if not self.confirm or self.confirm[0] != "MAP":
                intent = maps.request(self.snapshot, source, context, indices)
                self._confirm("MAP", intent, f"Cue {self.target}  ·  Activer {len(indices)} paramètres "
                              f"vers {context.host.osc_ip}:{context.host.osc_port} à chaque départ ?"
                              " Le choix précédent sera remplacé.")
                return
            line = maps.confirm(self.confirm[1], self.snapshot, source, context, indices)
            self._submit("MAP", line)
        except ValueError as exc:
            self.cancel()
            self.say(str(exc), ERROR)

    def revoke(self):
        self._revoke(False)

    def revoke_all(self):
        self._revoke(True)

    def _revoke(self, everywhere):
        if self.closed:
            return
        try:
            if not everywhere:
                self._guard()
                self._check_admissions()
                if not self.admitted:
                    raise ValueError("Aucun paramètre actif vérifié pour cette cue.")
            state = self.bridge.state
            if not state or not state.mapped or state.state != "ARMED":
                raise ValueError("Vérifier les admissions dans la passerelle.")
            line = maps.unmap(state.generation, None if everywhere else self.target)
            self._submit("UNMAP", line)
        except ValueError as exc:
            self.cancel()
            self.say(str(exc), ERROR)

    def _submit(self, verb, line):
        if not self._online() or self.sending:
            raise ValueError("Attendre la réponse de la passerelle.")
        if self.pending or self.reload_task:
            self._reset()
        self.confirm = None
        ticket = next(REQUESTS)
        self.sending = verb, ticket
        self._stop("timer")
        self.timer = self.win.after(6500, self.expire)
        self.say("Confirmation du moteur en attente…", GOLD)
        self._enable()
        try:
            self.bridge.submit_map(self, ticket, verb, line)
        except ValueError:
            self._stop("timer")
            self.sending = None
            self._enable()
            raise

    def completed(self, ticket, success, message):
        """Seule la fenêtre à l’origine de la demande accepte son accusé identifié."""
        if (self.closed or not self.sending or self.sending[0] not in ("MAP", "UNMAP")
                or self.sending[1] != ticket):
            return
        self._stop("timer")
        self.sending = None
        self.confirm = None
        self._synchronize()
        self._enable()
        self.say(message, LIVE if success else ERROR)

    def off(self):
        self.cancel()
        if self._online():
            self.bridge.off()
            self.say("Arrêt total demandé. Vérifier l’état dans la passerelle.", GOLD)
