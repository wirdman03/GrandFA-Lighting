"""Sélection de plage. Toutes les lectures et les écritures sont identifiées séparément."""
from dataclasses import dataclass
from itertools import count
import queue
import re
import threading
import time

if __package__:
    from .gdtf_catalog import Store, Plan, PatchReader
    from .gdtf_compat import code as dmx_code, controller
    from .gridview import ATTRIBUTES, snapshot, number, edited, gdtf_reply
else:
    from gdtf_catalog import Store, Plan, PatchReader
    from gdtf_compat import code as dmx_code, controller
    from gridview import ATTRIBUTES, snapshot, number, edited, gdtf_reply

SCENES = count(1 << 62)
GRIDS = count(1 << 31)
LIMIT = 4096


def parse_grid(message,tag,revision):
    prefix = f"OK GRIDVIEW #{tag} "
    if not message.startswith(prefix):
        raise ValueError("Lecture de la sélection refusée.")
    grid = snapshot(message[len(prefix):].split(),0)
    if grid.revision != revision:
        raise ValueError("La sélection et le patch n’ont pas la même révision. Relire.")
    return grid


# Preserve the declared order of each wheel, including repeated slots. A bare
# 0..255 control gives us no named optical state or safe rotation stop.
OPTICS = {
    "GOBO": "Gobo 1", "GOBOROT": "Rotation gobo 1",
    "GOBO2": "Gobo 2", "GOBOROT2": "Rotation gobo 2",
    "PRISM": "Prisme", "PRISMROT": "Rotation prisme",
    "IRIS": "Iris", "FROST": "Frost", "FOCUS": "Focus", "ZOOM": "Zoom",
}


def optical_channels(fixture):
    """Independent channels with slot information or a table of ranges."""
    if fixture is None:
        return {}
    available = {ch.target: ch for ch in fixture.channels if ch.target in OPTICS and ch.report.ranges}
    return {attr: ch for attr in OPTICS if (ch := available.get(attr)) is not None
            and not fixture.read_only(attr) and ch.bits in (8, 16)
            and (len(ch.report.ranges) > 1 or ch.report.ranges[0].slot is not None)}


def optical_code(fixture, channel, index):
    """Only a local proposal. value_choice still checks every selected fixture."""
    if optical_channels(fixture).get(channel.target) is not channel:
        raise ValueError("Relire les plages de cette optique.")
    ranges = channel.report.ranges
    if type(index) is not int or not 0 <= index < len(ranges):
        raise ValueError("Choisir une plage de l’optique.")
    item = ranges[index]
    code = (item.first + item.last) // 2
    if item.condition or channel.locate(code) is not item:
        raise ValueError("Vérifier la fonction et son canal maître.")
    return code


def same_range(ch, other):
    """L’adresse et la géométrie varient entre cellules, la table des fonctions doit rester identique."""
    a,b = ch.report,other.report
    return (a.bits,a.attribute,a.target,a.initial,a.ranges,a.degrees) == (
        b.bits,b.attribute,b.target,b.initial,b.ranges,b.degrees)


def ids_text(ids):
    result = ", ".join(map(str,ids[:6]))
    if len(ids)>6:
        result += f"… ({len(ids)} ID)"
    return result


@dataclass(frozen=True)
class Choice:
    op: str
    ident: int
    revision: int
    question: str
    body: str = ""
    guard: str = ""
    binding: tuple = ()


