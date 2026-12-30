"""Lecture locale des compteurs de transfert DMX. Aucune écriture dans le moteur."""
from math import ceil
import re
import time
import tkinter as tk
from tkinter import ttk
from typing import NamedTuple

if __package__:
    from .gridview import DIM, ERROR, FIELD, GOLD, INK, LIVE, _button, _label, _row
    from .net_dmx import MAX, PROTOCOLS, SACN, STATES, TAGS, enable, take
else:
    from gridview import DIM, ERROR, FIELD, GOLD, INK, LIVE, _button, _label, _row
    from net_dmx import MAX, PROTOCOLS, SACN, STATES, TAGS, enable, take


PERIOD = 1.0
DURATION = 60.0
TIMEOUT = 3.0
MAX_SIZE = 4096
UNSIGNED = re.compile(r"(?:0|[1-9][0-9]{0,19})")


class Row(NamedTuple):
    slot: int
    generation: int
    submitted: int
    taken: int
    contention: int
    replaced: int
    blocked: int
    stale: int
    max_age_us: int

    @property
    def dropped(self):
        # Les trois lectures atomiques peuvent encadrer une mise à jour.
        return min(MAX, self.contention + self.replaced + self.blocked)

    def comparison(self, reference):
        return tuple(count(n, reference[i] if reference else 0) for i, n in enumerate(self[2:8], 2))


class Sample(NamedTuple):
    revision: int
    skipped: int
    outputs: tuple[Row, ...]
    key: tuple
    at: float


class Request(NamedTuple):
    tag: int
    process: object
    context: tuple
    deadline: float


def output_key(view):
    """La coupure d’une ligne conserve ses compteurs jusqu’au prochain armement."""
    return tuple((flow.spec, flow.generation, view.cid if flow.spec.protocol in SACN else "")
                 for _, flow in sorted(view.slots.items()) if flow.spec.direction == "OUT")


def _unsigned(raw):
    if not UNSIGNED.fullmatch(raw) or int(raw) > MAX:
        raise ValueError("Compteur de cadence illisible.")
    return int(raw)


def parse_timing(parts, view, at):
    if len(parts) != 3:
        raise ValueError("Relevé de cadence incomplet.")
    revision = _unsigned(take(parts[0], "revision"))
    if revision != view.revision:
        raise ValueError("Révision réseau différente. Actualiser les liaisons.")
    skipped = _unsigned(take(parts[1], "skipped"))
    text = take(parts[2], "outputs")
    key = output_key(view)
    cells = [] if text == "-" else text.split(",", 16)
    if len(cells) != len(key) or len(key) > 16:
        raise ValueError("Liste des sorties différente. Actualiser les liaisons.")
    rows = []
    for raw, (spec, generation, _) in zip(cells, key):
        fields = raw.split("@", 9)
        if len(fields) != 9:
            raise ValueError("Ligne de cadence incomplète.")
        row = Row(*(_unsigned(value) for value in fields))
        if row.slot != spec.slot or row.generation != generation:
            raise ValueError("Ligne ou génération différente. Actualiser les liaisons.")
        if row.max_age_us >= 100_000 or not generation and any(row[2:]):
            raise ValueError("Compteurs incompatibles avec la génération ou l’âge maximal.")
        # Les compteurs d'un même relevé ne sont pas lus sous verrou commun.
        # Une prise peut ainsi être plus récente que le dernier dépôt observé.
        rows.append(row)
    return Sample(revision, skipped, tuple(rows), key, at)


def check_order(current, previous):
    if previous is None:
        return
    if (current.key != previous.key or current.revision < previous.revision or current.at < previous.at
            or current.skipped < previous.skipped
            or any(a < b for row, old in zip(current.outputs, previous.outputs)
                   for a, b in zip(row[2:], old[2:]))):
        raise ValueError("Sorties modifiées ou compteurs en recul. Reprendre une référence.")


def count(value, reference=0):
    """Un compteur au plafond ne donne plus un écart exact, même entre deux MAX."""
    if value < reference:
        raise ValueError("Compteur en recul.")
    if value == MAX:
        return "saturé"
    return str(value - reference)


