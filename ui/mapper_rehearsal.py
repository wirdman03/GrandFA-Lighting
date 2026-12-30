"""Répétition vidéo locale. La seule interface au moteur est la liste de lectures ci-dessous."""
from collections import deque
from itertools import count
from typing import NamedTuple
import re
import time
import tkinter as tk
from tkinter import ttk

if __package__:
    from . import cues, mapper_bindings as maps, mapper_link as osc, mapper_midi as midi
    from .gridview import BG, INK, GOLD, LIVE, DIM, PANEL, edited, watch_write
else:
    import cues, mapper_bindings as maps, mapper_link as osc, mapper_midi as midi
    from gridview import BG, INK, GOLD, LIVE, DIM, PANEL, edited, watch_write

# Distinct des compteurs des éditeurs. Les réponses tardives restent privées.
TAGS = count(7_200_000_000_000_000_000)
PRIVATE = re.compile(r"^(OK|ERR) (SHEET|MAPVIEW|MCVIEW|BRIDGE STATUS|BRIDGE MAPPED|MIDI STATUS|MCLIVE(?: STATUS)?) #(72[0-9]{17})(?: |$)")
BOOKENDS = ("BRIDGE STATUS", "MIDI STATUS", "MCLIVE STATUS")
LIMIT = 4
TIMEOUT = 3.0
DETAIL_ROWS = 32
ALERT_KINDS = ("Toutes", "Écart admis", "Contrats OSC", "Cumuls", "Accès OSC",
               "Accès MIDI", "Répétitions", "Partages", "Absentes", "Sans liaison")


def route(desk, msg):
    hit = PRIVATE.match(msg)
    for name in ("mapper_rehearsal", "mapper_run"):
        panel = getattr(desk, name, None)
        if panel and (not hit or panel.scan and int(hit[3]) in panel.scan.pending):
            panel.receive(msg, hit)
    return bool(hit)


def _map_state(row, indices):
    if row.token == "-":
        return "sans contrat de cible"
    if indices is None:
        return "admission inconnue"
    return "admis" if row.index in indices else "non admis"


def _midi_state(address, row, outputs, plans):
    if outputs is None or plans is None:
        return "admission inconnue"
    link, plan = outputs.get(row.port), plans.get(row.port)
    if link is None:
        return "sortie absente"
    if link.state != "ON":
        return "sortie en défaut"
    if not plan:
        return "sortie non armée pour les cues"
    if address not in plan.addresses:
        return "non admis"
    if not plan.valid:
        return "plan périmé"
    if link.generation != plan.generation:
        raise ValueError("Génération MIDI incohérente.")
    return "admis"


class Use(NamedTuple):
    address: str
    label: str
    value: tuple
    state: str
    endpoint: str


class Overlap(NamedTuple):
    kind: str
    target: str
    uses: tuple[Use, ...]

    @property
    def addresses(self):
        return tuple(dict.fromkeys(item.address for item in self.uses))

    @property
    def sequences(self):
        return len({a.split(":")[0] for a in self.addresses})

    @property
    def different(self):
        return len({item.value for item in self.uses}) > 1

    @property
    def comparison(self):
        if self.different:
            if self.kind == "NOTE":
                return "Vélocités différentes"
            if len({item.value[0] for item in self.uses}) > 1:
                return "Types différents"
            return "Valeurs différentes"
        return {"Vidéo": "Même départ", "NOTE": "Même note", "PC": "Même programme"}.get(
            self.kind, "Même commande")

    @staticmethod
    def _pair(rows):
        """Trouver deux rangs de cues différentes en un seul parcours."""
        if not rows:
            return ()
        first = rows[0]
        other = next((pair for pair in rows if pair[1].address != first[1].address), None)
        if other:
            for pair in rows:
                reference = other if pair[1].address == first[1].address else first
                if pair[1].value != reference[1].value:
                    return tuple(sorted((reference, pair)))
        return ()

    def _assessment(self):
        admitted = [(i, row) for i, row in enumerate(self.uses, 1) if row.state == "admis"]
        unknown = sum(row.state == "admission inconnue" for row in self.uses)
        doubt = f"Admission inconnue pour {unknown} rang" + ("s" if unknown > 1 else "")
        pair = self._pair(admitted)
        if not admitted:
            return ("?", doubt, ()) if unknown else ("Aucun", "Aucun rang admis au relevé", ())
        if pair:
            label, detail = "Écart", "Écart entre rangs admis " + _references(pair)
        elif all(row.address == admitted[0][1].address for _, row in admitted):
            label, detail = "1 cue", f"Rangs admis sur une seule cue ({admitted[0][1].address})"
        else:
            label, detail = "Identiques", "Commandes admises identiques entre cues"
        if unknown:
            return label + " + ?", detail + " · " + doubt, pair
        return label, detail, pair

    def local(self):
        """Comparer les rangs admis de cues distinctes, sur toutes les pages."""
        return self._assessment()[:2]

    def _lines(self, start):
        heading = f"{self.kind}   {self.target}   ·   {self.comparison}"
        count = f"{len(self.addresses)} cues   ·   {self.sequences} séq.   ·   {len(self.uses)} rangs"
        lines = [heading, count]
        for number, item in enumerate(self.uses[start:start+DETAIL_ROWS], start+1):
            lines.append(f"{number}   {item.address}   {item.label}   ·   {item.state}   ·   {item.endpoint}")
        return lines

    def detail(self, start=0):
        return "\n".join([self.local()[1], *self._lines(start)])


def _references(pair):
    return " et ".join(f"nº {n} ({row.address})" for n, row in pair)


class _Link(NamedTuple):
    first: str
    stop: str
    rank: int
    row: bool = False


def _clusters(groups):
    # Une destination inconnue ne peut être rapprochée que d’une destination
    # unique. Appliquer cette règle séparément à la cue et au relevé entier.
    for (kind, target), endpoints in groups.items():
        if "" in endpoints and len(endpoints) == 2:
            unbound = endpoints.pop("")
            next(iter(endpoints.values())).extend(unbound)
        for uses in endpoints.values():
            if len(uses) > 1:
                yield kind, target, uses


def _repeated(kind, target, entries):
    # Les numéros sont les index programmés, même au-delà de la première
    # page MAP. Le LINK est unique et n’a pas de numéro de rang.
    entries.sort(key=lambda item: item[0])
    uses = tuple(use for _, use in entries)
    group = Overlap(kind, target, uses)
    family = "MAP" if kind in ("Vidéo", "OSC") else "MIDI"
    ranks = ", ".join(f"{family} {n}" if n else "LINK MM" for n, _ in entries)
    label = group.comparison
    if not group.different and uses[0].value[0] == "IMP":
        label = "Impulsions répétées"
    admitted = [use for use in uses if use.state == "admis"]
    unknown = sum(use.state == "admission inconnue" for use in uses)
    status = f"admis {len(admitted)}/{len(uses)}"
    if unknown:
        status = f"admission inconnue pour {unknown} rang" + ("s" if unknown > 1 else "")
        if unknown < len(uses):
            status = f"admis {len(admitted)} · " + status
    if group.different and len(admitted) > 1:
        status += (" · écart entre rangs admis" if len({u.value for u in admitted}) > 1
                   else " · rangs admis identiques")
    if family == "MAP":
        destinations = {u.endpoint for u in uses}
        status += " · " + (uses[0].endpoint if len(destinations) == 1 else "destination à vérifier")
    # Les lignes de la cue juste en dessous conservent les adresses complètes.
    short = target if len(target) <= 56 else target[:32] + "…" + target[-20:]
    return group.different, f"{kind} {short}   ·   {label}   ·   {ranks}   ·   {status}"


def repetition_label(count):
    return "1 cible répétée" if count == 1 else f"{count} cibles répétées"


def _mark_repeated(rows, repeated):
    for address, alerts in repeated.items():
        cols, detail, warning = rows[address]
        title = repetition_label(len(alerts))
        heading = f"Cue {address}   ·   {title}   ·   Ordre et réception inconnus."
        # Garder notamment les alertes de contrat prioritaires de Conduite.
        caption = f"{cols[3]} · {title}" if warning else title
        lines = [heading, *(line for _, line in alerts), "", detail]
        rows[address] = (*cols[:3], caption, *cols[4:]), "\n".join(lines), True
    return rows