def value_choice(catalog,scene,grid,ident,attr,code):
    ids = tuple(grid.points)
    if not ids:
        raise ValueError("Sélectionner les ID dans le programmeur ou utiliser le bouton Sélection.")
    if ident not in grid.points:
        raise ValueError("L’ID consulté doit faire partie de la sélection du programmeur.")
    if len(ids)>LIMIT:
        raise ValueError("Choisir au plus 4 096 ID.")
    rev = grid.revision
    fixture = catalog.lookup(scene,ident,revision=rev)
    ch = fixture.channel(attr)
    if fixture.read_only(attr):
        raise ValueError("Maître et canal conditionnel en lecture seule.")
    interval = ch.locate(code)
    # Compare each distinct channel only once, even on a wall of identical fixtures.
    tested = set()
    for i in ids:
        try:
            row = catalog.lookup(scene,i,revision=rev)
            target = row.channel(attr)
            if row.fingerprint != fixture.fingerprint:
                raise ValueError("les modes ne sont pas identiques.")
            if row.read_only(attr):
                raise ValueError("maître ou canal conditionnel en lecture seule.")
            key = id(target.report)
            if key not in tested:
                if not same_range(ch,target):
                    raise ValueError("les plages de cet attribut diffèrent.")
                tested.add(key)
        except ValueError as exc:
            raise ValueError(f"ID {i} · {exc}") from None
    name = interval.slot_name or interval.label or interval.function
    level = ch.level(code)
    context = "Aveugle" if grid.blind else "Direct"
    message = (f"{context} · {attr} {level} sur {ids_text(ids)} · code {code} "
               f"({name[:48]}). Remplacer la valeur absolue de la sélection ?")
    return Choice("SET",ident,rev,message,f"SET {attr} {level}","PROGEDIT")


def pair_master(fixture, channel):
    """Only one dependent per master. A change must not switch a third function."""
    if (fixture.cell is not None or fixture.dmx_break is not None) and not fixture.pair_block:
        raise ValueError("Conditions de matrice en lecture seule.")
    condition = channel.report.condition
    if not condition:
        if fixture.pair_block and fixture.read_only(channel.target):
            raise ValueError("Maître en lecture seule. Choisir le dépendant ou Canaux liés…")
        raise ValueError("Choisir un canal dépendant dans le catalogue.")
    targets = [c for c in fixture.channels if c.report.condition
               and c.report.condition.channel == condition.channel]
    if (fixture.pixel_kind or fixture.repeated_head) and not any(c is channel for c in targets):
        block = "au pixel" if fixture.pixel_kind else "à la tête"
        raise ValueError(f"Canal extérieur {block}. Paire en lecture seule.")
    if len(targets) != 1 or targets[0] != channel:
        raise ValueError("Maître partagé. Paire en lecture seule. Utiliser Canaux liés…")
    masters = [c for c in fixture.channels if c.report.node == condition.channel]
    if (len(masters) != 1 or masters[0].target == channel.target
            or masters[0].bits != condition.bits):
        raise ValueError("Maître absent ou ambigu. Relire le mode.")
    if masters[0].report.condition or any(
            c.report.condition and c.report.condition.channel == channel.report.node for c in fixture.channels):
        raise ValueError("Paire en cascade en lecture seule. Utiliser Canaux liés…")
    return masters[0]


def _same_local_profile(source, other):
    """Compare every local channel after the catalogue proved both roles."""
    if len(source.channels) != len(other.channels):
        return False
    if source.pixel_kind == "M3":
        # The catalogue has checked one uniform translation per departure.
        # Compare the unshifted template, not the already shifted patch slots.
        return all(a.report == b.report for a, b in zip(source.channels, other.channels))
    peers = {ch.target: ch for ch in other.channels}
    for channel in source.channels:
        peer = peers.get(channel.target)
        if peer is None or channel.offsets != peer.offsets:
            return False
        # V3 instantiates the reference at each block (Nord_Color1,
        # Sud_Color1). Keep the exact attribute/function suffix and all
        # ranges. Only the physical placement and block name may change.
        a, b = channel.report, peer.report
        if a is not b and a.instance(b.geometry, b.dmx_break, b.offsets) != b:
            return False
    return True


