"""Scoped MCP tools. All desk access happens in short turns on Tk's thread."""
from array import array
import hashlib
from functools import lru_cache
from itertools import count
import secrets
import struct
from time import monotonic

if __package__:
    from . import desk_view, dmx_wall, fixture_edit, fixture_library as lib, mcp_link, mcp_server
    from . import surface_preset_pools as banks, mcp_sequences as sequences, usb_link
else:
    import desk_view, dmx_wall, fixture_edit, fixture_library as lib, mcp_link, mcp_server
    import surface_preset_pools as banks
    import mcp_sequences as sequences
    import usb_link


READ, PATCH, LIVE = "read", "patch", "live"
READS = frozenset(("lanterne_status", "lanterne_library", "lanterne_fixtures",
                   "lanterne_presets", "lanterne_dmx", "lanterne_usb_output", *sequences.VERBS))
SCOPE = {READ: READS, PATCH: READS | {"lanterne_patch"},
         LIVE: READS | {"lanterne_patch", "lanterne_clear", "lanterne_intensity", "lanterne_color", "lanterne_preset",
                        "lanterne_group_intensity", "lanterne_group_color", "lanterne_store_palette",
                        "lanterne_store_group", "lanterne_group_preset", "lanterne_name_slot", "lanterne_store_dimmer",
                        "lanterne_store_cue", "lanterne_playback"}}
TAGS = count(1 << 58)
EXPIRY, PROOF, TIMEOUT = 600, 45, 8
MAX_BLOCKS = 64
UNKNOWN = "Résultat inconnu. Contrôle le spectacle sans répéter la commande."
STALE = "Contexte périmé. Relis lanterne_status avant toute nouvelle décision."
EXPIRED = "Délai de lecture dépassé. Relis le pupitre."
PARTIAL = "Lecture du patch incomplète ou incohérente. Relis le spectacle."
REVOKED = "Accès MCP désactivé sur le pupitre."


@lru_cache(maxsize=4096)
def model_key(mode):
    return hashlib.sha256("\0".join((*mode.fields, mode.token)).encode("utf-8")).hexdigest()


@lib.cached_catalog
def inventory():
    return {model_key(m): m for m in lib.library() if m.token}


def page(items, args, row):
    start = args.get("offset", 0)
    end = min(len(items), start + args.get("limit", 20))
    return {"total": len(items), "offset": start, "next": end if end < len(items) else None,
            "items": [row(m) for m in items[start:end]]}


def library(args):
    modes = lib.search(lib.library(), args["query"], available=True)
    return page(modes, args, lambda m: {"model": model_key(m), "manufacturer": m.manufacturer,
                        "name": m.model, "mode": m.mode, "channels": m.span, "source": m.source, "note": m.note})


def fixture(item):
    """Use recorded names only. Book.identities also contains local UI suggestions."""
    _, meta, _ = item.split("!")
    f = lib.sceneio.decode_entry(item)
    maker = model = ""
    if meta.startswith("L1~"):
        _, maker, model, _ = lib.sceneio.library_fields(meta)
    if any(len(s) > 256 or any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in s)
           for s in (f.name, f.mode)):
        raise ValueError
    layout = lib.profiles.parse(f.profile)
    emitters = lib.profiles.ADDITIVE.intersection(layout)
    color_mode = "rgb" if emitters == set("RGB") else "rgbw" if emitters == set("RGBW") else None
    return {"fid": f.ident, "universe": f.universe, "address": f.address,
            "end": f.address + lib.profiles.span(f.profile) - 1, "name": f.name,
            "manufacturer": maker, "fixture_type": model, "mode": f.mode,
            "has_dimmer": bool("DIM" in layout or emitters), "color_mode": color_mode}