def repetitions(address, video, snapshot, mc, *, indices=None, bridge=None, outputs=None, plans=None,
                _shared=None):
    """Rangs d’une seule cue déjà relue. Aucun état de contrôle n’est supposé connu."""
    linked = f"{bridge.ip}:{bridge.port}" if bridge and bridge.ip else ""
    local = {}

    def add(kind, target, value, label, state, endpoint, rank):
        use = Use(address, label, value, state, endpoint or "destination non établie")
        if _shared is not None:
            _shared.setdefault((kind, target), {}).setdefault(endpoint, []).append(use)
        local.setdefault((kind, target), {}).setdefault(endpoint, []).append((rank, use))

    if video is not None and video != "-":
        video = str(video)
        state = "admission inconnue" if not bridge else "admis" if bridge.linked else "non admis"
        add("Vidéo", f"nº {video}", ("I", video), f"LINK MM {video}", state, linked, 0)
    for row in snapshot.rows:
        endpoint = ""
        if row.token != "-":
            ip, port = maps._endpoint(row.token)
            endpoint = f"{ip}:{port}"
        state = _map_state(row, indices)
        # LINK and the OSC shortcut encode the same integer, without an offset.
        if row.path == maps.CUE:
            if row.kind != "I" or not 1 <= row.value <= 65536:
                raise ValueError("Numéro de départ OSC invalide.")
            add("Vidéo", f"nº {row.payload}", ("I", row.payload),
                f"MAP {row.index}   départ nº {row.payload}", state, endpoint, row.index)
        else:
            # Binding normalises scalar and vector payloads at wire precision.
            kind = "bool" if row.kind in ("T", "B") else row.kind
            text = repr(row.text) if row.kind == "S" else row.text
            add("OSC", row.path, (kind, row.kind, row.payload),
                f"MAP {row.index}   {row.kind} {text}".rstrip(), state, endpoint, row.index)
    for row in mc.rows:
        link = outputs.get(row.port) if outputs else None
        # MIDI STATUS guarantees a one-to-one mapping from logical ports to
        # output keys. Keep the physical driver key out of the report.
        endpoint = f"sortie {row.port} g{link.generation}" if link else f"sortie logique {row.port}"
        state = _midi_state(address, row, outputs, plans)
        target = f"S{row.port} · canal {row.channel} · nº {row.target}"
        label = f"MIDI {row.slot}   {row.kind} {row.target}"
        if row.kind == "NOTE":
            label += f"   vélocité {row.value} (ON + OFF)"
        elif row.kind == "CC":
            label += f"   valeur {row.value}"
        add(row.kind, target, (row.kind, row.value), label, state, endpoint, row.slot)

    alerts = [_repeated(*group) for group in _clusters(local)]
    return sorted(alerts, key=lambda alert: not alert[0])


def _targets(scan):
    """Une seule indexation des rangs. Aucune recherche par paires de cues."""
    bridge, outputs, plans = (scan.context[v] for v in BOOKENDS)
    groups, repeated = {}, {}
    for address in scan.addresses:
        sheet = scan.sheets[address]
        if not sheet:
            continue
        alerts = repetitions(address, sheet[4], scan.maps[address], scan.mc[address],
                             bridge=bridge, outputs=outputs, plans=plans,
                             indices=scan.indices[address], _shared=groups)
        if alerts:
            repeated[address] = alerts

    result = []
    for kind, target, uses in _clusters(groups):
        if len({item.address for item in uses}) > 1:
            uses.sort(key=lambda item: midi.location(item.address))
            result.append(Overlap(kind, target, tuple(uses)))
    # Prioritise distinct sequences and changing values, never infer playback order.
    return tuple(sorted(result, key=lambda g: (g.sequences == 1, not g.different))), repeated


def overlaps(scan):
    return _targets(scan)[0]


def summary(address, sheet, snapshot, mc, indices, bridge, outputs, plans, *, combined=False, reasons=None):
    warnings = []

    def alert(kind, label, reason=None):
        warnings.append(label)
        if reasons is not None:
            reasons.setdefault(kind, reason or label)

    if snapshot.identity != mc.identity or bool(sheet) != bool(mc.identity):
        raise ValueError("Identité de cue incohérente.")
    if not sheet:
        alert("Absentes", "Cue absente")
        cols = ("—", "—", "—", "Cue absente")
        return cols + (("—",) if combined else ()), "Adresse absente du spectacle.", True
    _, _, _, _, video, name = sheet
    linked = video != "-"
    launch = [r for r in snapshot.rows if r.path == maps.CUE]
    if (linked and launch) or len(launch) > 1:
        alert("Cumuls", "Départs OSC multiples")
    if mc.rows and (linked or launch):
        alert("Cumuls", "Départs à vérifier" if combined else "Double départ possible")
    elif mc.rows and snapshot.rows:
        alert("Cumuls", "OSC + MIDI à vérifier")
    if not (linked or snapshot.rows or mc.rows):
        alert("Sans liaison", "Sans liaison")
    lines = [f"{address}   {name}   ·   Identité {mc.identity}"]
    if bridge and (linked or snapshot.rows):
        endpoint = f"{bridge.ip}:{bridge.port}" if bridge.ip else "aucune destination"
        lines.append(f"OSC   {endpoint}   ·   {bridge.state}   ·   g{bridge.generation}")
    if linked:
        state = "inconnue" if bridge is None else "admise" if bridge.linked else "non admise"
        lines.append(f"LINK MM   {video}   ·   transmission OSC {state}")
        if state != "admise":
            alert("Accès OSC", "LINK " + state)
    last_start = str(video) if linked and bridge and bridge.linked else None
    first_map = None
    for row in snapshot.rows:
        state = _map_state(row, indices)
        if state == "admis" and row.path == maps.CUE and row.kind == "I":
            if row.payload == last_start:
                lines.append(f"MAP {row.index}   ·   ce pont regroupe le même départ nº {last_start} dans cette cue")
            last_start = row.payload
        text = repr(row.text) if row.kind == "S" else row.text
        lines.append(f"MAP {row.index}   {row.path}   ·   {row.kind} {text}   ·   {state}")
        if state != "admis" and first_map is None:
            first_map = f"MAP {row.index} · {state}"
    if first_map:
        alert("Accès OSC", "MAP à vérifier", first_map)
    enabled = 0
    first_blocked = None
    for row in mc.rows:
        link = outputs.get(row.port) if outputs is not None else None
        state = _midi_state(address, row, outputs, plans)
        enabled += state == "admis"
        if state != "admis" and first_blocked is None:
            first_blocked = f"MIDI {row.slot} · {state}"
        generation = f"g{link.generation}" if link else "g—"
        lines.append(f"MIDI {row.slot}   ·   sortie {row.port} {generation}   ·   {row.kind} canal "
                     f"{row.channel} nº {row.target}   ·   {row.wire}   ·   {state}")
    if first_blocked:
        alert("Accès MIDI", "MIDI à vérifier", first_blocked)
    lines.extend(warnings)
    if mc.rows and (linked or snapshot.rows):
        lines.append("Vérifier les affectations MIDI dans le projet vidéo. La destination effective est inconnue.")
    nmap = "?" if indices is None and snapshot.rows else len(indices or ())
    nmid = "?" if mc.rows and (outputs is None or plans is None) else enabled
    cols = (video, f"{nmap}/{len(snapshot.rows)}", f"{nmid}/{len(mc.rows)}",
            warnings[0] if warnings else "Admissions locales")
    if combined:
        possible = tuple(name for name, active in (
            ("LINK", linked and bridge and bridge.linked), ("MAP", indices), ("MIDI", enabled)) if active)
        if len(possible) > 1 and reasons is not None:
            reasons["Cumuls"] = "Envois multiples possibles"
        cols += (possible,)
    return cols, "\n".join(lines), bool(warnings)