def check_linked_target(source, row, checked):
    """A whole mode can expose identical attribute names on unrelated blocks."""
    if row.fingerprint != source.fingerprint:
        raise ValueError("les modes ne sont pas identiques.")
    if row.pixel_kind != source.pixel_kind:
        raise ValueError("les pixels doivent être sélectionnés séparément des autres blocs.")
    if row.repeated_head != source.repeated_head:
        raise ValueError("sélectionner uniquement les ID de tête répétée.")
    if row.common_head != source.common_head:
        raise ValueError("sélectionner uniquement les ID de tête commune.")
    if source.repeated_head or source.pixel_kind:
        key = tuple((id(c.report), c.offsets) for c in row.channels)
        if key not in checked and not _same_local_profile(source, row):
            role = "pixels" if source.pixel_kind else "têtes"
            raise ValueError(f"les profils locaux des {role} diffèrent.")
        checked.add(key)


def linked_context(fixture, blind):
    context = "Aveugle" if blind else "Direct"
    if fixture.pixel_kind:
        return context + " · Pixels " + fixture.pixel_kind
    if fixture.common_head:
        return context + " · Têtes communes " + ("M2" if fixture.cell else "M5")
    if fixture.repeated_head:
        kind = "M2" if fixture.cell else "M5" if fixture.dmx_break.headed else "M4"
        return context + " · Têtes répétées " + kind
    return context


def pair_choice(catalog, scene, grid, ident, attr, code, master_code):
    """Prepare one dual absolute edit. Resolve every ID on a single revision."""
    ids = tuple(grid.points)
    if ident not in ids or len(ids) > LIMIT:
        raise ValueError("Sélectionner cet ID et jusqu’à 4 095 autres du même mode.")
    rev = grid.revision
    fixture = catalog.lookup(scene,ident,revision=rev)
    ch = fixture.channel(attr)
    master = pair_master(fixture,ch)
    interval = ch.locate(code,master_code)
    active = master.locate(master_code)
    checked = set()
    for i in ids:
        try:
            row = catalog.lookup(scene,i,revision=rev)
            check_linked_target(fixture, row, checked)
            target = row.channel(attr)
            peer = pair_master(row,target)
            if not (fixture.repeated_head or fixture.pixel_kind):
                key = id(target.report),id(peer.report)
                if key not in checked and (peer.target != master.target or not same_range(ch,target)
                                            or not same_range(master,peer)):
                    raise ValueError("la condition ou les plages diffèrent.")
                checked.add(key)
        except ValueError as exc:
            raise ValueError(f"ID {i} · {exc}") from None
    body = f"SETPAIR {master.target} {master.level(master_code)} {attr} {ch.level(code)}"
    context = linked_context(fixture, grid.blind)
    label = ""
    if master.report.ranges[0].function != master.report.ranges[-1].function:
        name = active.function
        label = f" ({name if len(name) <= 24 else name[:23]+'…'})"
    question = (f"{context} · {ids_text(ids)} · {master.target} DMX {master_code}{label} + "
                f"{attr} DMX {code} ({interval.function[:28]}). "
                "Remplacer les deux valeurs absolues avant corrections et mélange ?")
    return Choice("PAIR",ident,rev,question,body,"PROGEDIT",(fixture.fingerprint,ids))


def select_choice(catalog,scene,grid,ident):
    catalog.lookup(scene,ident,revision=grid.revision)
    mode = "aveugle" if grid.blind else "directe"
    return Choice("SELECT",ident,grid.revision,
                  f"Remplacer la sélection {mode} et sa grille par l’ID {ident} ?",
                  f"SELECT {ident}","GRIDEDIT")


def proposed_plan(store,scene,plan):
    if not isinstance(plan,Plan):
        raise ValueError("Ouvrir le fichier GDTF ou MVR pour proposer une association.")
    plan = plan.for_patch(scene)
    if any(i in store.catalog.index for i in plan.index):
        raise ValueError("ID déjà associé. Retirer l’ancienne fiche avant une nouvelle association.")
    if any(not e.matches(scene.device(e.anchor)) for e in plan.entries):
        raise ValueError("Le patch actuel ne correspond pas au fichier, aux ID ou aux adresses.")
    return plan


