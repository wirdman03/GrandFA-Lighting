"""Propositions de recettes hors ligne. Seules les lectures locales alimentent le lot."""
from base64 import urlsafe_b64decode
from dataclasses import dataclass
from hashlib import sha256
from itertools import count
from math import gcd
import json
import re

if __package__:
    from . import surface_cue_number as cue_number
    from .extensions import read_document, write_new
    from .gdtf_catalog import PatchReader
    from .recipes import PAGE, recipes, _counts
else:
    import surface_cue_number as cue_number
    from extensions import read_document, write_new
    from gdtf_catalog import PatchReader
    from recipes import PAGE, recipes, _counts


FORMAT = "lanterne-recettes"
MAX_BYTES = 32 * 1024
MAX_ROWS = 8192
MAX_PATTERNS = 128
PATCH_PAGES = 128
PATCH_BYTES = 4 * 1024 * 1024
# Below bulk patch (2**60), grid (2**61) and catalogue (2**62).
SCENES = count(1 << 59)
COUNTERS = ("lines", "before", "after", "added", "updated", "dropped", "manual", "collisions")


def scene_reply(msg):
    match = re.match(r"^(?:OK|ERR) SCENEGET #([0-9]{18,19})(?=\s|$)", msg)
    return bool(match and 1 << 59 <= int(match[1]) < 1 << 60)


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Champ répété dans la proposition.")
    return obj


def _bad(_):
    raise ValueError("Valeur JSON hors format.")


def _integer(n, maximum, low=1):
    if type(n) is not int or not low <= n <= maximum:
        raise ValueError("Numéro ou compteur de proposition incorrect.")
    return n


def _shape(obj, keys):
    if type(obj) is not dict or obj.keys() != set(keys):
        raise ValueError("Champs de proposition inconnus ou manquants.")


def _digest(value):
    if type(value) is not str or not re.fullmatch("[0-9a-f]{64}", value):
        raise ValueError("Empreinte de proposition invalide.")


MAX_MS = 3_600_000


@dataclass(frozen=True)
class Transition:
    """Simulated GO in one sequence. No transport controls or command text."""

    cue: str
    universe: int
    source: str | None
    hold: int
    step: int

    def __post_init__(self):
        cue_number.parse_wire(self.cue)
        _integer(self.universe, 32768)
        _integer(self.hold, MAX_MS, 0)
        _integer(self.step, MAX_MS)
        if self.source is not None:
            cue_number.parse_wire(self.source)
            if self.source == self.cue:
                raise ValueError("Choisir une cue de départ différente de la cible.")
        elif self.hold:
            raise ValueError("Sans cue de départ, la durée de départ doit rester à zéro.")

    @classmethod
    def from_report(cls, ref, rows):
        _shape(ref, ("cue", "universe", "source", "hold", "step", "before", "after"))
        choice = cls(ref["cue"], ref["universe"], ref["source"], ref["hold"], ref["step"])
        if not any(row["cue"] == choice.cue for row in rows):
            raise ValueError("Cue simulée absente du lot.")
        for frames in (ref["before"], ref["after"]):
            if type(frames) is not list or len(frames) != 3:
                raise ValueError("Trois empreintes par simulation sont nécessaires.")
            for digest in frames:
                _digest(digest)
        return choice

    def describe(self):
        start = f"C{self.source} après {self.hold} ms" if self.source else "sans départ préalable"
        return (f"Simulation U{self.universe} · {start} → C{self.cue} · "
                f"+0 / +{self.step} / +{self.step * 2} ms")

    def request(self, plan):
        if not plan.ticket or not any(str(row.number) == self.cue for row in plan.rows):
            raise ValueError("Le lot ne permet plus cette simulation.")
        return ("COOKPROOF", f"{plan.revision} {plan.seq} {self.cue} 0 RENDER {plan.ticket} "
                f"{self.universe} {self.source or '-'} {self.hold} {self.step}", 0, self)

    def read(self, plan, message, request):
        header = (f"OK COOKPROOF #{request.tag} revision={plan.revision} cue={plan.seq}:{self.cue} "
                  f"start=0 render=1 ticket={plan.ticket} universe={self.universe} "
                  f"source={self.source or '-'} hold={self.hold} step={self.step} before=")
        if (request.context is not self or len(message) > 8192 or not message.startswith(header)):
            raise ValueError("Réponse de simulation inattendue ou périmée.")
        parts = message[len(header):].split(" after=")
        if len(parts) != 2 or any(not re.fullmatch(r"[0-9A-F]{1024}(?:,[0-9A-F]{1024}){2}", block)
                                  for block in parts):
            raise ValueError("Trames de simulation incomplètes ou invalides.")
        return Measurement(self, *(tuple(bytes.fromhex(s) for s in block.split(",")) for block in parts))