def _brief(value):
    text = str(value)
    return text if len(text) <= 7 else text[:3]+"…"+text[-3:]


def _age(row):
    return "—" if not row.taken and not row.max_age_us else str(row.max_age_us)


class Timing:
    """Onglet intégré à NetDmx, l'horloge et la réception sont celles du parent."""

    def __init__(self, owner, frame):
        self.owner, self.frame = owner, frame
        self.pending = self.sample = self.baseline = None
        self.following = False
        self.next_due = self.until = self.last_tick = 0
        self.closed = False
        self.requests = 0
        self.detail_slot = None
        self.build()
        self.reset()

    def build(self):
        bar = _row(self.frame, 1)
        self.read_button = _button(bar, "Lire", self.request)
        self.watch_button = _button(bar, "Suivre 60 s", self.toggle)
        self.pin_button = _button(bar, "Prendre référence", self.pin)
        self.clear_button = _button(bar, "Totaux", self.clear_baseline)
        self.header = _label(bar, "", DIM, -13, width=1, anchor="w")
        self.header.pack(side="left", fill="x", expand=True, padx=6)
        box = _row(self.frame, 1)
        columns = (("Nº", 39), ("Protocole", 118), ("Génér.", 73), ("Max µs", 69),
                   ("Dépôts", 69), ("Prises", 69), ("Occupé", 70), ("Remplacés", 91),
                   ("Pile UDP", 75), ("Rejets", 69), ("Périmés", 71))
        style = ttk.Style(self.frame)
        style.configure("NetTiming.Treeview", rowheight=24, font=("Helvetica", -13))
        style.configure("NetTiming.Treeview.Heading", font=("Helvetica", -13, "bold"))
        self.table = ttk.Treeview(box, columns=[name for name, _ in columns], height=2,
                                  selectmode="browse", show="headings", style="NetTiming.Treeview")
        for column, width in columns:
            self.table.heading(column, text=column)
            self.table.column(column, anchor="center", width=width, minwidth=32)
        self.table.tag_configure("error", background="#ffe0dc", foreground="#652324")
        self.table.tag_configure("warning", background="#ffe9c6", foreground="#502709")
        scroll = ttk.Scrollbar(box, command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.table.pack(fill="x", expand=True)
        self.table.bind("<<TreeviewSelect>>", self.select)
        info = _row(self.frame, 1)
        # Les Text à retour automatique peuvent boucler sans fin dans un
        # onglet non affiché sous Aqua. Largeur de texte indépendante de Tk.
        self.detail = tk.Canvas(info, height=39, width=800, bg=FIELD, highlightthickness=0,
                                takefocus=True, yscrollincrement=16)
        scroll = ttk.Scrollbar(info, command=self.detail.yview)
        scroll.pack(side="right", fill="y")
        self.detail.configure(yscrollcommand=scroll.set)
        self.detail.pack(fill="x", expand=True)
        self.detail.bind("<MouseWheel>", lambda e: self.detail.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        for event, step in (("<Button-4>", -1), ("<Button-5>", 1), ("<Up>", -1), ("<Down>", 1),
                            ("<Prior>", -2), ("<Next>", 2)):
            self.detail.bind(event, lambda e, n=step: self.detail.yview_scroll(n, "units"))

    def _info(self, message, slot=None):
        position = self.detail.yview()[0] if slot and self.detail_slot == slot else 0
        self.detail_slot = slot
        self.detail.delete("all")
        item = self.detail.create_text(5, 2, text=message, anchor="nw", width=820, fill=INK,
                                       font=("Helvetica", -13))
        self.detail.configure(scrollregion=(0, 0, 830, self.detail.bbox(item)[3]+3))
        self.detail.yview_moveto(position)

    def visible(self):
        return not self.closed and self.owner.book.select() == str(self.frame)

    def available(self):
        p = self.owner
        return (self.visible() and not p.closed and not p.desk.closing and p.ready
                and p.process is not None and p.process is p.desk.proc and p.process.poll() is None
                and not p.sending and not p.expected and not p.stage and (not p.pending or p.pending.passive)
                and not (p.discovery_pending and p.discovery_pending.purpose == "verify"))

    def controls(self):
        if self.closed or self.owner.closed:
            return
        active = self.available()
        busy = bool(self.following or self.pending)
        enable(self.read_button, active and not busy)
        self.watch_button.configure(text="Arrêter" if self.following else "Annuler" if self.pending else "Suivre 60 s")
        enable(self.watch_button, active or busy)
        enable(self.pin_button, active and self.sample and not self.pending)
        enable(self.clear_button, self.baseline is not None)

    def reset(self, message="", *, preserve=False, error=False):
        if self.closed:
            return
        self.pending = self.sample = None
        self.following = False
        self.last_tick = self.next_due = self.until = self.requests = 0
        if not preserve:
            self.baseline = None
        self.table.delete(*self.table.get_children())
        state = "Référence conservée" if self.baseline else "Lecture locale"
        self.header.configure(text=state, fg=ERROR if error else GOLD if message else DIM)
        self._info(message or "Lire les transferts du rendu vers les sorties. Aucun paquet envoyé par ce relevé.\n"
                   "Prendre référence compare les prochains relevés au relevé choisi, sans effacer les compteurs.")
        self.controls()

    def transition(self, previous, current):
        if not (self.pending or self.sample or self.baseline or self.following):
            return
        changed = output_key(previous) != output_key(current)
        if changed:
            self.reset("Sorties ou générations modifiées. Relire les compteurs puis reprendre une référence.")
        else:
            self.reset("État réseau modifié. Relire les compteurs pour cette génération.", preserve=True)

    def close(self):
        self.closed = True
        self.pending = self.sample = self.baseline = None
        self.following = False

    def stop(self):
        if not self.closed and (self.pending or self.following):
            self.pending = None
            self.following = False
            self._title(time.monotonic())
            self.controls()

    def request(self):
        if self.available() and not self.pending and not self.following:
            self._ask(time.monotonic())

    def toggle(self):
        if self.pending or self.following:
            self.stop()
        elif self.available():
            now = time.monotonic()
            self.following = True
            self.until = now + DURATION
            self.requests = 0
            self._ask(now)

    def _ask(self, now):
        p = self.owner
        tag = next(TAGS) & MAX
        self.pending = Request(tag, p.process, p.view.context, now + TIMEOUT)
        self.last_tick = now
        self.next_due = now + PERIOD
        if self.following:
            self.requests += 1
        self._title(now)
        self.controls()
        p.desk.dispatch(f"NET TIMING {tag}")

    def tick(self, now):
        if self.closed or not (self.pending or self.following):
            return
        if not self.available():
            self.stop()
        elif now < self.last_tick:
            self.reset("Horloge en recul. Relire les compteurs.", error=True)
        elif self.pending and now >= self.pending.deadline:
            self.reset("Réponse de cadence absente. Reprendre la lecture manuellement.", error=True)
        elif self.following and (now >= self.until or self.requests >= 60 and not self.pending):
            self.stop()
        elif self.following and not self.pending and now >= self.next_due:
            self._ask(now)
        else:
            self._title(now)
        self.last_tick = now

    def receive(self, message, parts):
        req = self.pending
        if self.closed or not req or len(parts) < 4 or parts[3] != f"#{req.tag}":
            return
        now = time.monotonic()
        if (not self.available() or self.owner.process is not req.process
                or self.owner.view.context != req.context):
            self.reset("Contexte réseau modifié. Relire les compteurs.", error=True)
            return
        if self.following and now >= self.until:
            self.stop()
            return
        try:
            if now < self.last_tick or now >= req.deadline:
                raise ValueError("Réponse de cadence hors délai. Relire les compteurs.")
            if len(message) > MAX_SIZE or not message.isascii() or message != " ".join(parts):
                raise ValueError("Réponse de cadence illisible.")
            if parts[0] != "OK":
                raise ValueError("Relevé refusé par le moteur. Vérifier la liaison.")
            current = parse_timing(parts[4:], self.owner.view, now)
            check_order(current, self.sample)
            check_order(current, self.baseline)
        except ValueError as exc:
            self.reset(str(exc), error=True)
            return
        self.pending = None
        self.last_tick = now
        self.sample = current
        self.draw()
        self.controls()

    def pin(self):
        if self.available() and self.sample and not self.pending:
            self.baseline = self.sample
            self.draw()
            self.controls()

    def clear_baseline(self):
        if not self.closed and self.baseline:
            self.baseline = None
            if self.sample:
                self.draw()
            else:
                self._title(time.monotonic())
            self.controls()

    def _title(self, now):
        if self.following:
            state = f"Suivi {max(0, ceil(self.until-now))} s"
        elif self.pending:
            state = "Lecture…"
        else:
            state = "Instantané" if self.sample else "Suivi arrêté"
        if self.sample:
            ref = self.baseline
            mode = f"Réf. +{self.sample.at-ref.at:.1f} s" if ref else "Totaux"
            skipped = count(self.sample.skipped, ref.skipped if ref else 0)
            state += f"  ·  {mode}  ·  Passages ignorés {_brief(skipped)}"
            color = GOLD if skipped != "0" else LIVE
        else:
            color = DIM
        self.header.configure(text=state, fg=color)

    def draw(self):
        sample = self.sample
        before = self.baseline
        p = self.owner
        for i, row in enumerate(sample.outputs):
            old = before.outputs[i] if before else None
            flow = p.view.slots[row.slot]
            nums = row.comparison(old)
            dropped = count(row.dropped, old.dropped if old else 0)
            fields = (row.slot, PROTOCOLS[flow.spec.protocol], _brief(row.generation), _age(row),
                      *(_brief(value) for value in nums[:5]), _brief(dropped), _brief(nums[5]))
            fault = flow.state == "FAULT"
            tags = ("error",) if fault else ("warning",) if dropped != "0" or nums[5] != "0" else ()
            item = str(row.slot)
            if self.table.exists(item):
                self.table.item(item, values=fields, tags=tags)
            else:
                self.table.insert("", "end", iid=item, values=fields, tags=tags)
        if sample.outputs and not self.table.selection():
            fallback = str(sample.outputs[0].slot)
            preferred = str(p.selected)
            initial = preferred if self.table.exists(preferred) else fallback
            self.table.selection_set(initial)
            self.table.focus(initial)
            self.table.see(initial)
        self._title(time.monotonic())
        self.select()

    def select(self, _=None):
        if self.closed or not self.sample:
            return
        picked = self.table.selection()
        ref = self.baseline
        skipped = count(self.sample.skipped, ref.skipped if ref else 0)
        if not self.sample.outputs:
            self._info(f"Aucune sortie configurée. Passages ignorés par le processus {skipped}.\n"
                       "Les entrées ne sont pas comptées dans cet onglet.")
            return
        if not picked:
            self._info("Choisir une sortie pour afficher le détail des compteurs.")
            return
        for i, row in enumerate(self.sample.outputs):
            if str(row.slot) == picked[0]:
                break
        else:
            return
        old = ref.outputs[i] if ref else None
        flow = self.owner.view.slots[row.slot]
        submitted, taken, busy, replaced, blocked, stale = row.comparison(old)
        dropped = count(row.dropped, old.dropped if old else 0)
        age = f"Max {_age(row)} µs" + (f" (réf. {_age(old)} µs)" if old else "")
        state = STATES[flow.state]
        first = (f"Nº {row.slot} · {state} · Gén. {row.generation} · {age} · Rejets {dropped}"
                 f" (occupé {busy}, remplacés {replaced}, pile UDP {blocked}) · Périmés {stale}.")
        protocol = ("sACN stable, envois espacés normaux." if flow.spec.protocol in SACN
                    else "Âge avant émission.")
        self._info(first + "\n" + f"Lots déposés {submitted}, pris {taken}. Passages ignorés toutes sorties {skipped}."
                   f" {protocol} Coupure par la liste du haut.", row.slot)