def attach_choice(store,scene,plan):
    plan = proposed_plan(store,scene,plan)
    ids = tuple(plan.index)
    blank = plan.simple and not scene.devices[ids[0]].name
    warning = " Mode absent du patch. Vérifier le fichier et les adresses." if blank else ""
    version = max(e.mode.version for e in (*store.catalog.entries, *plan.entries))
    if version >= 2:
        warning = f" Catalogue local v{version}, incompatible avec les anciens lecteurs."
    return Choice("LINK",ids[0],scene.revision,
                  f"Enregistrer localement les plages pour {ids_text(ids)} ?{warning} Aucun changement de niveau.")


def drop_choice(catalog,scene,ident):
    entry = catalog.index.get(ident)
    if not entry:
        raise ValueError("Aucune fiche associée à cette ligne.")
    return Choice("DROP",ident,scene.revision,
                  f"Retirer la fiche locale de {ids_text(tuple(entry.ids))}, cellules comprises ? Le patch reste inchangé.")


def _worker(out,action,args):
    # This function only holds data. Never collect a Tcl object on a background thread.
    try:
        if action == "READ":
            reader,directory = args
            scene = reader.finish()
            store = Store(directory)
            if store.error:
                raise ValueError(store.error)
            invalid = frozenset(store.catalog.invalid(scene,revision=scene.revision))
            value = scene,store,invalid
        else:
            store,scene,plan,choice = args
            if choice.revision != scene.revision:
                raise ValueError("Révision de la fiche périmée.")
            if action == "LINK":
                new = store.catalog.associate(proposed_plan(store,scene,plan),scene,
                                              revision=choice.revision,confirmed=True)
            elif action == "DROP":
                new = store.catalog.remove(choice.ident,confirmed=True)
            else:
                raise ValueError("Opération de catalogue inconnue.")
            store.save(new,confirmed=True)
            value = action
        out.put((True,value))
    except (ValueError, OSError, RuntimeError, TypeError, OverflowError) as exc:
        out.put((False,str(exc)[:200]))


def run(action,*args):
    out = queue.SimpleQueue()
    threading.Thread(target=_worker,args=(out,action,args),name="lanterne-plages",
                     daemon=action=="READ").start()
    return out