@dataclass(frozen=True)
class Measurement:
    transition: Transition
    before: tuple[bytes, ...]
    after: tuple[bytes, ...]

    def report(self):
        t = self.transition
        return dict(cue=t.cue, universe=t.universe, source=t.source, hold=t.hold, step=t.step,
                    before=[sha256(frame).hexdigest() for frame in self.before],
                    after=[sha256(frame).hexdigest() for frame in self.after])

    def compare(self, reference):
        report = self.report()
        t = self.transition
        for name, side in (("before", "avant"), ("after", "après")):
            for i, digest in enumerate(report[name]):
                if digest != reference[name][i]:
                    raise ValueError(f"Cue {t.cue} · simulation différente {side} fusion "
                                     f"sur U{t.universe} à +{i * t.step} ms.")
        return report


def loads(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("Proposition limitée à 32 Kio.")
    try:
        doc = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique, parse_float=_bad,
                         parse_constant=_bad, parse_int=lambda s: int(s) if len(s) <= 8 else _bad(s))
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("Proposition JSON illisible.") from None
    extra = ("transition",) if type(doc) is dict and doc.get("version") == 7 else ()
    _shape(doc, ("format", "version", "sequence", "patch", "cues", *extra))
    if doc["format"] != FORMAT or type(doc["version"]) is not int or not 3 <= doc["version"] <= 7:
        raise ValueError("Version 3 à 7 requise. Réexporter la proposition depuis le poste source.")
    _integer(doc["sequence"], 65535)
    _digest(doc["patch"])
    rows = doc["cues"]
    if type(rows) is not list or not 1 <= len(rows) <= 32:
        raise ValueError("Proposition attendue de 1 à 32 cues.")
    number = 0
    page = 1
    first = last = 0
    extra = ("effects", "direct")[:doc["version"] - 3]
    for row in rows:
        _shape(row, ("cue", "page", "rules", "links", "proof", "timing", "tracking", *COUNTERS, *extra))
        for field in extra:
            if row[field] is not None:
                _digest(row[field])
        page = _integer(row["page"], 2048, page)
        if doc["version"] >= 6:
            rank = cue_number.ordinal(cue_number.parse_wire(row["cue"]))
            if rank <= number:
                raise ValueError("Cues de la proposition dupliquées ou désordonnées.")
            # Earliest and latest possible positions within all advertised pages.
            first = max((page-1)*32+1, first+1)
            last = min(65535, page*32, last+rank-number)
            if first > last:
                raise ValueError("Rangs de cues incompatibles avec les pages proposées.")
            number = rank
        else:
            number = _integer(row["cue"], 65535, number+1)
        if number <= (page-1)*32:
            raise ValueError("Numéro de cue impossible sur cette page.")
        for field in COUNTERS:
            _integer(row[field], 9999999, 0)
        if (not row["lines"] or not row["before"] or not row["after"]
                or not (row["added"] or row["updated"] or row["dropped"])
                or row["before"] + row["added"] != row["after"] + row["dropped"]
                or row["updated"] + row["dropped"] > row["before"]
                or row["collisions"] > min(row["after"], row["manual"])
                or row.get("direct") is not None and not row["manual"]):
            raise ValueError("Bilan de proposition incohérent.")
        _digest(row["rules"])
        _digest(row["links"])
        _digest(row["proof"])
        _digest(row["timing"])
        _digest(row["tracking"])
    if doc["version"] == 5 and not any(row["direct"] for row in rows):
        raise ValueError("Aucun programme local dans la proposition de version 5.")
    if doc["version"] == 4 and not any(row["effects"] for row in rows):
        raise ValueError("Aucun programme hérité dans la proposition de version 4.")
    if doc["version"] == 7:
        Transition.from_report(doc["transition"], rows)
    return doc


def _fingerprint(data):
    return sha256(json.dumps(data, separators=(",", ":")).encode("ascii")).hexdigest()


