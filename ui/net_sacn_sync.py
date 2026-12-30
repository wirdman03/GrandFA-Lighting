"""Profil E1.31 unicast. Le pupitre lit le moteur, aucune socket ici."""
import tkinter as tk
from tkinter import ttk
from typing import NamedTuple

if __package__:
    from . import net_dmx as net, net_sacn_send as send
else:
    import net_dmx as net
    import net_sacn_send as send


STATES = {"WAIT": "Attente", "SYNC": "Synchro", "LOST": "Perdue", "FAULT": "Défaut"}
FORCE = "Après perte de 2,5 s, Force 0 attend et Force 1 autorise le direct.\nLes données d’adresse 0 passent en direct."


class Record(NamedTuple):
    slot: int
    generation: int
    address: int
    mode: str
    age: int | None
    pending: int
    markers: int
    batches: int
    discarded: int
    timeouts: int
    sequence: int | None
    rejected: int
    missed: int

    @property
    def identity(self):
        return self.slot, self.generation, self.address

    @property
    def counts(self):
        return self.markers, self.batches, self.discarded, self.timeouts, self.rejected, self.missed


class Expected(NamedTuple):
    context: tuple
    prior: tuple[Record | send.Record, ...]


class Request(NamedTuple):
    tag: int
    context: tuple
    deadline: float
    purpose: str
    plan: net.Order | None
    output: bool


def eligible(spec):
    return spec.direction == "IN" and spec.protocol == "SACN"


def address(text):
    value = net.number(text, "Adresse de synchronisation", 1, 63999)
    if str(value) != text:
        raise ValueError("Saisir l’adresse sans zéro initial.")
    return value


def check_peers(spec, target, view, rows):
    if not eligible(spec) or not view.cid or not spec.source or spec.source == view.cid:
        raise ValueError("Sélectionner une entrée sACN unicast et vérifier les deux CID.")
    for row in rows:
        other = view.slots[row.slot].spec
        if row.address == target and spec.local_socket == other.local_socket:
            if other.remote_socket != spec.remote_socket or other.source != spec.source:
                raise ValueError(f"Adresse {target} déjà utilisée par une autre source sur la ligne {row.slot}.")
            if row.mode == "FAULT":
                raise ValueError(f"Couper la ligne {row.slot} en défaut avant de rejoindre ce groupe.")


def parse(fields, view):
    """Validation stricte de la réponse entière par rapport à NET STATUS."""
    if len(fields) != 2 or fields[0] != f"revision={view.revision}":
        raise ValueError("Révision de synchronisation différente. Relire les lignes.")
    raw = net.take(fields[1], "inputs")
    if raw == "-":
        return ()
    if not view.cid or len(raw) > 4096 or raw.count(",") >= 16:
        raise ValueError("CID du poste absent ou relevé hors limites.")
    rows, peers, clocks = [], {}, {}
    for token in raw.split(","):
        v = token.split("@")
        if len(v) != 13:
            raise ValueError("Relevé Sync sACN incomplet.")
        if any(field.startswith("0") and len(field) > 1 for field in v):
            raise ValueError("Écriture numérique ambiguë dans le relevé Sync sACN.")
        slot = net.number(v[0], "Ligne", 1, 16)
        generation = net.number(v[1], "Génération", 1, view.revision)
        flow = view.slots.get(slot)
        if (not flow or (rows and slot <= rows[-1].slot) or flow.generation != generation
                or not eligible(flow.spec) or flow.state == "READY"):
            raise ValueError("Ligne sACN absente, périmée ou dans le désordre.")
        spec = flow.spec
        target = address(v[2])
        key, peer = (spec.local_socket, target), (spec.remote_socket, spec.source)
        if peers.setdefault(key, peer) != peer:
            raise ValueError("Deux sources différentes sur la même adresse de synchronisation.")
        mode = v[3]
        if mode not in STATES or (mode == "FAULT") != (flow.state == "FAULT"):
            raise ValueError("État de synchronisation incompatible avec la ligne.")
        age = None if v[4] == "-" else net.number(v[4], "Âge", 0, net.MAX)
        pending = net.number(v[5], "En attente", 0, spec.universes)
        markers, batches, discarded, timeouts, rejected, missed = (
            net.number(x, "Compteur", 0, net.MAX) for x in (*v[6:10], *v[11:]))
        seq = None if v[10] == "-" else net.number(v[10], "Numéro de repère", 0, 255)
        if ((age is None) != (markers == 0) or (seq is None) != (markers == 0)
                or missed > 126*max(0, markers-1) or batches > markers or timeouts > markers
                or (mode == "WAIT" and markers)
                or (mode == "SYNC" and (age is None or age >= 2500
                                        or timeouts == markers < net.MAX))
                or (mode == "LOST" and (age is None or age < 2500 or not timeouts))
                or (mode == "FAULT" and pending)):
            raise ValueError("Compteurs ou délai Sync sACN incohérents.")
        # Un seul instantané par groupe. Une ligne arrivée après le dernier
        # repère attend encore le premier de sa propre génération.
        clock = mode, age, seq
        if mode in ("SYNC", "LOST") and clocks.setdefault(key, clock) != clock:
            raise ValueError("Repères différents dans le même groupe de synchronisation.")
        rows.append(Record(slot, generation, target, mode, age, pending, markers,
                           batches, discarded, timeouts, seq, rejected, missed))
    return tuple(rows)