class FixturePage:
    """Translate an ordinal offset to an exclusive SCENEGET cursor on a sparse patch."""
    def __init__(self, view, args, ids):
        self.total, self.revision = view.patch, view.revision
        self.offset = args.get("offset", 0)
        self.end = min(self.total, self.offset + args.get("limit", 20))
        self.ids = ids  # only the FID prefix is reusable, never the descriptions
        self.position = min(self.offset, len(ids))
        self.items = []
        self.blocks = 0

    @property
    def cursor(self):
        return self.ids[self.position-1] if self.position else 0

    def accept(self, message):
        if (not message.startswith("OK ") or len(message) > 65536
                or not message.isascii() or not message.isprintable()):
            raise ValueError
        words = message.split(" ")[3:]
        # Validate the entire block, including ordering, addresses, profiles and cursor.
        lib.patchbay.find_fixture(words, self.cursor + 1)
        after = self.position + len(words) - 2
        if (after <= self.position or after > self.total
                or (words[0] == "next=0") != (after == self.total)
                or words[-1] != f"revision={self.revision}"):
            raise ValueError
        rows = [fixture(item) for item in words[1:-1]]
        incoming = array("H", (row["fid"] for row in rows))
        known = self.ids[self.position:after]
        if known != incoming[:len(known)] or self.total-after > 65535-incoming[-1]:
            raise ValueError
        self.ids[self.position:after] = incoming
        self.items.extend(row for i, row in enumerate(rows, self.position) if self.offset <= i < self.end)
        self.position = after

    def result(self):
        if len(self.items) != max(0, self.end-self.offset):
            return None
        return {"revision": self.revision, "total": self.total, "offset": self.offset,
                "next": self.end if self.end < self.total else None, "items": self.items}


BANKS = {"attribute": "P", "color": "C", "palette": "G"}
BANK_LABELS = {k:v for v,k in BANKS.items()}


def preset_rows(message, tag, args, view):
    first, size = args["first"], args["count"]
    cells = banks.parse(message, tag, first, size, view.revision, view.selected, modes=True)
    rows = []
    for cell in cells.values():
        if cell.kind == "H":
            continue  # membership is a different gesture
        row = {"bank": BANK_LABELS[cell.kind], "slot": cell.slot, "name": cell.name,
               "family": banks.NAMES[cell.family], "compatible_selected": cell.compatible}
        if cell.phaser:
            steps, period, phase, spread, clock = cell.phaser
            row.update(attribute=cell.attr, relative=False,
                       phaser={"steps": steps, "period_ms": period, "phase_deg": phase,
                               "spread_deg": spread, "clock": clock})
        elif cell.kind == "P":
            row.update(attribute=cell.attr, relative=cell.relative, value_16bit=cell.level)
        else:
            row.update(color_16bit=dict(zip(cell.color_attrs, cell.color)),
                       color_mode=cell.color_mode.lower())
        rows.append(row)
    return {"revision":view.revision, "selected":view.selected, "first":first,
            "last":first+size-1, "items":rows}


def status_pair(args, visible):
    """Query any sequence without moving the two visible selectors."""
    return (args["sequence"], 0) if "sequence" in args else visible


def parse_status(message, tag, pair):
    body, sep, tail = message.rpartition(" transport=")
    if not sep or len(tail) > 41:
        raise ValueError
    a, b = tail.split(",")
    stamps = (desk_view.number(a), desk_view.number(b))
    view = desk_view.parse(body, tag, pair)
    if pair[0] == pair[1] and stamps[0] != stamps[1]:
        raise ValueError
    if any(t.state == "EMPTY" and n for t, n in zip(view.tracks, stamps)):
        raise ValueError
    return view, stamps


def status(view, stamps, targeted):
    tracks = [{"sequence": t.sid, "state": t.state, "cue": str(t.cue), "next": str(t.following),
               "transport_stamp": str(n), "priority": t.priority, "merge": t.mode,
               "fader_percent": round(t.fader*100/65535, 2)}
              for t, n in zip(view.tracks, stamps) if t.sid]
    data = {"target_track": tracks[0]} if targeted else {"displayed_tracks": tracks}
    return {"revision": view.revision, "fixtures": view.patch, "sequences": view.sequences,
            "selected": view.selected, "blind": view.blind, "page": view.page,
            "master_percent": round(view.master * 100 / 65535, 2),
            "show": view.main, "autosave": view.auto, "undo": view.undo, "redo": view.redo, **data}