def _proposal(rows, fences):
    # Pages are bounded lookup hints. No remote identity, authorization or revision.
    places = {}
    for n in rows:
        for start, (first, last, _) in fences.items():
            if first <= n <= last:
                places[n] = start
                break
    if len(places) != len(rows):
        raise ValueError("Page locale manquante pour la sélection.")
    return places


PROOF_PAGE = 64


def _expression(raw, attr, layer, presets, *, manual=False):
    """Return the short COOKCHECK spelling after checking base + delta and clipping."""
    if raw == "-":
        return raw
    relative = layer == "REL"
    minimum = -65535 if relative else 0

    def level(text, low):
        if not re.fullmatch(r"0|-?[1-9][0-9]{0,4}", text) or not low <= int(text) <= 65535:
            raise ValueError("Valeur de recette invalide.")
        return int(text)

    if manual and raw.startswith("V"):
        level(raw[1:], minimum)
        return raw
    if not raw.startswith("P") or raw.count(":") != 3:
        raise ValueError("Référence de preset absente ou incorrecte.")
    preset, offset, base, resolved = raw[1:].split(":")
    ident, delta = level(preset, 1), level(offset, -65535)
    value = level(base, minimum)
    if level(resolved, minimum) != max(minimum, min(65535, value + delta)):
        raise ValueError("Valeur résolue de preset incohérente.")
    entry = attr, layer, value
    if presets.setdefault(ident, entry) != entry:
        raise ValueError("Un même preset possède plusieurs définitions.")
    return f"P{ident}:{delta}"


def proof(page, cue, rules, links, presets, *, programs=None):
    """Cross-check every source and target, including the links hidden by KEEP."""
    keys = list(links)
    total = len(rules) + len(keys)
    records, direct = [], []
    before = added = updated = dropped = manual = 0
    mode = " LOCAL" if programs is not None and cue.manual else ""
    for start in range(0, total, PROOF_PAGE):
        msg, q = yield "COOKPROOF", f"{page.revision} {page.seq} {cue.number} {start}{mode}", start, cue
        prefix = (f"OK COOKPROOF #{q.tag} revision={page.revision} cue={page.seq}:{cue.number} "
                  f"start={start} total={total} ")
        if len(msg) > 8192 or not msg.isascii() or not msg.startswith(prefix):
            raise ValueError("Page de valeurs invalide ou périmée.")
        words = msg[len(prefix):].split(" ")
        if len(words) != min(PROOF_PAGE, total - start):
            raise ValueError("Page de valeurs incomplète.")
        for i, word in enumerate(words, start):
            parts = word.split("@")
            if i < len(rules):
                line, row = rules[i]
                if (len(parts) != 6 or parts[:5] != ["R", str(line), str(row.group), row.attr, row.kind]
                        or _expression(parts[5], row.attr, row.kind, presets) != f"P{row.preset}:{row.offset}"):
                    raise ValueError("Règle différente de la page de recettes.")
                continue
            key = keys[i - len(rules)]
            ident, attr, layer = key
            if len(parts) != 7 or parts[:4] != ["K", str(ident), attr, layer]:
                raise ValueError("Ordre ou cible de comparaison incorrect.")
            old, new = (_expression(field, attr, layer, presets) for field in parts[4:6])
            if mode and parts[6].startswith(("H", "X")):
                explicit = parts[6]
                n = programs.assignment(explicit, layer)
                steps = None
                if n is not None:
                    steps = yield from programs.definition(page, cue, start, n, layer, scope="LOCAL")
                direct.append((ident, attr, layer, explicit, steps))
            else:
                explicit = _expression(parts[6], attr, layer, presets, manual=True)
            if old == new == explicit == "-":
                raise ValueError("Cible de recette vide.")
            before += old != "-"
            added += old == "-" and new != "-"
            updated += old != "-" and new != "-" and old != new
            dropped += old != "-" and new == "-"
            manual += explicit != "-"
            action = ("KEEP" if explicit != "-" else "DROP" if new == "-" else "ADD" if old == "-"
                      else "SAME" if old == new else "UPDATE")
            if links[key] != (action, new):
                raise ValueError("Lien différent du détail de fusion.")
        records.extend(words)
    if (before, added, updated, dropped, manual) != (cue.before, cue.added, cue.updated, cue.dropped, cue.manual):
        raise ValueError("Bilan des valeurs différent de la revue.")
    digest = _fingerprint(records)
    if programs is None:
        return digest
    return digest, _fingerprint(direct) if direct else None