class Session:
    """Relevé complet de la scène, révision de grille et actions de l’outil."""
    def __init__(self,desk,show,say):
        self.desk, self.show, self.say = desk,show,say
        self.process, self.directory = desk.proc, desk.directory
        self.ready = self.closed = False
        self.store = self.scene = self.grid = self.plan = self.reader = None
        self.invalid = frozenset()
        self.pending = self.task = self.next_id = None
        self.deadline = self.floor = 0
        self.last_edit = None
        self.feedback = ""

    def connected(self):
        return (not self.closed and not self.desk.closing and self.process is self.desk.proc
                and self.directory == self.desk.directory
                and self.process is not None and self.process.poll() is None)

    def fail(self,message):
        self.ready = False
        self.pending = self.reader = self.grid = None
        if self.task and self.task[0]=="READ":
            self.task = None
        self.feedback = ""
        self.show()
        self.say(message,"error")

    def start(self,plan=None,pending=None):
        if self.closed or self.task or self.pending:
            return False
        if self.process is not self.desk.proc:
            self.process, self.directory = self.desk.proc, self.desk.directory
            self.floor, self.plan, self.feedback = 0, None, ""
        if not self.connected():
            self.fail("Liaison interrompue. Relire le patch après reconnexion.")
            return False
        if plan is not None:
            self.plan = plan
        self.ready = False
        self.scene = self.store = self.grid = None
        self.invalid = frozenset()
        if pending is not None:
            self.pending = ("PATCH",pending)
            self.deadline = time.monotonic()+15
            self.show()
            self.say("Attente de l’ajout du patch. Aucune association enregistrée.","warning")
        else:
            self.reader = PatchReader()
            self.read_page(0)
            self.show()
        return True

    def read_page(self,cursor):
        tag = next(SCENES)
        if tag>=1<<63:
            self.fail("Numéros épuisés. Rouvrir le pupitre.")
            return
        self.pending = ("SCENEGET",tag)
        self.deadline = time.monotonic()+5
        self.say(f"Lecture du patch · après l’ID {cursor}…" if cursor else "Lecture du patch…")
        self.desk.dispatch(f"SCENEGET {tag} {cursor}")

    def read_grid(self):
        tag = next(GRIDS)
        if tag>=1<<32:
            self.fail("Numéros épuisés. Rouvrir le pupitre.")
            return
        self.pending = ("GRIDVIEW",tag)
        self.deadline = time.monotonic()+5
        self.desk.dispatch(f"GRIDVIEW 0 {tag}")

    def apply(self,choice,*,deadline):
        if not self.connected() or not self.ready or self.pending or self.task:
            raise ValueError("Relire le patch et la sélection.")
        if self.scene.revision!=choice.revision or self.grid.revision!=choice.revision:
            raise ValueError("Révision du spectacle périmée. Relire.")
        self.store.check()
        # Reading the local catalog can outlast an otherwise valid confirmation.
        if time.monotonic() >= deadline:
            raise ValueError("Confirmation expirée pendant la relecture. Préparer à nouveau.")
        if not self.connected() or not self.ready or self.pending or self.task:
            raise ValueError("Session interrompue pendant la relecture. Relire le patch.")
        self.next_id = choice.ident
        self.ready = False
        if choice.op in ("LINK","DROP"):
            self.task = (choice.op,run(choice.op,self.store,self.scene,self.plan,choice))
            self.show()
            self.say("Enregistrement de la préférence locale…")
        else:
            self.last_edit = None
            self.pending = ("EDIT",choice)
            self.deadline = time.monotonic()+5
            self.show()
            self.say("Commande transmise. Attente de la réponse…")
            self.desk.dispatch(f"{choice.guard} {choice.revision} {choice.body}")

    def tick(self):
        if self.closed:
            return
        if not self.connected() and (self.ready or self.pending or self.task and self.task[0]=="READ"):
            self.plan = None
            self.fail("Session interrompue. Relire le patch et les associations.")
        if self.pending and time.monotonic()>=self.deadline:
            self.fail("Réponse absente. Vérifier l’état avant de recommencer. Aucun renvoi automatique.")
        if not self.task:
            return
        action,out = self.task
        try:
            success,value = out.get_nowait()
        except queue.Empty:
            return
        self.task = None
        if not success:
            self.fail(value)
            return
        if action=="READ":
            self.scene,self.store,self.invalid = value
            if self.scene.revision<self.floor:
                self.fail("Révision de scène dépassée. Relire.")
                return
            self.read_grid()
        else:
            if action=="LINK":
                self.plan = None
            if not self.connected():
                self.fail("Catalogue enregistré. Relire le nouveau spectacle avant toute intervention.")
                return
            self.feedback = "Association enregistrée." if action=="LINK" else "Association retirée."
            self.start()

    def receive(self,msg):
        owned = gdtf_reply(msg)
        if not self.connected():
            return owned
        if self.pending and time.monotonic()>=self.deadline:
            self.fail("Réponse tardive. Vérifier le patch et les niveaux.")
            return owned
        op,marker = self.pending or (None,None)
        if owned:
            if not op or op not in ("SCENEGET","GRIDVIEW") or msg.split(" ",3)[1:3]!=[op,f"#{marker}"]:
                return True
            self.pending = None
            try:
                if op=="SCENEGET":
                    after = self.reader.page(msg,marker)
                    if after:
                        self.read_page(after)
                    else:
                        self.task = ("READ",run("READ",self.reader,self.directory))
                        self.reader = None
                        self.say("Contrôle des modes et des adresses…")
                else:
                    self.grid = parse_grid(msg,marker,self.scene.revision)
                    if self.grid.revision<self.floor:
                        raise ValueError("Lecture périmée. Relire la sélection.")
                    self.floor = self.grid.revision
                    self.ready = True
                    self.show()
                    if self.feedback:
                        self.say(self.feedback,"ok")
                        self.feedback = ""
            except (ValueError,RuntimeError) as exc:
                self.fail(str(exc))
            return True
        if op=="PATCH":
            if msg.startswith("OK PATCHSET "):
                tag = re.search(r"\bSCENEPART #([0-9]+)\b",msg)
                qty = re.search(r"\bcount=([0-9]{1,5})\b",msg)
                if ((marker==0 and not tag or marker and tag and tag[1]==str(marker))
                        and qty and int(qty[1])==len(self.plan.index)):
                    self.pending = None
                    self.start()
                else:
                    self.fail("Un autre ajout de patch est intervenu. Relire les adresses.")
            elif msg.startswith(("ERR PATCHSET","ERR SCENEPART","ERR lot refusé","ERR commande appliquée",
                                 "OK SCENECANCEL","OK RELEASE","OK STOP ALL")):
                self.fail("Ajout non confirmé. Relire le patch avant toute association.")
            elif marker and msg.startswith(f"OK SCENEPART #{marker} "):
                self.deadline = time.monotonic()+15
            return False
        if op=="EDIT":
            if msg=="OK "+marker.body:
                self.pending = None
                self.last_edit = marker
                self.floor = marker.revision+1
                self.feedback = ("Sélection modifiée." if marker.op=="SELECT" else
                                 "Canaux liés saisis. Vérifier le mélange sur la capture." if marker.op in ("LINKED", "BLOCKS") else
                                 "Deux valeurs saisies. Vérifier le mélange sur la capture." if marker.op=="PAIR" else
                                 "Valeur saisie. La capture indique le mélange effectif.")
                self.start()
                return False
            if msg.startswith("ERR "+marker.guard):
                self.fail("Édition refusée. Relire la sélection et le patch.")
                return False
        if msg.startswith("OK page="):
            result = re.search(r"\brevision=([0-9]{1,20})\b",msg)
            if result:
                rev = int(result[1])
                self.floor = max(self.floor,rev)
                if self.ready and rev!=self.grid.revision:
                    self.fail("Le spectacle a changé. Relire avant de programmer.")
        elif (self.ready or self.pending or self.task and self.task[0]=="READ") and (
                edited(msg.split()) or msg.startswith("ERR commande appliquée")
                or msg in ("OK STOP ALL","OK RELEASE")):
            self.fail("Spectacle ou sélection modifiés. Relire les niveaux avant de continuer.")
        return False

    def close(self):
        self.closed,self.ready = True,False
        # Bound callbacks retain the picker and its Tk variables through
        # this session. Release them here on the Tk thread, before any
        # catalogue reader can trigger cyclic garbage collection.
        self.show = self.say = None
        self.task = self.pending = self.reader = self.grid = self.scene = self.plan = self.store = None