class Scan:
    def __init__(self, text, floor):
        self.addresses = midi.selection(text.strip())
        if not self.addresses:
            raise ValueError("Indiquer des cues.")
        self.floor, self.revision = floor, None
        self.queue = deque()
        self.pending = {}
        self.pages = {a: [] for a in self.addresses}
        self.maps, self.mc, self.sheets, self.indices = {}, {}, {}, {}
        self.phase = self.last_tag = 0
        self.context = {}
        self.queue.extend((verb, "", 0) for verb in BOOKENDS)

    def check(self, rev, observer=None):
        if observer and rev > self.floor:
            observer(revision=rev)
        if rev < self.floor or self.revision not in (None, rev):
            raise ValueError("Révision différente. Relire le spectacle.")
        self.revision = rev

    def request(self):
        verb, address, pos = self.queue.popleft()
        tag = self.last_tag = next(TAGS)
        self.pending[tag] = verb, address, pos, time.monotonic()
        if verb == "MAPVIEW":
            return maps.mapview(address, pos, tag)
        if verb == "BRIDGE MAPPED":
            return maps.mapped(address, tag)
        if verb in ("SHEET", "MCVIEW"):
            return f"{verb} {address} {tag}"
        if verb == "MCLIVE STATUS":
            return f"{verb} {tag} PLANS"
        if verb in BOOKENDS:
            return f"{verb} {tag}"
        raise ValueError("Lecture inconnue.")

    def status(self, verb, payload, *, identified=True, observer=None):
        if verb == "BRIDGE STATUS":
            return osc.status(payload)._replace(sent=0, errors=0, dropped=0)
        if verb == "MIDI STATUS":
            return {l.source:l._replace(packets=0, size=0, dropped=0, errors=0)
                    for l in midi.parse_status(payload).links.values() if l.direction == "OUT"}
        # Un réarmement des mêmes cues sur la même sortie change le numéro
        # du plan sans changer la révision du spectacle ni la génération MIDI.
        state = midi.parse_live(payload, identified=identified)
        self.check(state.revision, observer)
        return {port: plan._replace(queued=0, rejected=0) for port, plan in state.plans.items()}

    def answer(self, msg, hit, observer=None):
        kind, actual, raw = hit.groups()
        tag = int(raw)
        if tag not in self.pending:
            return
        verb, address, pos, sent = self.pending.pop(tag)
        if actual != verb and not (kind == "ERR" and actual == "MCLIVE" and verb == "MCLIVE STATUS"):
            raise ValueError("Réponse d'une autre vue.")
        if not 0 <= time.monotonic()-sent < TIMEOUT:
            raise ValueError("Délai de lecture dépassé.")
        if kind == "ERR" and verb not in (*BOOKENDS, "BRIDGE MAPPED"):
            raise ValueError("Lecture refusée. Vérifier la sélection.")
        if verb in ("MCLIVE STATUS", "MCVIEW", "BRIDGE STATUS") and kind == "OK" and (
                len(msg) > midi.LIMIT or not msg.isascii() or not msg.isprintable()
                or "  " in msg or msg.endswith(" ")):
            raise ValueError("État de conduite illisible.")
        payload = msg[hit.end():].split()
        if verb in BOOKENDS:
            value = self.status(verb, payload, observer=observer) if kind == "OK" else None
            if observer and verb == "BRIDGE STATUS" and value:
                if payload[0] != f"generation={value.generation}":
                    raise ValueError("Génération de passerelle illisible.")
                observer(gateway=value)
            if self.phase == 2 and value != self.context[verb]:
                raise ValueError("Admissions modifiées. Relancer la lecture.")
            self.context[verb] = value
        elif verb == "SHEET":
            _, rev, sid, _, _, rows, _ = cues.tagged_sheet(msg)
            if sid != address:
                raise ValueError("Séquence incorrecte.")
            self.check(rev, observer)
            for a in self.addresses:
                seq, n = a.split(":")
                if seq == sid:
                    self.sheets[a] = rows.get(n)
        elif verb == "MCVIEW":
            cue = midi.parse_cue(payload,address)
            self.check(cue.revision, observer)
            if self.phase == 2 and cue != self.mc[address]:
                raise ValueError("Contenu MIDI modifié.")
            self.mc[address] = cue
        elif verb == "MAPVIEW":
            page = maps.read_page(msg,address,pos,tag)
            self.check(page.revision, observer)
            self.pages[address].append(page)
            if pos + maps.PAGE < page.total:
                self.queue.append(("MAPVIEW",address,pos+maps.PAGE))
            else:
                snapshot = maps.assemble(self.pages[address])
                self.maps[address] = snapshot
                bridge = self.context["BRIDGE STATUS"]
                if bridge and bridge.mapped and snapshot.rows:
                    self.queue.append(("BRIDGE MAPPED",address,0))
                else:
                    self.indices[address] = None if not bridge or bridge.mapped is None else frozenset()
        else:
            bridge = self.context["BRIDGE STATUS"]
            snapshot = self.maps[address]
            admitted = maps.admitted(msg,snapshot,bridge.generation,tag) if kind == "OK" else None
            if admitted and any(maps._endpoint(row.token) != (bridge.ip, bridge.port)
                                for row in snapshot.rows if row.index in admitted):
                raise ValueError("Destination des paramètres modifiée.")
            self.indices[address] = admitted
        if self.queue or self.pending:
            return
        self.phase += 1
        if self.phase == 1:
            self.queue.extend(("SHEET",sid,0) for sid in dict.fromkeys(a.split(":")[0] for a in self.addresses))
            for a in self.addresses:
                self.queue.extend((("MAPVIEW",a,0),("MCVIEW",a,0)))
        elif self.phase == 2:
            self.queue.extend((verb,"",0) for verb in BOOKENDS)
            # Dernière garde de révision même si la vue des plans est indisponible.
            self.queue.append(("MCVIEW",self.addresses[0],0))

    def observe(self, msg):
        # Les autres vues restent propriétaires de leurs réponses. Invalider,
        # sans rafraîchir ni adopter d'autre relevé, si elles signalent un écart.
        bridge = self.context.get("BRIDGE STATUS")
        if bridge and msg.startswith("OK BRIDGE MAPPED #"):
            fields = msg.split()
            address = fields[5][4:]
            if self.indices.get(address) is not None and self.maps[address].rows:
                current = maps.admitted(msg, self.maps[address], bridge.generation, int(fields[3][1:]))
                return current != self.indices[address]
        for verb in BOOKENDS:
            if verb in self.context and msg.startswith(f"OK {verb} #"):
                if verb == "MCLIVE STATUS" and len(msg) > midi.LIMIT:
                    return True
                fields = msg.split()
                if verb == "MCLIVE STATUS":
                    midi.counter(fields[3][1:], "Ticket")
                    expected = self.context[verb]
                    if expected is None or " ".join(fields) != msg:
                        return True
                    if fields[6:7] != ["plans=1"]:
                        # Une observation historique ne contrôle que les champs
                        # communs. Elle ne remplace jamais les numéros privés.
                        state = self.status(verb, fields[4:], identified=False)
                        return state != {port: plan._replace(serial=None) for port, plan in expected.items()}
                return self.status(verb, fields[4:]) != self.context[verb]
        return False

    def contradicts(self, other):
        # Les compteurs de trafic sont déjà neutralisés par status(). Une
        # lecture indisponible ne prouve ni un retrait ni une nouvelle admission.
        if self.revision != other.revision:
            return True
        for verb in BOOKENDS:
            a, b = self.context[verb], other.context[verb]
            if a is not None and b is not None and a != b:
                return True
        return any(ranks is not None and other.indices.get(cue) is not None
                   and ranks != other.indices[cue] for cue, ranks in self.indices.items())

    def report(self, *, combined=False):
        rows, _, repeated = self.analysis(combined=combined)
        return _mark_repeated(rows, repeated)

    def analysis(self, *, combined=False, reasons=None):
        bridge, outputs, plans = (self.context[v] for v in BOOKENDS)
        if bridge and bridge.mapped is not None and sum(map(bool, self.indices.values())) > bridge.mapped:
            raise ValueError("Trop de cues admises pour ce pont OSC.")
        for port, plan in (plans or {}).items():
            if not plan.valid:
                continue
            if outputs is not None and midi.output_for(port, outputs).generation != plan.generation:
                raise ValueError("Le plan et la sortie MIDI ne correspondent plus.")
            for address in plan.addresses:
                if address in self.mc:
                    self.mc[address].group(port)
        rows = {a: summary(a, self.sheets[a], self.maps[a], self.mc[a], self.indices[a],
                           bridge, outputs, plans, combined=combined,
                           reasons=reasons[a] if reasons is not None else None) for a in self.addresses}
        groups, repeated = _targets(self)
        return rows, groups, repeated