def usb_state(s, requested):
    """Only a matching, armed, managed output can identify a frame."""
    if s.fault != "-":
        return "fault"
    if s.mode == "NONE":
        return "choose_port" if s.ports else "no_link"
    if not s.armed:
        return "disarmed"
    if s.mode == "IN":
        return "input"
    if requested != s.universe:
        return "other_universe"
    if not s.managed:
        return "unmanaged"
    if not s.sent:
        return "waiting"
    return "frame" if s.frame_request else "counters_only"


def usb_result(s, args, sample=None):
    # Do not return the device name, the port inventory or driver messages.
    # Age is relative to the completed write. Its original show revision is unknown.
    state = usb_state(s, args["universe"])
    source = values = frame_sent = frame_age_ms = None
    if sample is not None:
        if state != "frame":
            raise ValueError
        frame_sent, frame, frame_age_ms = sample
        source = "simulation" if s.simulated else "driver"
        start = args["address"]-1
        values = list(frame[start:start+args["count"]])
    elif state == "frame":
        raise ValueError
    return {"state": state, "mode": s.mode, "simulated": s.simulated, "armed": s.armed,
            "generation": str(s.generation), "status_revision": s.revision,
            "linked_universe": s.universe or None, "fault": None if s.fault == "-" else s.fault,
            "sent": s.sent, "dropped": s.dropped, "blocked": s.blocked,
            "universe": args["universe"], "address": args["address"], "count": args["count"],
            "source": source, "frame_sent": frame_sent, "frame_age_ms": frame_age_ms,
            "values": values, "physical_verified": False}