@dataclass(frozen=True)
class LevelRow:
    ident: int
    width: str
    codes: tuple
    labels: tuple
    state: str
    detail: str
    master: str = ""
    master_codes: tuple = ()
    linked: tuple = ()


def _linked_changes(fixture, channel, source, codes):
    """Only the controller determines a linked function. Do not infer a wheel position."""
    if codes[0] == codes[1]:
        return ()
    changed = []
    for other in fixture.channels:
        c = other.report.condition
        if not c or other.target == channel.target or c.channel != source.report.node:
            continue
        # Each validated branch starts at zero and spans the full dependent range.
        # Read only its function, never the slot found at this arbitrary code.
        a, b = (other.locate(0, n) for n in codes)
        if a.condition != b.condition:
            changed.append((other.target, a.function, b.function))
    return tuple(changed)


def _level_state(parts, codes, master_codes, linked):
    if parts[0].condition != parts[1].condition:
        return "Autre branche"
    if parts[0] != parts[1]:
        return "Plage + branche" if linked else "Autre plage"
    if linked:
        return "Branche liée"
    if codes[0] != codes[1]:
        return "Même plage"
    if not master_codes:
        return "Même code"
    return "Même paire" if master_codes[0] == master_codes[1] else "Maître modifié"


def _level_row(fixture, ch, a, b, master):
    codes = tuple(dmx_code(ch, n) for n in (a, b))
    control = controller(fixture, ch)
    name = control.target if control else ""
    master_codes = ()
    addresses = " + ".join(map(str, ch.addresses))
    header = f"{fixture.mode} · {fixture.fingerprint[:12]} · U{fixture.universe} · {ch.target} {addresses}"
    if control:
        addr = " + ".join(map(str, control.addresses))
        header += f" · Maître {name} {control.bits} bits · {addr}"
        if control.report.condition:
            header += f" · Fonction du maître inconnue sans {control.report.condition.channel}"
        if not master or master[0] != name:
            detail = (f"Maître {name} requis pour A et B · {ch.report.condition.channel}"
                      f"\n{header}\nAucune fonction déduite des seuls codes de {ch.target}.")
            return LevelRow(fixture.ident, str(ch.bits), codes, ("—", "—"), "Conditionnel", detail, name)
        master_codes = tuple(dmx_code(control, n) for n in master[1:])
    parts = tuple(ch.locate(code, value) for code, value in zip(codes, master_codes or (None, None)))
    labels = tuple(p.slot_name or p.label or p.function for p in parts)
    if control:
        labels = tuple(f"{p.function} · {label}" if p.function != label else label
                       for p, label in zip(parts, labels))
    others = _linked_changes(fixture, ch, control or ch, master_codes or codes)
    if control:
        # An intermediate channel may switch a downstream branch independently.
        others += _linked_changes(fixture, ch, ch, codes)
    linked = tuple(item[0] for item in others)
    if linked:
        header = f"Changement de branche sur {', '.join(linked)} · {header}"
    state = _level_state(parts, codes, master_codes, linked)
    lines = [header]
    for i, part in enumerate(parts):
        slot = (f"{part.wheel} · position {part.slot} {part.slot_name}" if part.slot is not None
                else f"{part.wheel} · position inconnue" if part.wheel else "sans roue renseignée")
        cond = part.condition
        branch = f"{name} {master_codes[i]} ({cond.first}–{cond.last}) · " if cond else ""
        suffix = f" · {cond.reference}" if cond else ""
        if others:
            suffix += " · " + ", ".join(f"{item[0]} {item[i+1]}" for item in others)
        lines.append(f"{'AB'[i]} · {branch}{ch.target} {codes[i]} ({part.first}–{part.last}) · "
                     f"{part.function} · {part.label or '—'} · {slot}{suffix}")
    return LevelRow(fixture.ident, str(ch.bits), codes, labels, state, "\n".join(lines), name, master_codes, linked)