class Rehearsal:
    def __init__(self, desk, review=None):
        self.desk = desk
        self.review = review
        self.closed = False
        self.process = self.scan = self.timer = None
        self.rows = {}
        self.groups = ()
        self.by_cue = {}
        self.grouped = False
        self.current, self.offset = None, 0
        self.pin = None
        self._reset_links()
        self.floor = 0
        self.win = tk.Toplevel(review.win if review else desk.root,bg=BG,padx=12,pady=4)
        title = "Conduite · contrats OSC, départs et MIDI" if review else "Répétition à blanc"
        self.win.title("GrandFA   /   " + title)
        self.win.geometry("815x535")
        self.win.minsize(565,390)
        self.win.protocol("WM_DELETE_WINDOW",self.close)
        self.win.bind("<Destroy>",self.destroyed,add="+")
        banner = "Conduite OSC et MIDI" if review else title
        self.banner = tk.Label(self.win, bg=BG, fg=INK, anchor="w", justify="left", width=1,
                               text=banner + "    /    Aucun envoi vidéo ou MIDI",
                               font=("Helvetica", -16, "bold"), wraplength=533)
        self.banner.pack(fill="x")
        self.bar = bar = tk.Frame(self.win, bg=BG)
        bar.pack(fill="x", pady=2)
        bar.columnconfigure(1, weight=1)
        self.prompt = tk.Label(bar, bg=BG, fg=DIM, text="Cues")
        self.prompt.grid(row=0, column=0)
        self.text = tk.StringVar(self.win,review.addresses.get() if review else "1:1")
        if review:
            self.entry = ttk.Entry(bar, textvariable=self.text, state="readonly", width=6)
            self.win.bind("<Escape>", lambda _: self.close())
            self.win.bind("<Unmap>", self.hidden, add="+")
        else:
            self.entry = tk.Entry(bar, textvariable=self.text, bg=PANEL, fg=INK,
                                  insertbackground=INK, width=6)
        self.entry.grid(row=0, column=1, sticky="ew", padx=6)
        self.actions = tk.Frame(bar, bg=BG)
        self.actions.grid(row=0, column=2, sticky="e")
        self.button = ttk.Button(self.actions, text="Examiner", width=0, command=self.read)
        self.button.pack(side="left")
        ttk.Button(self.actions, text="Effacer", width=0, command=self.clear).pack(side="left")
        self.switch = ttk.Button(self.actions, width=0, command=self.toggle)
        self.switch.pack(side="left", padx=(5, 0))
        self.stacked = self.stacked_filters = False
        self._make_filters()
        self.actions.bind("<Configure>", self._fit_actions)
        self.info = tk.Label(self.win,bg=BG,fg=DIM,anchor="w",width=1,wraplength=533,justify="left")
        self.info.pack(fill="x")
        self.meta = tk.Label(self.win,bg=BG,fg=DIM,anchor="w",width=1,wraplength=533,justify="left")
        self.meta.pack(fill="x")
        table = tk.Frame(self.win,bg=BG)
        table.pack(fill="both",expand=True,pady=2)
        columns = ("cue","link","map","midi","result")
        style = ttk.Style(self.win)
        self.cell_font = style.lookup("Treeview", "font") or "TkDefaultFont"
        self.heading_font = style.lookup("Treeview.Heading", "font") or "TkHeadingFont"
        linespace = self.win.tk.call("font", "metrics", self.cell_font, "-linespace")
        style.configure("Rehearsal.Treeview", rowheight=int(linespace) + 4)
        self.view = ttk.Treeview(table,show="headings",selectmode="browse",height=1,
                                 style="Rehearsal.Treeview", columns=columns + (("active",) if review else ()))
        for key, title in zip(self.view["columns"], ("Cue", "LINK MM", "MAP", "MIDI", "Contrôle", "Envoi possible")):
            self.view.heading(key, text=title)
        self._fit_columns(self.view)
        self._make_alerts()
        self.shared = ttk.Treeview(table, show="headings", selectmode="browse", height=1,
                                   style="Rehearsal.Treeview",
                                   columns=("n", "kind", "admitted", "target", "count", "variation"))
        titles = ("Nº", "Type", "Rangs admis", "Cible", "Cues", "Programmation")
        for key, name in zip(self.shared["columns"], titles):
            self.shared.heading(key, text=name)
            self.shared.column(key, stretch=key in ("target", "variation"))
        self.scroll = ttk.Scrollbar(table,command=self.view.yview)
        self.across = ttk.Scrollbar(table, orient="horizontal", command=self.view.xview)
        self.view.configure(yscrollcommand=self.scroll.set, xscrollcommand=self.across.set)
        # Long OSC paths scroll inside the table. Reserve at least one full row
        # and both scrollbars at the minimum window size.
        table.configure(width=510, height=self.view.winfo_reqheight() + self.across.winfo_reqheight())
        table.pack_propagate(False)
        self.across.pack(side="bottom", fill="x")
        self.scroll.pack(side="right",fill="y")
        self.view.pack(fill="both",expand=True)
        for tree in (self.view, self.shared):
            tree.tag_configure("review", foreground="#9f4600", background="#fff0cc")
            tree.bind("<<TreeviewSelect>>",self.details)
        self.pager = tk.Frame(self.win, bg=BG)
        self.prev = ttk.Button(self.pager, text="Préc.", width=0, command=lambda:self.page(-1))
        self.prev.pack(side="left")
        self.span = tk.Label(self.pager, bg=BG, fg=INK)
        self.span.pack(side="left", fill="x", expand=True)
        self.next = ttk.Button(self.pager, text="Suiv.", width=0, command=lambda:self.page(1))
        self.next.pack(side="right")
        box = tk.Frame(self.win,bg=PANEL)
        box.pack(fill="both",expand=True)
        self.detail = tk.Text(box,bg=PANEL,fg=INK,wrap="char",height=2,width=30,padx=7,pady=6,state="disabled")
        scroll = ttk.Scrollbar(box,command=self.detail.yview)
        self.detail.configure(yscrollcommand=scroll.set)
        self.detail.tag_configure("jump", underline=True, foreground=GOLD)
        self.detail.tag_configure("picked", foreground=PANEL, background=GOLD)
        self.text_cursor = self.detail.cget("cursor")
        self.detail.tag_bind("jump", "<Enter>", lambda _: self.detail.configure(cursor="hand2"))
        self.detail.tag_bind("jump", "<Leave>", lambda _: self.detail.configure(cursor=self.text_cursor))
        self.detail.bind("<ButtonPress-1>", self.begin_link)
        self.detail.bind("<ButtonRelease-1>", self.end_link)
        self.detail.bind("<FocusOut>", self._cancel_jump)
        self.detail.bind("<Up>", lambda _: self.step_link(-1))
        self.detail.bind("<Down>", lambda _: self.step_link(1))
        self.detail.bind("<KeyPress-Return>", lambda _: self.begin_link())
        self.detail.bind("<KeyRelease-Return>", lambda _: self.end_link())
        for tree in (self.view, self.shared):
            tree.bind("<Return>", self.start_links)
        scroll.pack(side="right",fill="y")
        self.detail.pack(fill="both",expand=True)
        self.win.bind("<Configure>",self.resize,add="+")
        watch_write(self.win,self.text,lambda *_:self.clear())
        if review:
            self.clear("Examiner toutes les cues de la revue OSC, y compris celles masquées par un filtre.")
        else:
            self.clear()
        self.tick()

    def _make_alerts(self):
        self.alerts = {}
        self.alert_anchor = None
        self.alert_bar = bar = tk.Frame(self.win, bg=BG)
        bar.columnconfigure(1, weight=1)
        self.alert_tools = tools = tk.Frame(bar, bg=BG)
        self.alert_stacked = False
        self.alert_extent = 0
        tools.bind("<Configure>", self._fit_actions)
        tools.grid(row=0, column=0, sticky="nw")
        tk.Label(tools, text="Alertes", bg=BG, fg=DIM).pack(side="left")
        self.alert_kind = ttk.Combobox(tools, state="readonly", takefocus=True)
        measure = self.win.tk.call
        font = self.alert_kind["font"]
        width = max(int(measure("font", "measure", font, text)) for text in ALERT_KINDS)
        digit = max(1, int(measure("font", "measure", font, "0")))
        self.alert_kind.configure(width=max(12, (width+digit-1)//digit))
        self.alert_kind.pack(side="left", padx=5)
        self.alert_kind.bind("<<ComboboxSelected>>", self._change_kind)
        self.prev_alert = ttk.Button(tools, text="‹", width=2, command=lambda: self.step_alert(-1))
        self.prev_alert.pack(side="left")
        self.alert_position = tk.Label(tools, bg=BG, fg=INK, width=7)
        self.alert_position.pack(side="left")
        self.next_alert = ttk.Button(tools, text="›", width=2, command=lambda: self.step_alert(1))
        self.next_alert.pack(side="left")
        self.alert_reason = tk.Label(bar, bg=BG, anchor="w", justify="left", width=1, wraplength=533)
        self.alert_reason.grid(row=0, column=1, sticky="ew", padx=(6, 0))
        for widget in (self.view, self.prev_alert, self.next_alert, self.alert_kind):
            widget.bind("<Shift-Up>", lambda _: self.step_alert(-1))
            widget.bind("<Shift-Down>", lambda _: self.step_alert(1))

    def _change_kind(self, event=None):
        if not self.closed and not self.grouped and self.alerts and self.valid():
            if self.alert_kind.current() < 0:
                self.alert_kind.current(0)
            self.details()

    def _alert_status(self, cue):
        # Le parcours est filtré, jamais le tableau des cues. Les liens de
        # Cibles communes conservent toutes les adresses du relevé initial.
        self.alert_anchor = None
        if not self.alerts or self.grouped:
            self.alert_bar.pack_forget()
            for button in (self.prev_alert, self.next_alert):
                button.state(["disabled", "!pressed"])
            if not self.alerts:
                self.alert_kind.configure(values=())
                self.alert_kind.set("")
                self.alert_position.configure(text="")
                self.alert_reason.configure(text="")
            return
        if not self.alert_bar.winfo_manager():
            self.alert_bar.pack(fill="x", before=self.info, pady=2)
        kind = self.alert_kind.get()
        stops = [addr for addr, reasons in self.alerts.items() if kind in reasons]
        match = cue in stops
        position = stops.index(cue)+1 if match else "—"
        notes = self.alerts.get(cue, {})
        reason = notes.get(kind) if match else ("Sans alerte" if cue else "Sélectionner une cue")
        if notes and not match:
            reason = "Hors motif · " + notes["Toutes"]
        self.alert_position.configure(text=f"{position} / {len(stops)}")
        self.alert_reason.configure(text=reason, fg=GOLD if notes else DIM)
        self.alert_anchor = self.scan, cue, kind
        for button in (self.prev_alert, self.next_alert):
            button.state(["!disabled" if len(stops) > int(match) else "disabled", "!pressed"])

    def step_alert(self, step):
        if self.closed or self.grouped or not self.alerts or not self.valid():
            return "break"
        cue = next(iter(self.view.selection()), "")
        kind = self.alert_kind.get()
        if self.alert_anchor != (self.scan, cue, kind):
            self.details()
            return "break"
        addresses = tuple(self.rows)
        start = addresses.index(cue) if cue else (-1 if step > 0 else 0)
        for n in range(1, len(addresses)+1):
            address = addresses[(start + step*n) % len(addresses)]
            if address != cue and kind in self.alerts.get(address, ()):
                self.view.selection_set(address)
                self.view.focus(address)
                self.view.see(address)
                self.view.xview_moveto(0)
                self.details()
                break
        return "break"

    def _make_filters(self):
        self.available = self.visible = ()
        self.parked = self.filter_cue = None
        self.filters = bar = tk.Frame(self.win, bg=BG)
        bar.columnconfigure(1, weight=1)
        self.search_label = tk.Label(bar, bg=BG, fg=DIM, text="Cible")
        self.search_label.grid(row=0, column=0)
        self.term = tk.StringVar(self.win)
        self.search = tk.Entry(bar, textvariable=self.term, width=5, bg=PANEL, fg=INK,
                               insertbackground=INK, exportselection=False, validate="key",
                               validatecommand=(bar.register(lambda s: len(s) <= maps.catalog.MAX_PATH), "%P"))
        self.search.grid(row=0, column=1, sticky="ew", padx=6)
        watch_write(self.win, self.term, self._filter)
        self.options = tk.Frame(bar, bg=BG)
        self.options.grid(row=0, column=2, sticky="e")
        self.deltas, self.cross, self.here = (tk.BooleanVar(self.win) for _ in range(3))

        def option(title, variable):
            check = ttk.Checkbutton(self.options, text=title, variable=variable, command=self._filter, takefocus=True)
            check.pack(side="left", padx=(0, 4))
            return check

        self.only_changes = option("Écarts prog.", self.deltas)
        self.only_cross = option("Multi-séq.", self.cross)
        self.only_cue = option("Cette cue", self.here)
        self.all_button = ttk.Button(self.options, text="Tout", width=0, command=self.show_all)
        self.all_button.pack(side="left")
        self.options.bind("<Configure>", self._fit_actions)
        self.win.bind("<Control-f>", self._find)
        if self.win.tk.call("tk", "windowingsystem") == "aqua":
            self.win.bind("<Command-f>", self._find)
        self.search.bind("<Escape>", self.show_all)
        for key in ("<Return>", "<Down>"):
            self.search.bind(key, self._focus_result)

    def _find(self, event=None):
        if self.grouped and self.valid():
            self.search.focus_set()
            self.search.selection_range(0, "end")
            return "break"

    def _focus_result(self, event=None):
        if self.grouped and self.valid() and self.visible:
            # « /niveau » reste facile à atteindre même si « /niveau2 »
            # arrive en tête. Respecter la casse du chemin pour ce choix.
            query = self.term.get().strip()
            current = next(iter(self.shared.selection()), None)
            exact = current if current and self.groups[int(current)-1].target == query else next(
                (n for n in self.visible if self.groups[int(n)-1].target == query), None)
            self._select_target(exact or current or self.visible[0])
            self.details()
            self.shared.focus_set()
        return "break"

    def show_all(self, event=None):
        for var in (self.deltas, self.cross, self.here):
            var.set(False)
        self.term.set("")  # La trace met à jour le tableau une seule fois.
        return "break"

    def _select_target(self, number):
        if self.shared.selection() != (number,):
            self.shared.selection_set(number)
        self.shared.focus(number)
        self.shared.see(number)

    def _filter(self, *_, opening=None):
        if not self.grouped or not self.valid():
            return
        cue = next(iter(self.view.selection()), "")
        if cue != self.filter_cue:
            self.parked = None
            self.filter_cue = cue
            if opening is None:
                # Une sélection différée du tableau des cues remplace le
                # repère précédent, même si la cible reste dans le filtre.
                self.pin = self.current = None
                self.offset = 0
                opening = str(self.by_cue.get(cue, [1])[0])
        query = self.term.get().strip().casefold()
        different, cross, here = self.deltas.get(), self.cross.get(), self.here.get()
        ids = {str(i) for i in self.by_cue.get(cue, ())}
        shown = tuple(n for n, group in zip(self.available, self.groups)
                      if (not here or n in ids)
                      and (not different or group.different)
                      and (not cross or group.sequences > 1)
                      and (not query or query in group.target.casefold() or query in group.kind.casefold()))
        self.all_button.configure(state="normal" if self.term.get() or different or cross or here else "disabled")
        self.info.configure(text=f"Cibles {len(shown)} / {len(self.groups)}   ·   Cue {cue or '—'}   ·   "
                                 "Conflits potentiels   ·   Ordre de lecture et réception inconnus.", fg=GOLD)
        selected = next(iter(self.shared.selection()), None)
        # Tk conserve la sélection d’une ligne détachée. La retirer avant
        # de masquer évite deux sélections après le retour à la liste entière.
        if selected and selected not in shown:
            if opening is None:
                self.parked = ((selected, self.offset, self.pin) if selected == self.current
                               else (selected, None, None))
            self.shared.selection_remove(selected)
            self.shared.focus("")
            selected = None
        if shown != self.visible:
            self.shared.set_children("", *shown)
            self.visible = shown
        if self.parked and self.parked[0] in shown and (not selected or opening is not None):
            selected, offset, self.pin = self.parked
            if offset is not None:
                self.current, self.offset = selected, offset
        elif opening is not None and shown and not self.parked:
            selected = opening if opening in shown else next((n for n in shown if n in ids), shown[0])
        if selected:
            self.parked = None
            self._select_target(selected)
        self.details()

    def hidden(self, event):
        if event.widget is self.win and not self.closed and self.scan:
            self.clear("Relevé interrompu. Relancer la lecture.")

    def _fit_actions(self, event=None):
        if self.closed:
            return
        # Account for the widest current caption, including the full count.
        buttons = sum(w.winfo_reqwidth() for w in self.actions.winfo_children()) + 5
        needed = self.prompt.winfo_reqwidth() + self.entry.winfo_reqwidth() + 12 + buttons
        # Tk recalculates button widths at idle, including when the
        # report is hidden. Reserve room for four extra count digits.
        extra = int(self.win.tk.call("font", "measure", "TkDefaultFont", "0000"))
        stacked = needed + extra > self.win.winfo_width() - 24
        if stacked != self.stacked:
            self.stacked = stacked
            self.actions.grid_configure(row=int(stacked), column=0 if stacked else 2,
                                        columnspan=2 if stacked else 1)
        # Le filtre reste éditable même en grande police. La liste des
        # cues se modifie depuis « Retour aux cues » si les deux rangées
        # se superposeraient à la table. Garder le même widget et sa saisie.
        show_entry = not (self.grouped and stacked)
        if show_entry != bool(self.entry.winfo_manager()):
            for widget in (self.prompt, self.entry):
                if not show_entry:
                    widget.grid_remove()
                else:
                    widget.grid()
        if self.alerts and not self.grouped:
            # Réserver le plus long motif de la lecture, afin de ne pas
            # déplacer les boutons à mesure que l’on parcourt les alertes.
            available = self.win.winfo_width() - self.alert_tools.winfo_reqwidth() - 38
            stack = self.alert_tools.winfo_reqwidth() <= 1 or self.alert_extent > available
            if stack != self.alert_stacked:
                self.alert_stacked = stack
                self.alert_reason.grid_configure(row=int(stack), column=0 if stack else 1,
                                                 columnspan=2 if stack else 1, padx=0 if stack else (6, 0))
        if self.grouped:
            needed = (self.search_label.winfo_reqwidth() + self.search.winfo_reqwidth()
                      + 12 + self.options.winfo_reqwidth())
            stack = needed > self.win.winfo_width() - 24
            if stack != self.stacked_filters:
                self.stacked_filters = stack
                self.options.grid_configure(row=int(stack), column=0 if stack else 2,
                                            columnspan=2 if stack else 1)

    def resize(self, event):
        if event.widget is self.win:
            for label in (self.banner, self.info, self.meta):
                label.configure(wraplength=max(533, event.width-32))
            self._fit_actions()

    def _fit_columns(self, tree):
        # Measure the complete values once per report, before showing the table.
        keys = tree["columns"]
        cells = [set() for _ in keys]
        for item in tree.get_children():
            for values, text in zip(cells, tree.item(item, "values")):
                values.add(text)
        measure = self.win.tk.call
        for key, values in zip(keys, cells):
            header = tree.heading(key, "text")
            title = int(measure("font", "measure", self.heading_font, header)) + 24
            content = max((int(measure("font", "measure", self.cell_font, v)) for v in values), default=0)
            width = max(title, content + 16)
            tree.column(key, width=width, minwidth=width)
        tree.xview_moveto(0)

    def destroyed(self, event):
        if event.widget is self.win:
            if self.timer:
                self.win.after_cancel(self.timer)
            self.closed = True
            if self.review:
                if self.review.run is self:
                    self.review.run = None
                if getattr(self.desk, "mapper_run", None) is self:
                    self.desk.mapper_run = None
                self.review = None
            else:
                self.desk.mapper_rehearsal = None
            self.available = self.visible = ()
            self.parked = self.filter_cue = None
            self.scan = self.process = self.pin = None
            self._reset_links()
            self.rows.clear()
            self.alerts.clear()
            self.alert_anchor = None
            self.groups = ()
            self.by_cue.clear()

    def close(self):
        self.win.destroy()

    def _table(self, grouped):
        previous = self.shared if self.grouped else self.view
        current = self.shared if grouped else self.view
        if previous is not current:
            previous.configure(yscrollcommand="", xscrollcommand="")
            previous.pack_forget()
            self.scroll.configure(command=current.yview)
            self.across.configure(command=current.xview)
            current.configure(yscrollcommand=self.scroll.set, xscrollcommand=self.across.set)
            current.pack(fill="both",expand=True)
        self.grouped = grouped
        if grouped:
            self.filters.pack(fill="x", before=self.info, pady=2)
            self.meta.pack_forget()
        else:
            self.filters.pack_forget()
            if not self.meta.winfo_manager():
                self.meta.pack(fill="x", after=self.info)
        self.current, self.offset = None, 0
        total = len(self.groups) if self.rows else "—"
        text = "Retour aux cues" if grouped else f"Cibles communes · {total}"
        if not grouped and int(self.win.tk.call("font", "measure", "TkDefaultFont", "0000")) > 50:
            text = f"Partagées · {total}"
        self.switch.configure(text=text, state="normal" if self.groups else "disabled")
        self._fit_actions()

    def clear(self, reason="1 à 64 cues   ·   Exemple   1:1-8  2:3   ·   MAP et MIDI indiquent les rangs admis sur le total."):
        self.rows.clear()
        self.alerts.clear()
        self.groups = ()
        self.by_cue.clear()
        self.scan = self.pin = None
        self.button.configure(state="normal")
        self._table(False)
        self.show_all()
        self.parked = self.filter_cue = None
        self.view.delete(*self.view.get_children())
        self.shared.delete(*self.available)  # Les cibles masquées existent toujours dans Tk.
        self.available = self.visible = ()
        for tree in (self.view, self.shared):
            tree.xview_moveto(0)
        self.meta.configure(text="")
        self.info.configure(text=reason,fg=GOLD)
        self.details()

    def toggle(self):
        if not self.valid() or not self.groups:
            return
        if self.grouped and self.current and self.shared.selection() == (self.current,):
            self.parked = (self.current, self.offset, self.pin)
        self._table(not self.grouped)
        if self.grouped:
            if not self.available:
                for i, group in enumerate(self.groups, 1):
                    self.shared.insert("", "end", iid=str(i),
                                       values=(i, group.kind, group.local()[0], group.target,
                                               len(group.addresses), group.comparison),
                                       tags=("review",) if group.different else ())
                self._fit_columns(self.shared)
                self.available = self.visible = self.shared.get_children()
            selected = self.view.selection()
            first = self.by_cue.get(selected[0] if selected else "", [1])[0]
            if self.pin:
                number, rank = self.pin
                if selected == (self.groups[int(number)-1].uses[rank-1].address,):
                    first = number
                else:
                    self.pin = None
            self._filter(opening=str(first))
        else:
            self.info.configure(text=self.legend, fg=GOLD)
            self.details()

    def page(self, step):
        if self.valid() and self.grouped and self.current:
            self.offset += step * DETAIL_ROWS
            self.details()

    def _reset_links(self):
        self.links = []
        self.pressed = self.choice = self.link_state = None

    def _position(self):
        return (self.scan, self.grouped, self.current, self.offset, self.pin,
                self.view.selection(), self.shared.selection())

    def _can_jump(self):
        return (not self.closed and self.valid() and self.scan.phase == 3 and bool(self.links)
                and self.link_state == self._position())

    def _hit_link(self, event):
        # Text.index renvoie aussi le caractère le plus proche dans les marges.
        # Un appui dans le vide ne doit jamais sélectionner ce dernier rang.
        index = self.detail.index(f"@{event.x},{event.y}")
        if "jump" not in self.detail.tag_names(index):
            return None
        bounds = self.detail.bbox(index)
        if bounds:
            x, y, w, h = bounds
            if x <= event.x < x + w and y <= event.y < y + h:
                return next((link for link in self.links if self.detail.compare(link.first, "<=", index)
                             and self.detail.compare(index, "<", link.stop)), None)
        return None

    def _cancel_jump(self, event=None):
        self.pressed = None

    def begin_link(self, event=None):
        self.pressed = None
        if self._can_jump():
            link = self._hit_link(event) if event else self.choice
            if link:
                self.pressed = (link, event is None)
                return "break"

    def end_link(self, event=None):
        pressed, self.pressed = self.pressed, None
        if not pressed or self.closed:
            return
        link, keyboard = pressed
        if keyboard == (event is None) and self._can_jump():
            # Les objets sont reconstruits à chaque réaffichage. Même deux
            # relevés de numéro et contenu identiques restent indépendants.
            current = self.choice if keyboard else self._hit_link(event)
            if current is link:
                self._open_rank(link)
        return "break"

    def _open_rank(self, link):
        if not self._can_jump() or not any(link is token for token in self.links):
            return
        number = self.current if self.grouped else self.pin[0]
        address = self.groups[int(number)-1].uses[link.rank-1].address
        self.pin = (number, link.rank)
        self.parked = None
        self._table(False)
        self.info.configure(text=self.legend, fg=GOLD)
        self.view.selection_set(address)
        self.view.focus(address)
        self.view.see(address)
        self.view.xview_moveto(0)
        self.view.focus_set()
        self.details()

    def start_links(self, event=None):
        if self._can_jump():
            self.detail.focus_set()
            self.choice = None
            return self.step_link(1)

    def step_link(self, step):
        if self._can_jump():
            self._cancel_jump()
            index = self.links.index(self.choice) + step if self.choice else (0 if step > 0 else -1)
            self.choice = self.links[index % len(self.links)]
            self.detail.tag_remove("picked", "1.0", "end")
            self.detail.tag_add("picked", self.choice.first, self.choice.stop)
            self.detail.see(self.choice.first)
            return "break"

    def _guide(self, group, lines):
        _, note, pair = group._assessment()
        lines.append(note)
        if not pair and group.different:
            pair = group._pair(list(enumerate(group.uses, 1)))
            if pair:
                lines.append("Écart programmé entre rangs " + _references(pair))
        # Seule la légende générée ici possède des raccourcis. Aucun chemin
        # ni argument OSC, même s’il ressemble à une adresse, n’est interprété.
        for rank, use in pair:
            token = f"nº {rank} ({use.address})"
            x = lines[-1].index(token)
            self.links.append(_Link(f"{len(lines)}.{x}", f"{len(lines)}.{x+len(token)}", rank))

    def _target_text(self, group):
        lines = []
        self._guide(group, lines)
        heading, total, *rows = group._lines(self.offset)
        lines.extend((heading, total + "   ·   Choisir une adresse soulignée pour relire la cue"))
        for rank, text in enumerate(rows, self.offset + 1):
            lines.append(text)
            width = len(f"{rank}   {group.uses[rank-1].address}")
            self.links.append(_Link(f"{len(lines)}.0", f"{len(lines)}.{width}", rank, row=True))
        return "\n".join(lines)

    def _cue_text(self, cue):
        detail = self.rows[cue][1]
        if not self.pin:
            return detail
        number, rank = self.pin
        group = self.groups[int(number)-1]
        use = group.uses[rank-1]
        if use.address != cue:
            self.pin = None
            return detail
        lines = [f"Cible commune nº {number}   ·   rang {rank}   ·   Cue {cue}   ·   {group.comparison}"]
        self._guide(group, lines)
        lines.extend((f"{use.label}   ·   {use.state}   ·   {use.endpoint}",
                      f"{group.kind}   {group.target}", "", detail))
        return "\n".join(lines)

    def details(self, event=None):
        if self.closed:
            return
        if event and event.widget is not (self.shared if self.grouped else self.view):
            if self.grouped and next(iter(self.view.selection()), "") != self.filter_cue:
                self._filter()
            return
        if event and self.rows and not self.valid():
            return
        self._reset_links()
        text = ""
        count = 0
        cue = next(iter(self.view.selection()), "")
        self._alert_status(cue)
        if self.grouped:
            sel = self.shared.selection()
            if len(sel) == 1 and sel[0] in self.visible:
                self.parked = None
                group = self.groups[int(sel[0])-1]
                count = len(group.uses)
                if self.current != sel[0]:
                    self.current = sel[0]
                    if self.pin and self.pin[0] == self.current:
                        index = self.pin[1] - 1
                    else:
                        self.pin = None
                        index = next((n for n, use in enumerate(group.uses) if use.address == cue), 0)
                    self.offset = index // DETAIL_ROWS * DETAIL_ROWS
                last = (count-1) // DETAIL_ROWS * DETAIL_ROWS
                self.offset = max(0, min(last, self.offset))
                text = self._target_text(group)
            else:
                self.pin = self.current = None
                self.offset = 0
                if not self.visible:
                    text = "Aucune cible avec ces filtres. Choisir Tout pour retrouver la liste complète."
                elif self.parked:
                    text = "Cible masquée. Choisir une ligne ou appuyer sur Entrée dans la recherche."
        elif cue in self.rows:
            if cue != self.filter_cue:
                self.parked = None
            text = self._cue_text(cue)
        else:
            self.pin = None
        if count > DETAIL_ROWS:
            stop = min(count, self.offset+DETAIL_ROWS)
            self.span.configure(text=f"{self.offset+1} à {stop} / {count}")
            self.prev.configure(state="normal" if self.offset else "disabled")
            self.next.configure(state="normal" if stop < count else "disabled")
            if not self.pager.winfo_manager():
                self.pager.pack(fill="x", before=self.detail.master)
                self.detail.configure(height=1)
        elif self.pager.winfo_manager():
            self.pager.pack_forget()
            self.detail.configure(height=2)
        self.detail.configure(state="normal", cursor=self.text_cursor)
        self.detail.delete("1.0","end")
        self.detail.insert("end",text)
        if self.grouped and text and self.meta["text"]:
            # Préserver les indices des renvois vers les cues. Le relevé
            # reste consultable en fin de page quand les filtres sont ouverts.
            self.detail.insert("end", "\n\n" + self.meta["text"], "source")
            self.detail.tag_configure("source", foreground=DIM)
        self.detail.yview_moveto(0)
        self.detail.configure(state="disabled")
        if self.links:
            self.link_state = self._position()
            for link in self.links:
                self.detail.tag_add("jump", link.first, link.stop)
                if link.row and self.pin == (self.current, link.rank):
                    self.detail.tag_add("picked", link.first, link.stop)
                    self.detail.see(link.first)

    def display(self, scan):
        reasons = {a: {} for a in scan.addresses}
        rows, groups, repeated = scan.analysis(combined=self.review is not None, reasons=reasons)
        if self.review:
            rows = self.review.combined(scan, rows)
            for group in self.review.report.cues:
                for line in group.rows:
                    if line.issues:
                        notes = reasons[group.name]
                        if line.admitted:
                            notes.setdefault("Écart admis", f"MAP {line.binding.index} · écart admis")
                            notes["Contrats OSC"] = notes["Écart admis"]
                        else:
                            notes.setdefault("Contrats OSC", f"MAP {line.binding.index} · écart non admis")
        # Conserver la cause prioritaire avant l’ajout des répétitions
        # et des cibles partagées, sans analyser le texte du détail.
        for address, (cols, _, warning) in rows.items():
            if warning:
                reasons[address]["Toutes"] = cols[3]
            if address in repeated:
                reasons[address]["Répétitions"] = repetition_label(len(repeated[address]))
        self.rows = _mark_repeated(rows, repeated)
        self.groups = groups
        for i, group in enumerate(self.groups, 1):
            for address in group.addresses:
                self.by_cue.setdefault(address, []).append(i)
        self._table(False)
        bridge = scan.context["BRIDGE STATUS"]
        gen = str(bridge.generation) if bridge else "?"
        stamp = time.strftime("%H:%M:%S")
        session = getattr(self.process, "pid", "locale")
        large = int(self.win.tk.call("font", "measure", "TkDefaultFont", "0000")) > 50
        if large:
            source = f"{stamp} · Session {session} · R{scan.revision} · OSC g{gen}"
        else:
            source = f"Relevé local à {stamp}   ·   Session {session}   ·   Rév. {scan.revision}   ·   OSC g{gen}"
        self.meta.configure(text=source)
        warnings = 0
        for address, (cols, detail, warning) in self.rows.items():
            numbers = self.by_cue.get(address)
            if numbers:
                if not warning:
                    cols = (*cols[:3], "Cible partagée", *cols[4:])
                ids = ", ".join(map(str, numbers[:6])) + ("…" if len(numbers) > 6 else "")
                detail = f"Conflit potentiel   ·   Cibles communes nº {ids}   ·   Ordre inconnu.\n" + detail
                self.rows[address] = cols, detail, True
                warning = True
                reasons[address]["Partages"] = ("Cible partagée" if len(numbers) == 1
                                                 else f"{len(numbers)} cibles partagées")
            if warning:
                reasons[address].setdefault("Toutes", cols[3])
                self.alerts[address] = reasons[address]
            warnings += warning
            self.view.insert("","end",iid=address,values=(address,*cols),
                             tags=("review",) if warning else ())
        self._fit_columns(self.view)
        if self.alerts:
            kinds = tuple(k for k in ALERT_KINDS if any(k in row for row in self.alerts.values()))
            self.alert_kind.configure(values=kinds)
            self.alert_kind.current(0)
            labels = {label for notes in self.alerts.values() for label in notes.values()}
            labels.update("Hors motif · " + notes["Toutes"] for notes in self.alerts.values())
            labels.add("Sélectionner une cue")
            self.alert_extent = max(int(self.win.tk.call("font", "measure", "TkDefaultFont", label))
                                    for label in labels)
            self._fit_actions()
        self.legend = f"{len(self.rows)} cues   ·   {warnings} à vérifier   ·   MAP et MIDI admis / total"
        if self.review:
            self.legend += " · LINK ✓ admis, × bloqué · réception inconnue"
        if large and self.alerts:
            # Le détail de chaque cue précise les admissions. Conserver ici
            # le bilan et l’incertitude sans réduire la taille des caractères.
            suffix = "réception inconnue" if self.review else "admis / total"
            self.legend = f"{len(self.rows)} cues · {warnings} à vérifier · {suffix}"
        self.info.configure(text=self.legend,fg=GOLD if warnings else LIVE)
        self.view.selection_set(scan.addresses[0])
        self.view.focus(scan.addresses[0])
        self.details()
        self.button.configure(state="normal")
        self._compare_readings()

    def _compare_readings(self):
        other = getattr(self.desk, "mapper_rehearsal" if self.review else "mapper_run", None)
        if (not other or other.process is not self.process or not other.scan
                or other.scan.phase < 2 or not other.valid()):
            return
        # Les tickets des deux fenêtres restent ordonnés même si les réponses
        # se croisent. Seul un relevé complet peut retirer la vue antérieure.
        old, new = sorted((self, other), key=lambda p: (p.scan.revision, p.scan.last_tag))
        if new.rows and new.scan.contradicts(old.scan):
            old.clear("Un relevé plus récent contredit cette vue. Relire les cues.")

    def read(self):
        self.clear("Lecture locale…")
        if self.process is not getattr(self.desk,"proc",None):
            self.process = self.desk.proc
            self.floor = 0
        session = osc._session(self.desk)
        if session:
            self.floor = max(self.floor, session.revision)
        feed = self.desk.readout.feed
        if feed.process is self.process:
            self.floor = max(self.floor, feed.floor)
        try:
            self.scan = Scan(self.text.get(), self.floor)
            if self.review:
                expected = tuple(g.name for g in self.review.report.cues)
                if set(self.scan.addresses) != set(expected):
                    raise ValueError("Liste différente de la revue OSC.")
                self.scan.addresses = expected
                self.scan.floor = max(self.floor, self.review.report.revision)
                self.started = time.monotonic()
            self.button.configure(state="disabled")
            if self.valid():
                self.send()
        except ValueError as exc:
            self.clear(str(exc))

    def send(self):
        scan = self.scan
        while self.scan is scan and scan.queue and len(scan.pending)<LIMIT:
            if self.desk.dispatch(scan.request()) is False:
                if self.scan is scan:
                    self.clear("Lecture interrompue. Vérifier la liaison puis relire les cues.")
                return

    def valid(self):
        if not self.scan:
            return False
        proc = self.process
        if self.review:
            try:
                if self.review.closed or not self.review.report or proc is not self.review.process:
                    raise ValueError("Revue OSC interrompue ou remplacée.")
                self.review._guard()
                if self.scan.revision not in (None, self.review.report.revision):
                    raise ValueError("Révision différente de la revue OSC.")
                if self.scan.phase < 3 and not 0 <= time.monotonic()-self.started < 45:
                    raise ValueError("Délai de conduite dépassé.")
            except ValueError as exc:
                self.clear(str(exc))
                return False
        feed = self.desk.readout.feed
        if (not proc or proc is not getattr(self.desk,"proc",None) or self.desk.closing
                or getattr(self.desk, "lost", False) or proc.poll() is not None):
            self.clear("Session interrompue ou remplacée. Relire le spectacle.")
        elif feed.process is proc and self.scan.revision is not None and feed.floor > self.scan.revision:
            self.clear("Révision périmée. Relire le spectacle.")
        elif any(time.monotonic()-t >= TIMEOUT for *_,t in self.scan.pending.values()):
            self.clear("Délai de lecture dépassé.")
        return bool(self.scan)

    def _share(self, *, revision=None, gateway=None):
        """Seules les réponses privées attendues et vérifiées atteignent cette garde."""
        bridge = getattr(self.desk, "mapper_link", None)
        if gateway is not None:
            if bridge and bridge.current_session():
                bridge.observe_gateway(gateway)
            else:
                session = osc._session(self.desk)
                if not session or gateway.generation < session.gateway_floor:
                    raise ValueError("Génération de passerelle périmée.")
                session.gateway_floor = gateway.generation
            return
        self.observe_revision(revision)
        if bridge and bridge.current_session():
            bridge.observe_revision(revision)
        else:
            session = osc._session(self.desk)
            session.revision = max(session.revision, revision)

    def observe_revision(self, revision):
        if self.process is getattr(self.desk, "proc", None):
            self.floor = max(self.floor, revision)
            if self.scan:
                self.scan.floor = max(self.scan.floor, self.floor)
                if self.scan.revision is not None and self.scan.revision < self.floor:
                    self.clear("Révision périmée. Relire le spectacle.")

    def tick(self):
        self.valid()
        self.timer = self.win.after(125,self.tick)

    def receive(self, msg, hit):
        if not self.valid():
            return
        if not hit:
            if msg.startswith(("OK MAPSET ", "OK MAPDROP ", "OK MAPCHANGE ", "OK MAPRENAME ")):
                revision = maps.notified_revision(msg)
                if revision is not None and revision < self.scan.floor:
                    return
            bridge = self.scan.context.get("BRIDGE STATUS")
            if bridge and osc.previous_change(msg, bridge.generation):
                return
            try:
                if self.scan.observe(msg):
                    self.clear("Admissions modifiées. Relire les cues.")
                    return
            except (ValueError,IndexError,KeyError,TypeError,OverflowError):
                self.clear("État des admissions à vérifier.")
                return
            if msg.startswith(("OK STOP ALL","OK RELEASE","ERR commande appliquée","OK STANDBY ",
                               "OK MCLIVE ARM ","OK MCLIVE OFF ","OK MIDI OUTPUT ","OK MIDI OFF ")) or (
                msg.startswith("OK BRIDGE ") and not msg.startswith(("OK BRIDGE MAPPED ","OK BRIDGE STATUS "))) or (
                msg.startswith("OK ") and edited(msg[:160].split())):
                self.clear("Spectacle ou admissions modifiés. Relire les cues.")
            return
        try:
            scan = self.scan
            if scan.phase == 3:
                return
            # Seul le lecteur autonome observe le moteur indépendamment.
            # Conduite dépend d’une revue déjà validée et reste bornée à celle-ci.
            scan.answer(msg, hit, observer=None if self.review else self._share)
            if self.scan is not scan or not self.valid():
                return
            if scan.revision is not None:
                self.floor = max(self.floor, scan.revision)
            if scan.phase < 3:
                self.send()
                return
            self.display(scan)
        except (ValueError,IndexError,KeyError,TypeError,OverflowError):
            self.clear("Relevé incomplet, périmé ou incohérent. Relancer la lecture.")