def continuity(previous, rows):
    if previous is None:
        return
    if tuple(r.identity for r in previous) != tuple(r.identity for r in rows):
        raise ValueError("Le profil Sync sACN a changé sans nouvelle révision.")
    for before, after in zip(previous, rows):
        if any(n < m for n, m in zip(after.counts, before.counts)):
            raise ValueError("Compteurs Sync sACN en recul. Relire les lignes.")
        if isinstance(after, send.Record):
            send.sequence(before, after)
        if before.markers == after.markers < net.MAX and (
                before.sequence != after.sequence
                or (after.age is not None and after.age < before.age)):
            raise ValueError("Numéro ou âge modifié sans nouveau repère.")


def concise(value):
    if value is None:
        return "—"
    return value if value < 1_000_000 else f"{value:.2g}"


class Panel:
    def __init__(self, owner, frame, footer):
        self.owner, self.frame = owner, frame
        self.until = self.next = self.at = 0
        self.request = self.sample = self.proposed = self.approval = None
        self.output = False
        self.retry = 0
        self.option = tk.BooleanVar(owner.win)
        self.address = tk.StringVar(owner.win)
        self.picker = tk.Frame(footer, bg=net.BG)
        self.box = ttk.Checkbutton(self.picker, text="Sync sACN", variable=self.option, command=self.choose)
        self.box.pack(side="left")
        self.fields = tk.Frame(self.picker, bg=net.BG)
        net.caption(self.fields, "Adresse", net.INK, 12)
        self.entry = net._field(self.fields, self.address, 6)
        self.review_button = net._button(self.fields, "Vérifier", self.review)
        self.entry.bind("<Return>", self.review)
        net.watch_write(owner.win, self.address, self.edit)
        bar = net._row(frame, 0)
        self.selector = ttk.Combobox(bar, values=("Entrées", "Sortie"), state="readonly", width=8)
        self.selector.current(0)
        self.selector.pack(side="left", padx=(0, 6))
        self.selector.bind("<<ComboboxSelected>>", self.select)
        self.read = net._button(bar, "Lire Sync sACN", self.ask)
        self.watch = net._button(bar, "Suivre 60 s", self.toggle)
        self.state = net.caption(bar, "", net.DIM, 12, width=1)
        self.state.pack_configure(fill="x", expand=True)
        self.input_columns = (
            ("Ligne", 47), ("Adresse", 62), ("Univers", 90), ("Mode", 68), ("Âge ms", 59),
            ("Attente", 60), ("Repères", 67), ("Lots", 59), ("Écartés", 59), ("Pertes", 57),
            ("Nº", 41), ("Refusés", 63), ("Sauts", 58),
        )
        area = net._row(frame, 1)
        style = ttk.Style(owner.win)
        style.configure("SacnSync.Treeview", rowheight=22, font=("Helvetica", -12))
        style.configure("SacnSync.Treeview.Heading", font=("Helvetica", -11, "bold"))
        self.table = ttk.Treeview(area, show="headings", height=2, selectmode="browse",
                                  style="SacnSync.Treeview")
        self.table.tag_configure("fault", foreground="#ffacac", background="#4e272c")
        self.table.tag_configure("lost", foreground="#ffce85", background="#42311d")
        scroll = ttk.Scrollbar(area, orient="vertical", command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.table.pack(fill="both", expand=True)
        self.table.bind("<<TreeviewSelect>>", self.describe)
        self.detail = net._label(frame, "", net.INK, 12, width=1, anchor="w")
        self.detail.pack(fill="x")
        self.exact = tk.StringVar(owner.win)
        self.values = ttk.Entry(frame, textvariable=self.exact, width=1, state="readonly",
                                font=("Helvetica", -12))
        self.values.pack(fill="x")
        self.help = net._label(frame, "", net.DIM, 12, width=1, anchor="w")
        self.help.pack(fill="x")
        self.switch(False)

    def select(self, _=None):
        p = self.owner
        if p.closed:
            return
        if not p.ready or p.stage or p.sending or p.expected or self.verifying:
            self.selector.current(int(self.output))
            return
        if self.selector.current() != int(self.output):
            self.switch(self.selector.current() == 1)
            p.controls()

    def switch(self, output):
        # Une réponse tardive de l’autre sens ne doit pas changer le relevé.
        self.output = output
        self.selector.current(int(output))
        self.reset()
        columns = send.COLUMNS if output else self.input_columns
        self.table.configure(columns=tuple(k for k, _ in columns))
        for key, width in columns:
            self.table.column(key, width=width, minwidth=32, anchor="center")
            self.table.heading(key, text=key)
        if output:
            text = ("Force 0 · Repères remis à UDP localement · Sans repère = niveaux remis avant abandon"
                    " · Vérifier le récepteur")
        else:
            text = ("Force après perte de 2,5 s   ·   0 attend un repère"
                    "   ·   1 autorise le direct   ·   Adresse 0 dans les données = direct")
        self.help.configure(text=text)

    @property
    def verifying(self):
        return bool(self.request and self.request.purpose == "verify")

    @property
    def editing(self):
        return self.option.get() and self.proposed is None

    def visible(self):
        return self.owner.book.select() == str(self.frame)

    def status(self, message, color=net.DIM):
        self.state.configure(text=message, fg=color)

    def controls(self, available):
        self.selector.configure(state="readonly" if available else "disabled")
        net.enable(self.read, available and not self.request)
        net.enable(self.watch, self.until or (available and not self.request))
        self.watch.configure(text="Arrêter le suivi" if self.until else "Suivre 60 s")

    def offer(self, plan):
        p = self.owner
        if not (plan and plan.verb == "ARM" and (eligible(plan.value) or send.eligible(plan.value))):
            if self.picker.winfo_manager():
                self.picker.pack_forget()
                if not p.announcement.winfo_manager() and not p.sync.box.winfo_manager():
                    p.notice.configure(wraplength=880)
            if self.request and self.request.purpose == "review":
                self.request = None
            self.approval = self.proposed = None
            self.option.set(False)
            if self.address.get():
                self.address.set("")
            return
        if not self.picker.winfo_manager():
            self.picker.pack(side="right", before=p.notice, padx=(4, 0))
        active = self.option.get()
        p.notice.configure(wraplength=510 if active else 690)
        self.box.configure(text="Émettre Sync" if send.eligible(plan.value) else "Sync sACN")
        net.enable(self.box, p.ready)
        if active:
            if not self.fields.winfo_manager():
                self.fields.pack(side="left")
            net.enable(self.review_button, p.ready and not self.request and bool(self.address.get()))
        else:
            self.fields.pack_forget()

    def choose(self):
        p = self.owner
        plan = p.stage
        if (not p.connected() or not p.ready or not plan or plan.verb != "ARM"
                or not (eligible(plan.value) or send.eligible(plan.value))):
            self.option.set(False)
            return
        output = send.eligible(plan.value)
        if output != self.output:
            self.switch(output)
        self.invalidate()
        if self.option.get():
            note = ("Le même pair recevra les niveaux puis leurs repères." if output else
                    "Avant le premier repère, seules les données à l’adresse 0 passent en direct.")
            p.say("Saisir l’adresse de 1 à 63 999, puis vérifier.\n"+note, net.GOLD)
            self.entry.focus_set()
        else:
            self.address.set("")
            effect = "Émission réelle" if output else "Réception ordinaire"
            p.say(f"{effect} sans synchronisation. Relire avant de confirmer.", net.GOLD)
            p.query(passive=True)

    def invalidate(self):
        p = self.owner
        self.approval = self.proposed = self.request = None
        p.checked = False
        if p.stage and p.stage.sacn_address is not None:
            old = p.stage
            p.stage = old._replace(sacn_address=None, line=f"NET ARM {old.revision} {old.slot}")
        p.controls()

    def edit(self, *_):
        p = self.owner
        if not p.closed and p.stage and self.option.get():
            self.invalidate()
            p.say(send.WARNING if self.output else FORCE, net.GOLD)

    def review(self, _=None):
        p = self.owner
        plan = p.stage
        if (not p.connected() or not p.ready or not plan or plan.verb != "ARM"
                or not self.option.get() or self.request):
            return "break"
        self.invalidate()
        try:
            if net.time.monotonic() >= plan.expires:
                raise ValueError("Confirmation expirée. Reprendre la préparation.")
            if p.view.revision == net.MAX:
                raise ValueError("La révision réseau est épuisée.")
            self.proposed = address(self.address.get())
            updated = p.order("ARM", plan.expires)
            if updated._replace(line=plan.line, sacn_address=plan.sacn_address) != plan:
                raise ValueError("L’entrée a changé. Relire les lignes.")
        except ValueError as exc:
            self.proposed = None
            p.say(str(exc), net.ERROR)
            return "break"
        p.stage = updated
        p.say("Vérification des lignes, du CID et de l’adresse de synchronisation…", net.GOLD)
        p.query(passive=True)
        return "break"

    def choice(self, spec):
        target = address(self.address.get())
        matches = send.eligible(spec) if self.output else eligible(spec)
        if self.proposed != target or not matches:
            raise ValueError("Vérifier l’adresse et le sens de la ligne sACN unicast.")
        return target

    def question(self, plan):
        spec, cid = plan.value, self.owner.view.cid
        if send.eligible(spec):
            return send.question(plan, cid), "Émettre"
        target = plan.sacn_address or "à vérifier"
        text = (f"Entrée nº {spec.slot} · {spec.span} · Sync sACN {target} · Niveaux réels\n"
                f"Poste {spec.local}/{spec.prefix}:{spec.local_port}  CID {cid}\n"
                f"Source {spec.remote_socket}  CID {spec.source}")
        return text, "Armer"

    def approved(self, plan):
        return bool(plan.sacn_address and self.option.get() and self.sample is not None
                    and self.output == send.eligible(plan.value)
                    and self.approval == (plan, self.owner.view.context)
                    and self.address.get() == str(plan.sacn_address) and self.proposed == plan.sacn_address)

    def after_arm(self, plan):
        # Prévoir uniquement la transition de la ligne confirmée. La réponse
        # générique ARM ne porte ni le profil ni l’identité des autres lignes.
        view = self.owner.view
        revision = plan.revision+1
        identities = tuple((plan.value, revision, "ARMED") if slot == plan.slot else flow.identity
                           for slot, flow in sorted(view.slots.items()))
        return Expected((revision, view.cid, identities), self.sample)

    def describe(self, _=None):
        if self.owner.closed:
            return
        selection = self.table.selection()
        row = next((r for r in self.sample or () if selection == (str(r.slot),)), None)
        if not row:
            hint = ("Préparer une sortie sACN, cocher « Émettre Sync »" if self.output else
                    "Préparer une entrée sACN, cocher « Sync sACN »")
            self.detail.configure(text=hint+", saisir l’adresse puis vérifier avant de confirmer.")
            self.exact.set("Sélectionner une ligne pour consulter et copier les compteurs exacts.")
            return
        spec = self.owner.view.slots[row.slot].spec
        if self.output:
            self.detail.configure(text=f"Sortie {row.slot} · {spec.path} · CID {self.owner.view.cid}")
            self.exact.set(send.details(row, spec))
            self.values.xview_moveto(0)
            return
        self.detail.configure(text=f"Entrée {row.slot} · {spec.path} · CID {spec.source}")
        age = "—" if row.age is None else f"{row.age} ms"
        self.exact.set(f"Gén. {row.generation} · Âge {age} · Repères {row.markers} · Lots {row.batches}"
                       f" · Trames écartées {row.discarded} · Pertes de synchro {row.timeouts}"
                       f" · Repères refusés {row.rejected} · Manquants {row.missed}")
        self.values.xview_moveto(0)

    def reset(self, text="", error=False):
        if not text:
            text = ("Lecture sur demande de la sortie synchronisée." if self.output
                    else "Lecture sur demande des entrées sACN synchronisées.")
        self.retry = 0
        self.until = self.next = self.at = 0
        self.request = self.sample = self.approval = self.proposed = None
        self.table.delete(*self.table.get_children())
        self.describe()
        self.status(text, net.ERROR if error else net.DIM)

    def stop(self):
        if not self.verifying and (self.until or self.request):
            self.reset("Suivi arrêté. Les liaisons restent inchangées.")
            self.owner.controls()

    def toggle(self):
        if self.until:
            self.stop()
        elif self.visible() and not self.request:
            self.until = net.time.monotonic()+60
            if not self.ask():
                self.until = 0

    def ask(self, purpose="read", plan=None):
        p = self.owner
        if (not p.connected() or not p.ready or self.request or p.sending or p.expected
                or (p.pending and not p.pending.passive)):
            return False
        if purpose == "read" and (p.stage or not self.visible()):
            return False
        if purpose == "review" and (p.stage != plan or not plan or not plan.sacn_address):
            return False
        if plan and self.output != send.eligible(plan.value):
            return False
        deadline = net.time.monotonic()+2
        if purpose == "review":
            deadline = min(deadline, plan.expires)
        tag = next(net.TAGS) & net.MAX
        self.request = Request(tag, p.view.context, deadline, purpose, plan, self.output)
        self.status("Vérification de l’armement…" if purpose == "verify" else "Lecture du moteur…")
        p.controls()
        verb = "SACNSEND" if self.output else "SACNSYNC"
        p.desk.dispatch(f"NET {verb} {tag}")
        return True

    def fail(self, message):
        p, request = self.owner, self.request
        self.reset(message, True)
        if request and request.purpose == "review":
            p.cancel()
            p.say("Armement Sync sACN annulé. " + message, net.ERROR)
        elif request and request.purpose == "verify":
            effect = "Émission" if request.output else "Réception"
            p.say(f"{effect} possible, Sync sACN non confirmé. " + message, net.ERROR)
        p.controls()

    def tick(self, now):
        if self.request and now >= self.request.deadline:
            self.fail("Réponse absente ou profil indisponible. Relire les lignes.")
        elif self.until and (now >= self.until or not self.visible()):
            self.stop()
        elif self.until and not self.request and now >= self.next:
            self.ask()
        elif self.sample is not None and not self.request:
            if now-self.at >= 10:
                # A review can approach the expiry of a previous observation.
                if not self.owner.stage:
                    self.reset("Relevé périmé. Relire les lignes.")
            else:
                count = len(self.sample)
                noun = "entrée" if count == 1 else "entrées"
                suffix = f" · suivi {int(self.until-now+.999)} s" if self.until else ""
                if self.output:
                    label = "1 sortie" if count else "Aucune sortie"
                    if self.retry:
                        label = f"Protection à la lecture · {self.retry} ms"
                    self.status(f"{label} · relevé il y a {now-self.at:.1f} s{suffix}",
                                net.GOLD if self.retry else net.DIM)
                else:
                    self.status(f"{count} {noun} · relevé il y a {now-self.at:.1f} s{suffix}")

    def receive(self, message, parts):
        p, request = self.owner, self.request
        if (not request or len(parts) < 4 or parts[3] != f"#{request.tag}"
                or parts[2] != ("SACNSEND" if request.output else "SACNSYNC")):
            return
        now = net.time.monotonic()
        try:
            if (len(message) > 4096 or not message.isascii() or parts[0] != "OK"
                    or now >= request.deadline or request.context != p.view.context or not p.ready
                    or request.output != self.output):
                raise ValueError("Profil non reconnu ou relevé périmé. Relire les lignes.")
            if self.output:
                self.retry, rows = send.parse(parts[4:], p.view)
            else:
                rows = parse(parts[4:], p.view)
            continuity(self.sample, rows)
            plan = request.plan
            if request.purpose == "review":
                if (not self.option.get() or p.stage != plan or plan != p.order("ARM", plan.expires)
                        or now >= plan.expires):
                    raise ValueError("La préparation a changé ou expiré.")
                if self.output:
                    send.check_group(plan.value, p.view, rows, self.retry)
                else:
                    check_peers(plan.value, plan.sacn_address, p.view, rows)
                self.approval = plan, request.context
                p.checked = True
                p.say(send.WARNING if self.output else FORCE, net.GOLD)
            elif request.purpose == "verify":
                expected = p.submitted_sync
                row = next((r for r in rows if r.slot == plan.slot), None)
                if (not expected or request.context != expected.context or not row or row.mode == "FAULT"
                        or row.identity != (plan.slot, plan.revision+1, plan.sacn_address)):
                    raise ValueError("Vérifier l’adresse et les lignes. Couper si nécessaire.")
                continuity(expected.prior, tuple(r for r in rows if r.slot != plan.slot))
                if self.output:
                    label = "repères remis à UDP" if row.mode == "LIVE" else "en attente de niveaux"
                    title = f"Sortie {row.slot}"
                else:
                    label = {"WAIT": "en attente du premier repère", "SYNC": "repères reçus",
                             "LOST": "repères perdus"}[row.mode]
                    title = f"Ligne {row.slot}"
                p.say(f"{title} armée en Sync sACN · adresse {row.address} · {label} à la vérification.",
                      net.LIVE if row.mode in ("SYNC", "LIVE") else net.GOLD)
        except ValueError as exc:
            self.fail(str(exc))
            return
        self.request = None
        self.at, self.next, self.sample = now, now+.5, rows
        for r in rows:
            spec = p.view.slots[r.slot].spec
            if self.output:
                values = (r.slot, r.address, spec.span, send.STATES[r.mode], concise(r.age),
                          f"{r.present.bit_count()}/{spec.universes}", concise(r.markers),
                          concise(r.sequence), r.aborted, r.partial)
            else:
                values = (r.slot, r.address, spec.span, STATES[r.mode], concise(r.age),
                          f"{r.pending}/{spec.universes}", concise(r.markers), concise(r.batches),
                          concise(r.discarded), concise(r.timeouts), concise(r.sequence),
                          concise(r.rejected), concise(r.missed))
            tags = ("fault",) if r.mode == "FAULT" else ("lost",) if r.mode == "LOST" else ()
            key = str(r.slot)
            if self.table.exists(key):
                self.table.item(key, values=values, tags=tags)
            else:
                self.table.insert("", "end", iid=key, values=values, tags=tags)
        if rows and not self.table.selection():
            key = str(plan.slot if request.purpose == "verify" else rows[0].slot)
            self.table.selection_set(key)
            self.table.see(key)
        self.describe()
        self.tick(now)
        p.controls()

    def close(self):
        self.request = self.sample = self.approval = self.proposed = None
        self.until = 0