def level_page(catalog, scene, grid, attr, a, b, start=0, *, master=None):
    """Niveaux absolus hypothétiques. Maître facultatif sous forme (attribut, A, B)."""
    if scene.revision != grid.revision:
        raise ValueError("La sélection et le patch n’ont pas la même révision.")
    if not 1 <= len(grid.points) <= LIMIT:
        raise ValueError("Sélectionner de 1 à 4 096 ID.")
    if type(start) is not int or not 0 <= start < len(grid.points) or start % 64:
        raise ValueError("Page de sélection absente.")
    if any(type(v) is not int or not 0 <= v <= 65535 for v in (a, b)):
        raise ValueError("Deux niveaux absolus entre 0 et 65 535 attendus.")
    if master is not None:
        if (type(master) is not tuple or len(master) != 3 or master[0] not in ATTRIBUTES
                or any(type(v) is not int or not 0 <= v <= 65535 for v in master[1:])):
            raise ValueError("Choisir le maître et ses deux niveaux absolus entre 0 et 65 535.")
        if master[0] == attr:
            raise ValueError("Le maître doit être différent du canal comparé.")
    result = []
    for ident in tuple(grid.points)[start:start+64]:
        try:
            fixture = catalog.lookup(scene, ident, revision=grid.revision)
            result.append(_level_row(fixture, fixture.channel(attr), a, b, master))
        except ValueError as exc:
            result.append(LevelRow(ident, "—", ("—", "—"), ("—", "—"), "Inconnu", str(exc)))
    return tuple(result)