CONTEXT_PAGE = 32


def _unit(text, maximum, minimum=0):
    if not (re.fullmatch(r"0|[1-9][0-9]{0,9}", text) and minimum <= int(text) <= maximum):
        raise ValueError("Nombre hors limites dans le contexte de la cue.")
    return int(text)


def _check_steps(token):
    # Both words use the same six bytes for the wave, width and transitions.
    if not re.fullmatch(r"Q[A-Za-z0-9_-]{8}|A[A-Za-z0-9_-]{20}", token):
        raise ValueError
    raw = urlsafe_b64decode(token[1:])
    native, beats, hi, lo, first, second = raw[:6]
    if not 1 <= (native & 127) <= 99 or beats > 64 or ((hi << 8) | lo) > beats * 100:
        raise ValueError
    if any(v != 255 and v > 100 for v in (first, second)):
        raise ValueError
    if token[0] == "Q":
        if not beats and first == second == 255:
            raise ValueError
        return
    # A1, A2, D1, D2. OFF is 0, P uses 1..301 and F uses 302..602.
    # Retain the exact word in the proof, even when two settings render alike.
    slopes = int.from_bytes(raw[6:11], "big")
    if not slopes or any(((slopes >> shift) & 1023) > 602 for shift in (30, 20, 10, 0)):
        raise ValueError
    bpm, measure = divmod(int.from_bytes(raw[11:], "big"), 128)
    if bpm > 6_000_000 or measure > 64:
        raise ValueError


def _cycle_steps(token):
    # The assignment stays part of the hash. Extract only shared-clock data
    # for cross-checks, after checking the canonical fixed-length syntax.
    if not re.fullmatch(r"Q[A-Za-z0-9_-]{20}", token):
        raise ValueError
    raw = urlsafe_b64decode(token[1:])
    master = raw[0]
    rate = int.from_bytes(raw[1:3], "big")
    bpm = int.from_bytes(raw[3:6], "big")
    word = int.from_bytes(raw[7:], "big")
    if not word:
        raise ValueError
    return _cycle_settings(master, rate, bpm, raw[6], word)


def _cycle_settings(master, rate, bpm, beats, word):
    if master > 17 or rate > 1600 or (master < 2 and rate) or bpm > 6_000_000 or beats > 64:
        raise ValueError
    common = word >> 56
    if common > 101:
        raise ValueError
    last = 0
    for shift in (42, 28, 14, 0):
        field = (word >> shift) & 0x3fff
        if not field:
            last = 64  # a zero slot ends the list
            continue
        index, code = divmod(field, 128)
        if not last < index <= 64 or code == common or code > 101:
            raise ValueError
        last = index
    if master < 2:
        return ("FREE" if master == 0 else "TC"), "-"
    return "SYNC" + str(master-1), str(rate)


def _width_slot(field):
    index, fraction = divmod(field, 1 << 20)
    reference, numerator = divmod(fraction, 1 << 13)
    if not 1 <= index <= 64 or not 1 <= reference <= 64 or numerator > 100 * reference:
        raise ValueError
    return index, reference, numerator


def _cycle_widths(token):
    # 25 bytes, unpadded. The last Base64url digit carries only two bits.
    if not re.fullmatch(r"W[A-Za-z0-9_-]{33}[AQgw]", token):
        raise ValueError
    raw = urlsafe_b64decode(token[1:] + "==")
    # W always has at least one width. XS may omit both.
    widths = int.from_bytes(raw[18:], "big")
    if not widths:
        raise ValueError
    master, rate = divmod(int.from_bytes(raw[4:6], "big"), 1 << 11)
    bpm, beats = divmod(int.from_bytes(raw[6:10], "big"), 1 << 7)
    return _cycle_fields(int.from_bytes(raw[:4], "big"), master, rate, bpm, beats,
                         int.from_bytes(raw[10:18], "big"), widths)