class Control:
    """One opt-in key per local desk. At most one tool has a pending engine request."""
    def __init__(self, desk, report, factory=mcp_link.Bridge):
        self.desk, self.report, self.factory = desk, report, factory
        self.bridge = self.process = self.timer = self.ticket = self.job = None
        self.mode, self.session = "", ""
        self.transport = {}
        self.tag = self.sent = self.expires = self.verified = self.observed = 0
        self.read_pair = self.proof_pair = self.page = None
        self.tap = self.monitor = self.snapshot = None
        self.index_revision, self.total, self.ids = -1, 0, array("H")
        self.writing = False

    def available(self):
        d = self.desk
        v = getattr(d, "surface", None)
        return (d.proc is self.process and self.process is not None and not d.closing
                and not d.lost and not (v and v.guard.active)
                and not getattr(getattr(d, "direct_load", None), "pending", False)
                and not getattr(d, "_reply_gap", None) and d.proc.poll() is None)

    def start(self, mode):
        if self.bridge or mode not in SCOPE:
            raise ValueError("Choisis un niveau pour une nouvelle liaison.")
        self.process = self.desk.proc
        if not self.available():
            raise ValueError("Le pupitre doit être connecté et déverrouillé.")
        self.bridge = self.factory()
        self.mode = mode
        self.expires = monotonic() + EXPIRY
        self.timer = self.desk.root.after(25, self.tick)

    def renew(self):
        """An explicit desk gesture, never an MCP tool or an automatic keepalive."""
        if not self.bridge:
            return
        available = self.available()
        now = monotonic()
        if not available or now >= self.expires:
            self.stop()
            return
        if self.ticket is not None:
            self.report("Commande en cours. Attends le résultat avant de prolonger l’accès.")
            return
        # Keep the local bridge and permissions, discard every previous write approval.
        self.session = ""
        self.transport.clear()
        self.proof_pair = None
        self.expires = now + EXPIRY
        self.report("Accès prolongé pour dix minutes. L’IA doit relire le statut avant de modifier le spectacle.")

    def stop(self, reason=REVOKED):
        active = self.bridge
        self.bridge = self.process = None
        self.session = self.mode = ""
        self.transport.clear()
        self.proof_pair = None
        self.index_revision, self.total, self.ids = -1, 0, array("H")
        self.expires = 0
        if self.timer is not None:
            self.desk.root.after_cancel(self.timer)
            self.timer = None
        if self.ticket:
            self.finish(reason=UNKNOWN if self.writing else reason)
        if active:
            active.close()
            self.report(reason)

    def authorized(self):
        return bool(self.bridge and self.available() and monotonic() < self.expires)

    def live_ticket(self):
        limit = desk_view.TTL if self.read_pair is not None else TIMEOUT
        return (self.authorized() and self.ticket is not None and self.ticket.alive()
                and self.sent <= monotonic() < self.sent + limit)

    def current(self, revision):
        v = getattr(self.desk, "surface", None)
        return (revision >= max(self.desk.readout.feed.floor, self.index_revision)
                and not (v and v.active and (v.process is not self.process
                         or v.data and v.data.revision > revision)))

    def valid_proof(self):
        return (self.proof_pair == self.desk.readout.pair() and self.current(self.observed)
                and self.verified <= monotonic() < self.verified + PROOF)

    def check_pending(self):
        if not self.live_ticket():
            self.finish(reason=UNKNOWN if self.writing else EXPIRED)
        elif (self.read_pair is not None and self.read_pair != self.desk.readout.pair()
              or self.job and not self.writing and not self.valid_proof()
              or self.page and not self.current(self.page.revision)
              or self.snapshot and not self.current(self.snapshot.revision)):
            self.finish(reason=STALE)
        return self.ticket is not None

    def tick(self):
        self.timer = None
        if not self.authorized():
            self.stop()
            return
        try:
            if self.session and not self.valid_proof():
                self.session = ""
            if self.ticket and self.check_pending() and self.tap is not None:
                self.read_dmx()
            if not self.ticket and (ticket := self.bridge.take()) is not None:
                self.begin(ticket)
        except (ValueError, RuntimeError, OSError, KeyError, TypeError, OverflowError):
            if self.ticket:
                self.finish(reason=UNKNOWN if self.writing else "Demande invalide ou contexte indisponible.")
        finally:
            if self.bridge:
                self.timer = self.desk.root.after(25, self.tick)

    def finish(self, answer=None, reason=""):
        ticket = self.ticket
        if not ticket:
            return
        if self.job:
            self.job.close()
        if self.tap is not None:
            self.tap.close()
        self.tap = self.monitor = self.snapshot = None
        self.ticket = self.job = self.read_pair = self.page = None
        self.writing = False
        self.tag = 0
        if reason:
            ticket.reject(reason)
        else:
            ticket.finish(answer)
        self.report(ticket.name + ("   ·   " + reason if reason else "   ·   OK"))

    def begin(self, ticket):
        self.ticket = ticket
        self.sent = monotonic()
        verb, args = ticket.name, ticket.arguments
        mcp_server.validate(verb, args)
        if verb not in SCOPE[self.mode] or not self.live_ticket():
            self.finish(reason="Action hors du niveau autorisé sur le pupitre.")
            return
        if verb == "lanterne_usb_output":
            self.poll_usb("STATUS")
            return
        if verb == "lanterne_dmx":
            self.start_dmx(args["universe"])
            return
        if verb in ("lanterne_status", "lanterne_fixtures", "lanterne_presets", *sequences.VERBS):
            self.read_pair = self.desk.readout.pair()
            self.tag = next(TAGS)
            a, b = self.read_pair
            extension = ""
            if verb == "lanterne_status":
                self.session = ""
                self.transport.clear()
                a, b = status_pair(args, self.read_pair)
                extension = " TRANSPORT"
            if not self.desk.poll_display(f"DESKVIEW {self.tag} {a} {b}{extension}"):
                self.finish(reason="Impossible de lire le pupitre.")
            return
        if verb == "lanterne_library":
            self.finish(library(args))
            return
        if verb not in READS:
            if (not self.session or args["session"] != self.session
                    or self.observed != args["revision"] or not self.valid_proof()):
                self.finish(reason=STALE)
                return
            # A GO does not increment the show revision. Never accept the same approval twice.
            self.session = ""
        if verb == "lanterne_patch":
            self.job = fixture_edit.PatchJob(self.desk, self.patch_changed, self.patched)
            self.job.read()
            return
        if verb in ("lanterne_group_intensity", "lanterne_group_color", "lanterne_store_group", "lanterne_group_preset"):
            ids = ",".join(map(str, args["members"]))
            if verb == "lanterne_store_group":
                gesture = f"NEWGROUP {args['group']} {ids}"
            elif verb == "lanterne_group_preset":
                gesture = f"GPRESET {BANKS[args['bank']]} {args['slot']} {args['group']} {ids}"
            elif verb == "lanterne_group_intensity":
                gesture = f"GINTENSITY {args['group']} {args['percent']} {ids}"
            else:
                gesture = (f"GCOLOR {args['group']} {args['red']} {args['green']} "
                           f"{args['blue']} {args['white']} {args['intensity']} {ids}")
        elif verb == "lanterne_intensity":
            gesture = f"INTENSITY {args['fid']} {args['percent']}"
        elif verb == "lanterne_color":
            # Never split a look across two requests or send text supplied by a client.
            gesture = (f"COLOR {args['fid']} {args['red']} {args['green']} "
                       f"{args['blue']} {args['white']} {args['intensity']}")
        elif verb == "lanterne_preset":
            gesture = f"PRESET {BANKS[args['bank']]} {args['slot']} {args['fid']}"
        elif verb == "lanterne_store_dimmer":
            gesture = f"NEWDIMMER {args['slot']} {args['percent']}"
        elif verb == "lanterne_name_slot":
            bank = "H" if args["bank"] == "group" else BANKS[args["bank"]]
            name = args["name"].encode("utf-8").hex().upper()
            gesture = f"NAMESLOT {bank} {args['slot']} {name}"
        elif verb == "lanterne_store_palette":
            gesture = f"NEWPALETTE {args['slot']} {args['red']} {args['green']} {args['blue']}"
            if "white" in args:
                gesture += f" {args['white']}"
        elif verb == "lanterne_store_cue":
            gesture = f"STORE {args['sequence']} {args['cue']} {args['fade_ms']} {args['delay_ms']}"
        elif verb == "lanterne_playback":
            sid = args["sequence"]
            stamp = self.transport.get(sid)
            if stamp is None:
                self.finish(reason="Piste absente du relevé. Vérifie la cible avec lanterne_status et son numéro de séquence.")
                return
            gesture = f"PLAYBACK {sid} {args['action'].upper()} {stamp}"
        elif verb == "lanterne_clear":
            gesture = "CLEAR"
        else:
            self.finish(reason="Commande indisponible.")
            return
        self.tag = next(TAGS)
        self.writing = True
        if not self.live_ticket() or self.desk.dispatch(
                f"AICONTROL {self.tag} {args['revision']} {gesture}") is False:
            self.finish(reason=UNKNOWN)

    def poll_usb(self, action):
        self.tag = next(TAGS)
        query = f"USBLINK {self.tag} {action}"
        if not usb_link.valid_read(query) or not self.desk.poll_display(query):
            self.finish(reason="Lecture USB indisponible. Vérifie le pupitre.")

    def receive_usb(self, message):
        hit = usb_link.HEADER.fullmatch(message)
        if not hit or hit[2] != str(self.tag):
            return False
        args = self.ticket.arguments
        s = self.snapshot
        try:
            if hit[1] != "OK":
                raise ValueError
            if s is None:
                s = usb_link.parse(hit[3])
                if not self.current(s.revision):
                    raise ValueError
                if usb_state(s, args["universe"]) == "frame":
                    self.snapshot = s
                    self.poll_usb(f"{s.frame_request} {s.generation} AGE")
                    return True
                data = usb_result(s, args)
            else:
                # usb_link.parse also checks device, generation, universe, counter,
                # packet length and framing. Do not join different show revisions.
                sample = usb_link.parse(hit[3], s, exact_revision=True, timed=True)
                data = usb_result(s, args, sample)
        except ValueError:
            self.finish(reason="Relevé USB incomplet ou modifié. Relis la liaison sur le pupitre.")
        else:
            self.finish(data)
        return True

    def start_dmx(self, universe):
        # A tap observes the next frame on the local monitor. It never changes
        # the selected universe or opens a network or physical device.
        self.monitor = self.desk.monitor
        try:
            self.tap = self.monitor.follow((universe,))
        except (ValueError, RuntimeError):
            self.finish(reason="Suivi DMX indisponible. Vérifie les vues ouvertes sur le pupitre.")

    def read_dmx(self):
        if self.monitor is not self.desk.monitor:
            self.finish(reason=STALE)
            return
        now = monotonic()
        sample = self.tap.read()
        if now - self.sent >= 1.5:
            self.finish(reason="Aucune trame DMX récente. Vérifie le patch et l’univers.")
        elif sample is not None:
            if not dmx_wall._valid(sample, 1, now):
                self.finish(reason="Trame DMX invalide.")
                return
            received, stamp, (frame,) = sample
            if received < self.sent or now-received >= dmx_wall.TIMEOUT:
                self.finish(reason="Trame DMX trop ancienne. Relis les valeurs.")
                return
            args = self.ticket.arguments
            offset, count = args["address"]-1, args["count"]
            self.finish({"source": "engine", "physical_verified": False,
                         "universe": args["universe"], "address": offset+1,
                         "values": list(frame[offset:offset+count]), "engine_ms": stamp,
                         "age_ms": int(1000*(now-received))})

    def read_fixtures(self):
        page = self.page
        if not self.check_pending():
            return
        if result := page.result():
            self.finish(result)
        elif page.blocks >= MAX_BLOCKS:
            self.finish(reason=f"Index du patch lu jusqu’à {page.position} sur {page.total}. "
                               "Redemande cette page de lanterne_fixtures pour continuer.")
        else:
            page.blocks += 1
            self.tag = next(lib.patch_bulk.TAGS)
            if not self.desk.poll_display(f"SCENEGET {self.tag} {page.cursor}"):
                self.finish(reason=PARTIAL)

    def patch_changed(self):
        job = self.job
        if not job or not self.ticket or job.pending:
            return
        if not self.check_pending():
            return
        if not job.valid():
            self.finish(reason=UNKNOWN if self.writing else STALE)
            return
        args = self.ticket.arguments
        # Never plan an insertion from a page, or from a premature end of scan.
        if (len(job.book.scan.fixtures) != self.total
                or any(a != b for a, b in zip(self.ids, job.book.scan.fixtures))):
            self.finish(reason=PARTIAL)
            return
        mode = inventory().get(args["model"])
        if not mode or args["revision"] != job.book.scan.revision:
            self.finish(reason=STALE if mode else "Modèle absent. Vérifie la clé dans lanterne_library.")
            return
        try:
            plan = lib.proposal(job.book.scan, mode, args["name"], str(args["quantity"]),
                                str(args["fid"]), str(args["address"]), args["universe"])
        except ValueError:
            self.finish(reason="Patch impossible. Vérifie les adresses, les FID, le nom et la quantité.")
            return
        if any(not 1 <= f.universe <= mcp_server.MAX_PATCH_UNIVERSE for f in plan.rows):
            self.finish(reason=f"Le lot dépasse l’univers {mcp_server.MAX_PATCH_UNIVERSE}. "
                               "Aucun projecteur ajouté.")
            return
        if not self.check_pending():
            return
        self.writing = True
        job.submit(plan)

    def updated(self, revision, **extra):
        d = self.desk
        d.readout.feed.observe_revision(self.process, revision, refresh=True)
        v = getattr(d, "surface", None)
        if v and v.active:
            v.refetch = True
            v.pending = None
            v.next_read = 0
            v.request()
        self.finish({"applied": True, "revision": revision, **extra})
        d.dispatch("STATUS")

    def patched(self, plan):
        self.updated(plan.revision + 1, fids=[f.ident for f in plan.rows],
                     addresses=[{"fid": f.ident, "universe": f.universe, "address": f.start,
                                 "end": f.end} for f in plan.rows])

    def receive(self, message):
        if not self.bridge:
            return False
        if message.startswith(("OK LOAD ", "OK RESTORE ", "OK RESUME ", "OK RECOVER ",
                               "OK STANDBY ", "OK FILEAPPLY ", "OK RELEASE ", "OK STOP ALL")):
            self.stop("Accès MCP fermé après changement de contexte.")
            return False
        if not self.ticket:
            return False
        if not self.check_pending():
            return False
        if self.job:
            if self.writing and self.job.pending:
                tag = self.job.pending[0]
                if message.startswith(f"ERR PATCHEDIT #{tag} "):
                    self.finish(reason="Patch refusé. Vérifie la révision, le patch et le désarmement USB.")
                    return False
                if message.startswith("ERR commande appliquée ") and f"[PATCHEDIT #{tag}]" in message:
                    self.finish(reason="Patch appliqué. Sauvegarde en défaut, ne répète pas la commande.")
                    return False
            return self.job.receive(message)
        if self.ticket.name == "lanterne_usb_output":
            return self.receive_usb(message)
        tag = self.tag
        if self.read_pair:
            if not message.startswith((f"OK DESKVIEW #{tag} ", f"ERR DESKVIEW #{tag} ")):
                return False
            try:
                if self.ticket.name == "lanterne_status":
                    pair = status_pair(self.ticket.arguments, self.read_pair)
                    view, stamps = parse_status(message, tag, pair)
                else:
                    view = desk_view.parse(message, tag, self.read_pair)
            except ValueError:
                self.finish(reason="Relevé invalide. Relis le pupitre.")
                return True
            if not self.current(view.revision):
                self.finish(reason=STALE)
                return True
            if view.revision != self.index_revision:
                self.index_revision, self.total, self.ids = view.revision, view.patch, array("H")
            elif self.total != view.patch:
                self.session = ""
                self.finish(reason=PARTIAL)
                return True
            if self.ticket.name in sequences.VERBS:
                self.read_pair = None
                self.snapshot = view
                self.tag = next(TAGS)
                query = sequences.query(self.ticket.name,self.tag,self.ticket.arguments)
                if not self.desk.poll_display(query):
                    kind = {"AIGROUPS": "groupe", "AIFIXTURE": "projecteur"}.get(query.split()[0], "séquence")
                    self.finish(reason=f"Lecture de {kind} indisponible.")
                return True
            if self.ticket.name == "lanterne_presets":
                self.read_pair = None
                self.snapshot = view
                self.tag = next(TAGS)
                args = self.ticket.arguments
                if not self.desk.poll_display(f"POOLVIEW {self.tag} {args['first']} {args['count']} MODES"):
                    self.finish(reason="Lecture des presets indisponible.")
                return True
            if self.ticket.name == "lanterne_fixtures":
                self.read_pair = None
                self.page = FixturePage(view, self.ticket.arguments, self.ids)
                self.read_fixtures()
                return True
            self.proof_pair = self.read_pair
            self.transport = {t.sid: n for t, n in zip(view.tracks, stamps)
                              if t.state != "EMPTY" and n < desk_view.MAX}
            self.session = secrets.token_hex(16)
            self.observed, self.verified = view.revision, monotonic()
            self.finish({**status(view, stamps, "sequence" in self.ticket.arguments),
                         "session": self.session, "access": self.mode,
                         "allowed_tools": sorted(SCOPE[self.mode]),
                         "valid_seconds": max(0, min(PROOF, int(self.expires - self.verified))),
                         "single_use": True})
            return True
        if self.snapshot and self.ticket.name in sequences.VERBS:
            verb = sequences.VERBS[self.ticket.name]
            if not message.startswith((f"OK {verb} #{tag} ", f"ERR {verb} #{tag} ")):
                return False
            try:
                data = sequences.parse(message,tag,self.ticket.name,self.ticket.arguments,self.snapshot.revision)
            except (ValueError, TypeError, IndexError, KeyError, OverflowError):
                self.session = ""
                kind = {"AIGROUPS": "groupe", "AIFIXTURE": "projecteur"}.get(verb, "séquence")
                self.finish(reason=f"Lecture de {kind} périmée ou incomplète. Vérifie le numéro et relis le pupitre.")
            else:
                self.finish(data)
            return True
        if self.snapshot:
            if not message.startswith((f"OK POOLVIEW #{tag} ", f"ERR POOLVIEW #{tag} ")):
                return False
            try:
                data = preset_rows(message,tag,self.ticket.arguments,self.snapshot)
            except (ValueError, IndexError, KeyError, OverflowError):
                self.session = ""
                self.finish(reason="Lecture des presets périmée ou incomplète. Relis le pupitre.")
            else:
                self.finish(data)
            return True
        if self.tap is not None:
            return False
        if self.page:
            if not message.startswith((f"OK SCENEGET #{tag} ", f"ERR SCENEGET #{tag} ")):
                return False
            try:
                self.page.accept(message)
            except (ValueError, KeyError, OverflowError, IndexError, struct.error):
                self.session = ""
                self.ids = array("H")
                self.finish(reason=PARTIAL)
            else:
                self.read_fixtures()
            return True
        if message.startswith(f"ERR AICONTROL #{tag} "):
            if self.ticket.name == "lanterne_playback" and message.startswith(
                    f"ERR AICONTROL #{tag} départ effectué, confirmation vidéo impossible"):
                self.finish(reason="GO déjà appliqué. Confirmation vidéo impossible. Ne répète pas le GO.")
            elif self.ticket.name == "lanterne_playback" and message.startswith(
                    f"ERR AICONTROL #{tag} lecture modifiée, relire lanterne_status"):
                self.finish(reason="Lecture modifiée. Geste refusé. Relis lanterne_status pour cette séquence.")
            elif self.ticket.name == "lanterne_store_group":
                self.finish(reason="Création refusée. Vérifie le numéro libre, les FID du patch et la révision.")
            elif self.ticket.name in ("lanterne_group_intensity", "lanterne_group_color", "lanterne_group_preset"):
                self.finish(reason="Geste de groupe refusé. Relis lanterne_groups et lanterne_status. "
                            "Vérifie les membres dans l’ordre et la compatibilité de chaque projecteur.")
            elif self.ticket.name == "lanterne_color":
                self.finish(reason="Couleur refusée. Relis le statut et color_mode. Sur RGB, white doit valoir zéro.")
            elif self.ticket.name == "lanterne_name_slot":
                self.finish(reason="Nom refusé. Vérifie la banque, la case sans nom, le direct et la révision.")
            elif self.ticket.name in ("lanterne_store_palette", "lanterne_store_dimmer"):
                self.finish(reason="Création refusée. Vérifie la case libre, le mode direct et la révision.")
            elif self.ticket.name == "lanterne_store_cue":
                self.finish(reason="Cue refusée. Vérifie la révision, les valeurs actives et la disponibilité de la case.")
            else:
                self.finish(reason="Geste refusé. Vérifie la cible et relis lanterne_status.")
            return False
        if message.startswith("ERR commande appliquée ") and f"[AICONTROL #{tag}]" in message:
            self.finish(reason="Geste appliqué. Sauvegarde en défaut, ne répète pas la commande.")
            return False
        if message.startswith(f"OK AICONTROL #{tag} "):
            rev = self.ticket.arguments["revision"] + int(self.ticket.name != "lanterne_playback")
            if message != f"OK AICONTROL #{tag} revision={rev}":
                self.finish(reason=UNKNOWN)
            elif self.ticket.name in ("lanterne_store_group", "lanterne_group_preset"):
                args = self.ticket.arguments
                fields = ("group", "members") if self.ticket.name == "lanterne_store_group" else (
                    "group", "members", "bank", "slot")
                self.updated(rev, **{key: args[key] for key in fields})
            elif self.ticket.name == "lanterne_name_slot":
                args = self.ticket.arguments
                self.updated(rev, bank=args["bank"], slot=args["slot"], name=args["name"])
            elif self.ticket.name == "lanterne_store_dimmer":
                self.updated(rev, bank="attribute", slot=self.ticket.arguments["slot"],
                             attribute="DIM", percent=self.ticket.arguments["percent"])
            elif self.ticket.name == "lanterne_store_palette":
                self.updated(rev, bank="palette", slot=self.ticket.arguments["slot"],
                             mode="rgbw" if "white" in self.ticket.arguments else "rgb")
            elif self.ticket.name == "lanterne_store_cue":
                self.updated(rev,sequence=self.ticket.arguments["sequence"],cue=self.ticket.arguments["cue"])
            else:
                self.updated(rev)
        return False
