"""Explicit, temporary certificate bindings for a single editing session."""
from pathlib import Path
import queue
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

if __package__:
    from . import team_transport as link
    from .collaboration import _fields, _num, parse_receipt, parse_status
    from .gridview import BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR, _button, _caption, _field, _label, _row
else:
    import team_transport as link
    from collaboration import _fields, _num, parse_receipt, parse_status
    from gridview import BG, PANEL, FIELD, INK, DIM, LIVE, GOLD, ERROR, _button, _caption, _field, _label, _row


def _prepare(cancel, result, parameters):
    # Parse PEM data and the TLS contexts off the UI thread. No listening
    # socket is created before the master's final confirmation.
    try:
        server = link.Server(*parameters)
    except (OSError, ValueError, RuntimeError, NotImplementedError):
        server = None
    if cancel.is_set():
        if server:
            server.close()
    else:
        result.put(server)


class TeamHost:
    def __init__(self, desk):
        self.desk = desk
        self.process = getattr(desk, "proc", None)
        self.win = win = tk.Toplevel(desk.root, bg=BG, padx=16, pady=12)
        win.title("GrandFA   /   Accès des postes invités")
        win.geometry("930x600")
        win.minsize(830, 540)
        win.protocol("WM_DELETE_WINDOW", self.close)
        self.closed = False
        self.snapshot = self.router = self.timer = self.preparing = self.review = None
        self.bindings = {}
        self.files = {}
        self.host = tk.StringVar(win, "127.0.0.1")
        self.port = tk.StringVar(win, "17435")
        self.buttons = []
        self.labels = {}
        self.checking = None
        self.deadlines = {}
        self.serial = 0
        self._build()
        self._enable()
        self.refresh()
        self._pump()

    def _build(self):
        row = _row(self.win)
        _label(row, "Postes invités", size=19).pack(side="left", padx=(0, 18))
        self.state = _label(row, "Écoute coupée", DIM)
        self.state.pack(side="left", expand=True, anchor="w")
        _button(row, "Gérer les droits…", self.desk.open_collaboration)
        _button(row, "Actualiser", self.refresh)
        settings = tk.Frame(self.win, bg=PANEL, padx=12, pady=7)
        settings.pack(fill="x", pady=(7, 8))
        row = _row(settings)
        _caption(row, "Adresse du maître")
        self.address = _field(row, self.host, 17)
        _caption(row, "Port")
        self.port_widget = _field(row, self.port, 7)
        self.buttons.extend((self.address, self.port_widget))
        self.buttons.append(_button(row, "Dossier du maître…", self.directory))
        self.win.bind("<Destroy>", self._destroyed, add="+")
        row = _row(settings)
        for key, label in (("ca", "Autorité"), ("crt", "Certificat du maître"), ("key", "Clé privée")):
            self.buttons.append(_button(row, label+"…", lambda k=key:self.choose(k)))
            self.labels[key] = _label(row, "À choisir", DIM, 12, anchor="w")
            self.labels[key].pack(side="left", expand=True, padx=(0, 10))

        row = _row(self.win)
        _label(row, "Droits accordés dans Travail partagé", INK).pack(side="left", expand=True, anchor="w")
        self.buttons.append(_button(row, "Associer un certificat…", self.associate))
        self.buttons.append(_button(row, "Retirer le certificat", self.remove))
        wrapper = tk.Frame(self.win, bg=BG)
        wrapper.pack(fill="both", expand=True, pady=(3, 6))
        columns = ("Poste", "Droit", "Accès restant", "Certificat public", "Liaison")
        style = ttk.Style(self.win)
        style.configure("Host.Treeview", rowheight=27, background=FIELD, fieldbackground=FIELD, foreground=INK)
        self.table = ttk.Treeview(wrapper, columns=columns, show="headings", selectmode="browse",
                                  height=5, style="Host.Treeview")
        for col, width in zip(columns, (81, 122, 135, 193, 128)):
            self.table.heading(col, text=col)
            self.table.column(col, width=width, minwidth=60, anchor="center")
        bar = ttk.Scrollbar(wrapper, orient="vertical", command=self.table.yview)
        bar.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=bar.set)
        self.table.pack(fill="both", expand=True)
        self.hint = _label(self.win, color=DIM, size=12, anchor="w", justify="left", height=2, wraplength=785)
        self.hint.pack(fill="x")
        row = _row(self.win)
        self.tally = _label(row, color=DIM, size=12, anchor="w")
        self.tally.pack(side="left", expand=True, fill="x")
        self.start_button = _button(row, "Vérifier et ouvrir…", self.start)
        self.buttons.append(self.start_button)
        self.stop_button = _button(row, "Couper les accès", self.stop)

    def say(self, text, color=GOLD):
        if not self.closed:
            self.hint.configure(text=text, fg=color)

    def connected(self):
        return (not self.closed and not self.desk.closing and not getattr(self.desk, "lost", False)
                and self.process is not None and self.desk.proc is self.process and self.process.poll() is None)

    def refresh(self):
        if self.connected():
            tag = next(link.NEXT)
            self.checking = tag, time.monotonic()
            self.desk.dispatch(f"COLLAB CHECK {tag}")
        else:
            self._forget_access()
            self.say("Moteur indisponible. Fermer cette fenêtre et la rouvrir après reconnexion.", ERROR)

    def locked(self):
        return bool(self.closed or self.router or self.preparing or self.review)

    def _enable(self):
        locked = self.locked()
        for button in self.buttons:
            button.configure(state="disabled" if locked else "normal")
        self.stop_button.configure(state="normal" if locked else "disabled")
        if not locked:
            self.state.configure(text="Écoute coupée", fg=DIM)

    def _valid(self):
        if not self.snapshot or not self.snapshot.opened:
            return {}
        now = time.monotonic()
        return {g: self.snapshot.members[g.station] for g, deadline in self.deadlines.items() if now < deadline}

    def _observed(self, status, sent):
        old = self.snapshot
        if (not self.connected() or time.monotonic() >= sent + 4
                or (old and (status.now < old.now or status.session < old.session
                             or (status.opened and status.session == old.session
                                 and (not old.opened or status.revision < old.revision))))):
            raise ValueError("Contrôle périmé.")
        deadlines = {}
        for m in status.members.values():
            grant = link.Grant(status.session, m.station, m.generation)
            deadline = sent + (m.expires - status.now) / 1000
            if grant in self.deadlines:
                previous = old.members[m.station]
                if (m.role != previous.role or m.expires < previous.expires
                        or m.last_nonce < previous.last_nonce):
                    raise ValueError("Attribution incohérente.")
                if m.expires == previous.expires:
                    deadline = min(deadline, self.deadlines[grant])
            deadlines[grant] = deadline
        # A station number can outlive its grant. Do not reuse a selected
        # row (or an active preview) for its next holder.
        for grant in self.deadlines.keys() - deadlines.keys():
            self._notify_end(grant)
            item = str(grant.station)
            if self.table.exists(item):
                self.table.delete(item)
        self.snapshot, self.deadlines = status, deadlines

    def _notify_end(self, grant, key=None):
        panel = getattr(self.desk, "collaboration", None)
        if panel:
            panel.peer_ended(*grant, key)

    def _forget_access(self):
        self.snapshot = None
        self.deadlines.clear()
        self.bindings.clear()
        self.stop()

    def _route(self, message):
        if not self.connected():
            self._forget_access()
            self.say("Moteur remplacé ou déconnecté. Réouvrir la fenêtre des accès.", ERROR)
            return
        router = self.router
        job = router.pending
        if job and time.monotonic() >= job.deadline:
            router.step()
            self.stop()
            self.say("Réponse tardive. Vérifier les reçus avant de reprendre.", ERROR)
            return
        before = router.applied
        router.receive(message)
        # Only the router can correlate the reply with this live grant.
        # Neither obsolete tags nor replayed receipts can change a decision.
        if (not job or router.applied != before + 1
                or job.operation.partition(" ")[0] not in ("LEAVE", "WITHDRAW")):
            return
        fields = message.split()
        try:
            if job.operation == "LEAVE" and fields[4:6] == ["COLLAB", "LEAVE"]:
                f = _fields(fields[6:], "session station generation revision")
                owner = tuple(_num(f[k], 1) for k in ("session", "station", "generation"))
                _num(f["revision"])
                if owner == job.grant:
                    self._notify_end(job.grant)
            elif job.operation.startswith("WITHDRAW ") and fields[4:6] == ["COLLAB", "WITHDRAW"]:
                session, p, replay, revision = parse_receipt(fields[6:])
                if (not replay and p.state == "WITHDRAWN" and revision == p.base
                        and job.operation.split() == ["WITHDRAW", str(p.ident)]
                        and (session, p.station, p.generation) == job.grant):
                    self._notify_end(job.grant, p.key)
        except ValueError:
            # An unreadable receipt never confirms a change in the master panel.
            return

    def _rows(self):
        if self.closed:
            return
        live, refused, replies = self.router.server.stats() if self.router else ((), 0, 0)
        grants = self._valid()
        present = {str(g.station) for g in grants}
        for item in self.table.get_children():
            if item not in present:
                self.table.delete(item)
        now = time.monotonic()
        for grant, member in grants.items():
            key = str(grant.station)
            remaining = int(max(0, self.deadlines[grant] - now))
            state = "En ligne" if grant in live else "En attente" if self.router and grant in self.bindings else "—"
            filename = self.bindings.get(grant)
            name = "À associer" if not filename else Path(filename).name
            if len(name)>24:
                name=name[:12]+"…"+name[-10:]
            values = (key, {"READ":"Lecture", "EDIT":"Propositions", "MODEL":"Modèle"}[member.role],
                      f"≈ {remaining} s" if remaining else "Actualiser", name, state)
            if self.table.exists(key):
                self.table.item(key, values=values)
            else:
                self.table.insert("", "end", iid=key, values=values)
        self.tally.configure(text=(f"{len(live)} en ligne   ·   {replies} réponses   ·   {refused} refus"
                                   if self.router else "Chaque poste utilise son propre certificat."))

    def _selection(self):
        choice = self.table.selection()
        if choice:
            for grant in self._valid():
                if choice[0] == str(grant.station):
                    return grant
        self.say("Sélectionner un poste autorisé.")
        return None

    def directory(self):
        if self.locked():
            return
        folder = filedialog.askdirectory(parent=self.win, title="Choisir le dossier maitre", mustexist=True)
        if folder and not self.locked():
            path = Path(folder)
            self.files = {"ca":str(path/"ca.pem"), "crt":str(path/"identite.crt"), "key":str(path/"identite.key")}
            self.bindings.clear()
            self._choices()
            self.say("Choisir le certificat public de chaque poste à admettre.")

    def _choices(self):
        for name in self.files:
            self.labels[name].configure(text="Choisi", fg=LIVE)
        self._rows()

    def choose(self, field):
        if self.locked():
            return
        picked = filedialog.askopenfilename(parent=self.win, title="Choisir le fichier PEM du maître")
        if picked and not self.locked():
            self.files[field] = picked
            self._choices()

    def associate(self):
        if self.locked() or not (grant:=self._selection()):
            return
        folder = str(Path(self.files["crt"]).parent) if "crt" in self.files else None
        picked = filedialog.askopenfilename(parent=self.win, title=f"Certificat public du poste {grant.station}",
                                            initialdir=folder)
        if picked and not self.locked() and grant in self._valid():
            self.bindings[grant] = picked
            self._rows()
            self.say("Certificat choisi. Vérifier le numéro, le droit et le fichier avant l’ouverture.")

    def remove(self):
        if not self.locked() and (grant:=self._selection()):
            self.bindings.pop(grant,None)
            self._rows()

    def start(self):
        if self.locked() or not self.connected():
            return
        if not self.bindings or not self.bindings.keys() <= self._valid().keys():
            self.say("Accorder les droits dans Travail partagé et associer au moins un certificat.", ERROR)
            return
        try:
            address = self.host.get().strip()
            port = self.port.get().strip()
            endpoint = link.validate_endpoint(address, int(port))
            if str(endpoint[1]) != port:
                raise ValueError
            files = tuple(self.files[k] for k in ("ca", "crt", "key"))
        except (KeyError,ValueError):
            self.say("Vérifier l’adresse privée, le port et les trois fichiers du maître.", ERROR)
            return
        token, result = threading.Event(), queue.Queue(maxsize=1)
        self.preparing = (token, result, time.monotonic()+5)
        self._enable()
        self.say("Contrôle des certificats. Aucune écoute ouverte.", DIM)
        parameters = (*endpoint, *files, list(self.bindings.items()))
        threading.Thread(target=_prepare, args=(token,result,parameters), daemon=True,
                         name="lanterne-certificats").start()

    def _confirm(self, server):
        if self.closed:
            server.close()
            return
        address, port = server.address
        scope = "Cet ordinateur uniquement" if address=="127.0.0.1" else "Réseau privé"
        grants = self._valid()
        if not self.bindings or any(g not in grants for g in self.bindings):
            server.close()
            self.stop()
            self.say("Les droits ont changé. Refaire les associations.", ERROR)
            return
        lines = []
        for grant, path in sorted(self.bindings.items()):
            role = {"READ":"lecture", "EDIT":"propositions", "MODEL":"modèle en aveugle"}[grants[grant].role]
            name = Path(path).name
            if not name.isprintable() or len(name)>100:
                server.close()
                self.stop()
                self.say("Nom du certificat trop long ou illisible.", ERROR)
                return
            lines.append(f"Poste {grant.station}  ·  {role}  ·  {name}")
        prompt = (f"{scope}   /   {address}  ·  port {port}\n\n" + "\n".join(lines)
                  + "\n\nChaque poste reçoit les droits indiqués. Le rôle Modèle partage les ID sélectionnés "
                    "en aveugle. Les propositions devront être acceptées "
                    "par le maître. Fermer la fenêtre coupe les accès réseau.\n\nOuvrir maintenant ?")
        # Tk dialogs can dispatch callbacks. Recheck identity after confirmation.
        expected = dict(self.bindings)
        self.review = (server, expected, None)
        try:
            answer = messagebox.askyesno("Autoriser les postes sélectionnés", prompt,
                                         default="no", parent=self.win)
        except tk.TclError:
            answer = False
        if self.closed or not self.review or self.review[0] is not server:
            server.close()
            return
        if not answer or not self.connected() or not expected.keys() <= self._valid().keys():
            self.stop()
            return
        self.review = (server, expected, time.monotonic()+4)
        self.refresh()

    def _reviewed(self):
        if not self.review or self.review[2] is None:
            return
        server, expected, deadline = self.review
        if (not expected.keys() <= self._valid().keys() or expected != self.bindings
                or time.monotonic()>=deadline or not self.connected()):
            self.stop()
            self.say("Les droits ont changé. Aucune ouverture.", ERROR)
            return
        self.review = None
        try:
            self.router = link.Router(server.start(), self.desk.dispatch)
        except (OSError, RuntimeError):
            server.close()
            self.stop()
            self.say("Adresse indisponible ou port occupé. Aucune écoute.", ERROR)
            return
        self._enable()
        self.state.configure(text=f"{server.address[0]}  ·  {server.address[1]}", fg=LIVE)
        self.say("Écoute active. Garder la fenêtre ouverte pour recevoir les invités.", LIVE)

    def receive(self, message):
        if self.closed:
            return False
        if message.startswith(("OK COLLAB REQUEST ", "ERR COLLAB REQUEST ")):
            if self.router:
                self._route(message)
            return True
        if message.startswith("OK COLLAB CLOSE ") and self.snapshot and self.connected():
            # CHECK a déjà établi une session plus récente de ce moteur.
            # Laisser le panneau maître traiter son reçu sans faire perdre
            # à l'invité actuel sa propre réponse, éventuellement en vol.
            try:
                fields = _fields(message.split(" ", 5)[3:], "session revision")
                if (_num(fields["session"], 1) < self.snapshot.session
                        and _num(fields["revision"]) <= self.snapshot.revision):
                    return False
            except ValueError:
                pass  # Fermeture ambiguë, couper les accès.
        if message.startswith(("OK LOAD ", "OK RECOVER ", "OK RESTORE ", "OK RESUME ",
                               "OK STANDBY ", "OK RELEASE", "OK COLLAB CLOSE ")):
            self._forget_access()
            self.say("Session fermée. Réattribuer les droits avant de reprendre.")
        elif message.startswith(("OK COLLAB GRANT ", "OK COLLAB REVOKE ", "OK COLLAB LEAVE ")):
            if self.preparing or self.review:
                self.stop()
            self.refresh()
        elif message.startswith("OK COLLAB OPEN "):
            self.refresh()
        elif message.startswith("OK COLLAB CHECK "):
            fields = message.split()
            if not self.checking or fields[3:4] != [f"#{self.checking[0]}"]:
                # Le maître peut attendre son propre CHECK après une reconnexion.
                return False
            _, sent = self.checking
            self.checking = None
            try:
                self._observed(parse_status(fields[4:]), sent)
            except ValueError:
                self._forget_access()
                self.say("Droits périmés ou illisibles. Écoute coupée. Actualiser.", ERROR)
                return True
            grants = self._valid()
            for grant in set(self.bindings)-grants.keys():
                del self.bindings[grant]
                if self.router:
                    self.router.server.revoke(grant)
                elif self.preparing or self.review:
                    self.stop()
            if not self.bindings and self.locked():
                self.stop()
            if not grants:
                self.say("Ouvrir une session et accorder des droits dans Travail partagé.")
            elif not self.locked():
                self.say("Associer les certificats d’invités. L’écoute reste coupée jusqu’à confirmation.", DIM)
            self._reviewed()
            self._rows()
            return True
        return False

    def _pump(self):
        self.timer = None
        if self.closed:
            return
        if not self.connected():
            self._forget_access()
            self.say("Liaison au moteur perdue. Réouvrir la fenêtre après reconnexion.", ERROR)
            return
        if self.checking and time.monotonic() >= self.checking[1] + 4:
            self.checking = None
            self.stop()
            self.say("Droits indisponibles. Écoute coupée. Actualiser avant de reprendre.", ERROR)
        if self.preparing:
            token, result, deadline = self.preparing
            try:
                server = result.get_nowait()
            except queue.Empty:
                if time.monotonic() >= deadline:
                    self.stop()
                    self.say("Fichiers indisponibles. Ouverture annulée.", ERROR)
            else:
                self.preparing = None
                if server is None:
                    self.stop()
                    self.say("Certificats refusés. Vérifier la clé, les formats et les doublons.", ERROR)
                else:
                    self._confirm(server)
        if self.closed:
            return
        if self.review and self.review[2] is not None and time.monotonic() >= self.review[2]:
            self.stop()
            self.say("Confirmation des droits indisponible. Ouverture annulée.", ERROR)
        if self.router:
            # Pause new requests across an estimated expiry until a fresh
            # editor status either confirms a renewal or removes the grant.
            expired = not self.bindings.keys() <= self._valid().keys()
            if self.router.pending or not expired:
                self.router.step()
            if self.router.server.stopped.is_set():
                self.stop()
                self.say("Écoute interrompue. Vérifier les demandes et les reçus avant de reprendre.", ERROR)
            elif self.router.changed:
                self.router.changed = False
                self.say("Activité d’un poste invité. Actualiser Travail partagé pour consulter les demandes.", LIVE)
                self.refresh()
            elif expired and not self.checking:
                self.refresh()
        self.serial += 1
        if self.serial % 20 == 0:
            self._rows()
        self.timer = self.win.after(35,self._pump)

    def stop(self):
        self.checking = None
        if self.preparing:
            self.preparing[0].set()
            self.preparing = None
        if self.review:
            self.review[0].close()
            self.review = None
        if self.router:
            self.router.close()
            self.router = None
        if not self.closed:
            self._enable()
            self._rows()
            self.say("Écoute coupée. Les décisions et les accès du maître restent dans Travail partagé.", DIM)

    def _destroyed(self, event):
        if event.widget is self.win and not self.closed:
            self.close(destroy=False)

    def close(self, destroy=True):
        if self.closed:
            return
        self.closed = True
        self.stop()
        if self.timer:
            self.win.after_cancel(self.timer)
        self.timer = self.process = self.snapshot = self.checking = None
        self.deadlines.clear()
        self.bindings.clear()
        self.files.clear()
        self.desk.team_host = None
        if destroy:
            self.win.destroy()
        # Release Tk-owned variables while we are still on the UI thread.
        # The TLS worker may otherwise trigger collection of a retired panel.
        self.host = self.port = None