def _cycle_slopes(expression):
    # XS packs even the motif id. Exactly 33 bytes, no spare bits or suffix.
    if not re.fullmatch(r"XS[A-Za-z0-9_-]{44}", expression):
        raise ValueError
    raw = urlsafe_b64decode(expression[2:])
    ident = int.from_bytes(raw[:2], "big")
    master, angles = divmod(int.from_bytes(raw[2:6], "big"), 1 << 27)
    rate, tempo = divmod(int.from_bytes(raw[6:11], "big"), 1 << 29)
    bpm, beats = divmod(tempo, 65)
    slopes = int.from_bytes(raw[26:], "big")
    common = slopes >> 46, (slopes >> 36) & 1023
    if not slopes or max(common) > 602:
        raise ValueError
    last = 0
    for shift in (18, 0):
        slot = (slopes >> shift) & 0x3ffff
        if not slot:
            last = 256  # no later slot allowed
            continue
        key, code = divmod(slot, 1024)
        side, index = divmod(key, 128)  # acceleration, then deceleration
        if key <= last or not 1 <= index <= 64 or code > 602 or code == common[side]:
            raise ValueError
        last = key
    fields = _cycle_fields(angles, master, rate, bpm, beats, int.from_bytes(raw[11:19], "big"),
                          int.from_bytes(raw[19:26], "big"))
    return str(ident), *fields


def _cycle_fields(angles, master, rate, bpm, beats, transitions, widths):
    # Keep W's reserved high bits in angle and first index. Their bounds
    # reject nonzero bits instead of accepting a second spelling.
    angle, rest = divmod(angles, 1 << 18)
    base, spread = divmod(rest, 1 << 9)
    if widths:
        _check_widths(widths)
    clock = _cycle_settings(master, rate, bpm, beats, transitions)
    return str(angle), str(base), str(spread), *clock


def _check_widths(widths):
    first, second = divmod(widths, 1 << 27)
    i, m, n = _width_slot(first)
    if second:
        # Each width retains its own reference, even for a dormant step.
        j, other_m, other_n = _width_slot(second)
        if j <= i or n * other_m + other_n * m > 100 * m * other_m:
            raise ValueError


class Programs:
    """A scan is pinned to one process and revision. Read each motif only once."""
    def __init__(self):
        self.motifs = {}
        self.rates = {}
        self.fractional = False

    def assignment(self, expression, layer):
        try:
            # XA is the return axis of a cycle. The caller hashes the
            # original expression, including that marker, for review.
            if expression.startswith("XA"):
                expression = "X"+expression[2:]
            kind = expression[:1]
            parts = expression[1:].split(":")
            if expression.startswith("XS"):
                parts[:] = _cycle_slopes(expression)
            elif kind == "X" and len(parts) == 2:
                parts[1:] = _cycle_widths(parts[1])
            elif kind == "X" and len(parts) == 5 and parts[4].startswith("Q"):
                parts[4:] = _cycle_steps(parts[4])
            packed = kind == "H" and len(parts) >= 5 and parts[4].startswith(("Q", "A"))
            if packed and parts[4][0] == "A" and len(parts) != 5:
                raise ValueError  # Speed and measure are already inside A.
            size = 5 if packed else 6
            if len(parts) in (size + 1, size + 2) and parts[-1].startswith("M"):
                _unit(parts.pop()[1:], 64, 1)
            if len(parts) == size + 1:
                # The local speed is part of the proof, not a change to the
                # shared pattern definition. Keep the original text for hashing.
                suffix = parts.pop()
                if not suffix.startswith("B"):
                    raise ValueError
                _unit(suffix[1:], 6_000_000, 1)
            if packed:
                a, b, c, d, e = parts
                _check_steps(e)
                f = None
            else:
                a, b, c, d, e, f = parts
            if kind == "H" and layer == "ABS" and (packed or f in ("SMOOTH", "CHASE")):
                _unit(a, 65535)
                _unit(b, 65535)
                _unit(c, 2**32-1, 2)
                _unit(d, 359)
                if not packed:
                    _unit(e, 99, 1)
                return None
            if kind == "X":
                n = _unit(a, 65535, 1)
                angle, base, spread = _unit(b, 359), _unit(c, 359), _unit(d, 359)
                # angle = base + rank * spread (mod 360) for some integer rank.
                if (angle - base) % gcd(spread, 360):
                    raise ValueError
                if e.startswith("SYNC"):
                    _unit(e[4:], 16, 1)
                    rate = _unit(f, 1600)
                    if self.rates.setdefault(e, rate) != rate:
                        raise ValueError
                elif e not in ("FREE", "TC") or f != "-":
                    raise ValueError
                return n
            raise ValueError
        except ValueError:
            raise ValueError("Programme temporel invalide ou incohérent.") from None

    def definition(self, page, cue, start, n, layer, *, scope=""):
        if n not in self.motifs:
            if len(self.motifs) >= MAX_PATTERNS:
                raise ValueError(f"Plus de {MAX_PATTERNS} motifs distincts. Réduire le lot.")
            prefix = f"{scope} " if scope else ""
            args = f"{page.revision} {page.seq} {cue.number} {start} {prefix}STEPS {n}"
            msg, q = yield "COOKPROOF", args, start, cue
            prefix = (f"OK COOKPROOF #{q.tag} revision={page.revision} cue={page.seq}:{cue.number} "
                      f"start={start} pattern={n} fields=")
            if len(msg) > 8192 or not msg.isascii() or not msg.isprintable() or not msg.startswith(prefix):
                raise ValueError("Page de motif invalide ou périmée.")
            count, *tokens = msg[len(prefix):].split(" ")
            relative = layer == "REL"
            if _unit(count, 65, 2) != len(tokens) or (tokens[:1] == ["REL"]) != relative:
                raise ValueError("Motif incomplet ou de couche différente.")
            if relative:
                tokens.pop(0)
            if __package__:
                from .pattern import parse_step, validate
            else:
                from pattern import parse_step, validate
            steps, _ = validate([parse_step(text, relative) for text in tokens], relative)
            if tokens != [step.token() for step in steps]:
                raise ValueError("Pas de motif ambigus.")
            self.motifs[n] = layer, _fingerprint(tokens)
        kind, digest = self.motifs[n]
        if kind != layer:
            raise ValueError("Couche du motif modifiée.")
        return digest


def _inherited(raw, number, attr, layer, presets, tracks, programs=None):
    if raw == "-":
        return
    if not tracks or raw.count("/") != 2:
        raise ValueError("Héritage incompatible avec la séquence.")
    origin, source, expression = raw.split("/")
    key = cue_number.parse_wire(origin)
    if key >= number:
        raise ValueError("Origine de cue non antérieure à la cible.")
    if programs is not None and isinstance(key, cue_number.CueNumber):
        programs.fractional = True
    if source not in ("C", "M"):
        match = re.fullmatch(r"R([1-9][0-9]{0,4}):([1-9][0-9]{0,4})", source)
        if not match:
            raise ValueError("Origine de recette inconnue.")
        for field in match.groups():
            _unit(field, 65535, 1)
    if expression == "-":
        raise ValueError("Valeur héritée manquante.")
    if programs is not None and source == "M" and expression.startswith(("H", "X")):
        return expression, programs.assignment(expression, layer)
    _expression(expression, attr, layer, presets, manual=source == "M")


def context(page, cue, links, presets, *, programs=None, local=False):
    """Read each target once, with its two incoming layers and effective timing."""
    keys = list(dict.fromkeys((ident, attr) for ident, attr, _ in links))
    if not keys:
        raise ValueError("Aucune cible à comparer.")
    header, parts = None, {}
    timing, origins, effects = [], [], []
    mode = "INCOMING" if local else "CONTEXTFX" if programs is not None else "CONTEXT"
    for start in range(0, len(keys), CONTEXT_PAGE):
        args = f"{page.revision} {page.seq} {cue.number} {start} {mode}"
        msg, q = yield "COOKPROOF", args, start, cue
        prefix = (f"OK COOKPROOF #{q.tag} revision={page.revision} cue={page.seq}:{cue.number} "
                  f"start={start} targets={len(keys)} ")
        if len(msg) > 8192 or not msg.isascii() or not msg.isprintable() or not msg.startswith(prefix):
            raise ValueError("Contexte de recette périmé ou illisible.")
        fields = msg[len(prefix):].split(" ")
        group = keys[start:start+CONTEXT_PAGE]
        if len(fields) != 4+len(group) or header is not None and fields[:4] != header:
            raise ValueError("Contexte de recette incomplet ou incohérent.")
        header = fields[:4]
        if any(not item.startswith(key+"=") for item, key in zip(header, ("tracking","fade","delay","follow"))):
            raise ValueError("Temps de cue incomplets.")
        tracks = _unit(header[0][9:], 1)
        fade = _unit(header[1][5:], 2**32-1)
        delay = _unit(header[2][6:], 2**32-1)
        if header[3] != "follow=-":
            _unit(header[3][7:], 2**32-1)
        for (ident, attr), word in zip(group, fields[4:], strict=True):
            row = word.split("@")
            if len(row) != 9 or row[:3] != ["T", str(ident), attr]:
                raise ValueError("Cible des temps de recette différente.")
            source, part, length, wait, absolute, relative = row[3:]
            part = _unit(part,32)
            times = _unit(length,2**32-1), _unit(wait,2**32-1)
            if source == "CUE":
                if part or times != (fade,delay):
                    raise ValueError("Temps différents de la cue.")
            elif source == "PART":
                if not part or parts.setdefault(part,times) != times:
                    raise ValueError("Temps incohérents pour une même partie.")
            elif source != "KEY":
                raise ValueError("Origine des temps inconnue.")
            for layer, raw in (("ABS", absolute), ("REL", relative)):
                effect = _inherited(raw, cue.number, attr, layer, presets, tracks, programs)
                if effect is not None:
                    expression, n = effect
                    steps = None
                    if n is not None:
                        scope = "INCOMING" if local else ""
                        steps = yield from programs.definition(page, cue, start, n, layer, scope=scope)
                    effects.append((ident, attr, layer, expression, steps))
            timing.append(row[1:7])
            origins.append((ident,attr,absolute,relative))
    result = _fingerprint([*header[1:],timing]), _fingerprint([header[0],origins])
    if programs is None:
        return result
    return (*result, _fingerprint(effects) if effects else None)


def _compare(local, remote):
    if local["patch"] != remote["patch"]:
        raise ValueError("Patch différent entre les postes. Vérifier les profils, ID et adresses.")
    # A cue without programs uses null in mixed batches. Older formats
    # simply omit the fields for the kinds of programs they cannot prove.
    defaults = {"effects": None, "direct": None}
    for left, right in zip(local["cues"], remote["cues"], strict=True):
        if (defaults | left) != (defaults | right):
            reason = ("règles de recette différentes" if left["rules"] != right["rules"] else
                      "effets ou motifs locaux différents" if left.get("direct") != right.get("direct") else
                      "liens différents, vérifier les groupes" if left["links"] != right["links"] else
                      "valeurs, anciens liens ou saisies différents" if left["proof"] != right["proof"]
                      else "temps, parties ou FOLLOW différents" if left["timing"] != right["timing"]
                      else "effets ou motifs hérités différents" if left.get("effects") != right.get("effects")
                      else "tracking ou valeurs héritées différents" if left["tracking"] != right["tracking"]
                      else "bilan de fusion différent")
            raise ValueError(f"Cue {left['cue']} · {reason}.")


def scan(batch, path, remote=None, measurement=None):
    """Yield only local read requests. Never deserialize a command or a ticket."""
    if __package__:
        from .recipe_batch import parse_plan, parse_detail, SIZE
    else:
        from recipe_batch import parse_plan, parse_detail, SIZE
    page = batch.page
    seq = page.seq
    # Nothing from the remote file is a ticket. Re-measure even on export
    # so a stale dialog can never publish evidence for a different lot.
    reference = remote.get("transition") if remote is not None else (
        measurement.report() if measurement else None)
    if remote is None:
        places = _proposal([r.number for r in batch.chosen], batch.fences)
    else:
        if remote["sequence"] != seq:
            raise ValueError(f"Lire d’abord la séquence {remote['sequence']} du fichier.")
        places = {(cue_number.parse_wire(r["cue"]) if remote["version"] >= 6 else r["cue"]):
                  (r["page"]-1)*SIZE for r in remote["cues"]}
    found = {}
    for start in sorted(set(places.values())):
        if start >= page.total:
            raise ValueError("Page proposée absente de la séquence locale.")
        msg, q = yield "COOKPAGE", f"{seq} {start}", start, seq
        for cue in batch.checked_page(msg, q).rows:
            if places.get(cue.number) == start:
                found[cue.number] = cue
    for n in places:
        if n not in found or not found[n].eligible:
            raise ValueError(f"Cue {n} déplacée, absente ou sans calcul à refaire.")
    chosen = tuple(found.values())
    if remote is None and chosen != batch.chosen:
        raise ValueError("Choix modifiés pendant la lecture.")
    if sum(c.lines + c.after + c.manual - c.collisions for c in chosen) > MAX_ROWS:
        raise ValueError("Plus de 8 192 règles et liens. Réduire le lot.")

    reader = PatchReader()
    cursor = volume = 0
    addresses = []
    for _ in range(PATCH_PAGES):
        msg, q = yield "SCENEGET", str(cursor), cursor, None
        volume += len(msg)
        if volume > PATCH_BYTES:
            raise ValueError("Patch de plus de 4 Mio. Comparaison impossible.")
        cursor = reader.page(msg, q.tag)
        if reader.revision != page.revision:
            raise ValueError("Révision du patch modifiée.")
        # Only ID, universe, address and profile, even for multi-break devices.
        addresses.extend(item.partition("!")[0] for item in msg.split(" ")[4:-1])
        if not cursor:
            break
    else:
        raise ValueError("Patch de plus de 128 pages. Comparaison impossible.")
    reader.finish()
    report = dict(format=FORMAT, version=3, sequence=seq, patch=_fingerprint(addresses), cues=[])
    remaining = MAX_ROWS
    presets = {}
    programs, effects, direct = Programs(), [], []
    for cue in chosen:
        rules = []
        n = cue.number
        for start in range(0, cue.lines, PAGE):
            msg, q = yield "RECIPES", "", start, cue
            if len(msg) > 8192 or not msg.isascii() or not msg.startswith(f"OK RECIPES #{q.tag} "):
                raise ValueError("Lecture de règles invalide.")
            current = recipes(msg.split(" ")[3:], f"{seq}:{n}", start)
            if (not current.exists or not current.stale or current.mode != "COOKED"
                    or current.revision != page.revision or current.total != cue.lines
                    or start and min(current.rows) <= rules[-1][0]):
                raise ValueError(f"Cue {n} · règles modifiées pendant la revue.")
            rules.extend(current.rows.items())
        links = {}
        previous = None
        while True:
            start = len(links)
            msg, q = yield "COOKCHECK", "", start, cue
            detail = parse_detail(msg, q.tag, page, cue, start, previous)
            if detail.total + len(rules) > remaining:
                raise ValueError("Plus de 8 192 règles et liens. Réduire le lot.")
            links.update(detail.rows)
            if len(links) == detail.total:
                break
            previous = detail
        _counts(detail, links)
        remaining -= len(links) + len(rules)
        digest, local = yield from proof(page, cue, rules, links, presets, programs=programs)
        timing, tracking, effect = yield from context(page, cue, links, presets, programs=programs,
                                                       local=local is not None)
        direct.append(local)
        effects.append(effect)
        report["cues"].append(dict(cue=n, proof=digest, timing=timing, tracking=tracking,
                                   page=1+places[n]//SIZE, rules=_fingerprint(rules),
                                   links=_fingerprint(list(links.items())),
                                   **{k: getattr(cue, k) for k in COUNTERS}))
    # Versions 6 and 7 spell every cue as canonical text. Without the
    # optional simulation keep the minimal historical format byte for byte.
    if reference is not None:
        report["version"] = 7
    elif programs.fractional or any(isinstance(n, cue_number.CueNumber) or n <= start
                                    for n, start in places.items()):
        report["version"] = 6
    elif any(direct) or any(effects):
        report["version"] = 5 if any(direct) else 4
    if report["version"] >= 4:
        for item, digest, local in zip(report["cues"], effects, direct, strict=True):
            if report["version"] >= 6:
                item["cue"] = str(item["cue"])
            item["effects"] = digest
            if report["version"] >= 5:
                item["direct"] = local
    if remote is not None:
        # Check the structure before requesting a ticket. The simulation,
        # if present, must then bind to that newly reviewed local lot.
        _compare(report, remote)
    # This ticket is deliberately discarded. The normal preview will request
    # another one for the selection the operator actually retains.
    numbers = " ".join(str(c.number) for c in chosen)
    msg, q = yield "COOKPLAN", f"{page.revision} {seq} {numbers}", 0, chosen
    plan = parse_plan(msg, q.tag, page, chosen)
    if not plan.ticket:
        raise ValueError("Lot non admissible sur ce poste.")
    if reference is not None:
        transition = Transition.from_report(reference, report["cues"])
        msg, q = yield transition.request(plan)
        report["transition"] = transition.read(plan, msg, q).compare(reference)
    if remote is None:
        data = (json.dumps(report, indent=2) + "\n").encode("ascii")
        loads(data)
        write_new(path, data)
        return ()
    return chosen
