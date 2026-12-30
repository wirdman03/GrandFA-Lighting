"""Lecture d'un projecteur dans le panneau USB, sans agir sur le spectacle."""
from itertools import count

if __package__:
    from . import fixture_library as lib, mcp_sequences as readings, profiles, sceneio
    from .surface_paint import BAR, BLACK, CYAN, DARK, DIM, GREEN, KEY, LINE, ORANGE, RED, SOFT, WHITE, YELLOW
else:
    import fixture_library as lib, mcp_sequences as readings, profiles, sceneio
    from surface_paint import BAR, BLACK, CYAN, DARK, DIM, GREEN, KEY, LINE, ORANGE, RED, SOFT, WHITE, YELLOW


TAGS = count(7_900_000_000_000_000_000)
READ = "lanterne_fixture_output"
PERIOD, TTL = .42, 1.35
NAMES = {"DIM": "Dimmer", "R": "Red", "G": "Green", "B": "Blue", "W": "White",
         "A": "Ambre", "UV": "UV", "STROBE": "Strobe", "SHUTTER": "Shutter", "PAN": "Pan", "TILT": "Tilt",
         "SPEED": "Speed", "FOCUS": "Focus", "ZOOM": "Zoom", "GOBO": "Gobo", "IRIS": "Iris"}
INK = {"R": "#ff8989", "G": "#72e47c", "B": "#8eaeff", "A": "#ffbe56", "UV": "#c5a1ff", "W": WHITE, "DIM": YELLOW}
TITLE = {"virtual": "Dimmer virtuel", "physical": "Dimmer physique", "absent": "Sans dimmer"}


def selected(panel):
    surface = getattr(panel.desk, "surface", None)
    if surface is None or not getattr(surface, "live", False):
        return None
    data = getattr(surface, "data", None)
    if not data or not panel.state or data.revision != panel.state.revision:
        return None
    return data.first or None


def context(panel):
    s = panel.state
    if not s or not panel.connected() or panel.locked() or not panel.win.winfo_viewable():
        return None
    feed = getattr(getattr(panel.desk, "readout", None), "feed", None)
    if getattr(feed, "process", None) is panel.process and feed.floor > s.revision:
        return None
    return panel.process, s.context()


def percentage(value, maximum=65535):
    # Very low fine values must stay distinguishable from a closed dimmer.
    if 0 < value * 1000 < maximum:
        return "< 0.1 %"
    if 0 < (maximum - value) * 1000 < maximum:
        return "> 99.9 %"
    return f"{value * 100 / maximum:.1f} %"


def frame_limit(panel):
    return panel.frame_time + (1000 - panel.frame_age_ms) / 1000


def compare(panel, sample, now):
    """Never equate a read at revision R with a frame generated at revision R."""
    s = panel.state
    if not s:
        return None, "État USB inconnu"
    if s.fault != "-":
        return None, "Défaut de liaison"
    if s.mode == "NONE":
        return None, "Aucun port ouvert"
    if not s.armed:
        return None, "Sortie désarmée"
    if s.mode == "IN":
        return None, "Port en entrée"
    if s.universe != sample["universe"]:
        return None, f"USB sur U{s.universe}"
    if not s.frame_request:
        return None, "Compteurs seuls"
    if (panel.frame is None or panel.frame_revision != sample["revision"]
            or panel.frame_time is None or panel.frame_time > now):
        return None, "Trame en attente"
    if panel.frame_age_ms is None:
        return None, "Âge indisponible"
    # STATUS can already report a higher counter. Keep the actual timestamp
    # and serial of the displayed read between two LAST/SAMPLE responses.
    if now >= frame_limit(panel):
        return None, "Trame ancienne"
    first, end = sample["address"] - 1, sample["end"]
    image = panel.frame[first:end]
    if len(image) != len(sample["values"]):
        return None, "Trame incomplète"
    count = sum(a != b for a, b in zip(image, sample["values"]))
    if count:
        return image, f"{count} écart" + ("s" if count > 1 else "")
    return image, "Octets identiques"


def explain(sample):
    """Only state directly observed facts about the calculated data."""
    checks = sample["checks"]
    lines = []
    if "blind" in checks:
        lines.append(("Blind · lecture du direct", ORANGE))
    if "master_zero" in checks:
        lines.append(("Grand master à zéro", ORANGE))
    if "virtual_dimmer_zero" in checks:
        lines.append(("Dimmer virtuel à zéro", ORANGE))
    if "dimmer_zero" in checks:
        lines.append(("Dimmer à zéro", ORANGE))
    if "emitters_zero" in checks:
        lines.append(("Émetteurs à zéro", ORANGE))
    if not lines:
        lines.append(("Valeurs du direct", SOFT))
    return lines


def read_fixture(line, tag, fid, revision, *, library):
    """The optional L1 identity and octets must belong to one valid reply."""
    fields = ()
    if library:
        if len(line) > 10240:
            raise ValueError
        body, record, stamp = line.rsplit(" ", 2)
        raw = readings.field(record, "library")
        if raw != "-":
            _, maker, model, mode = sceneio.library_fields(raw)
            if maker:
                fields = maker, model, mode
        line = body + " " + stamp
    result = readings.parse(line, tag, READ, {"fid": fid}, revision)
    # Keep the validated wire token verbatim. A similar DMX layout does not
    # identify a physical model, and display names can contain separators.
    result["patch_identity"] = "   ·   ".join(fields)
    result["patch_key"] = (fields, readings.field(line.split(" ", 7)[6], "profile"))
    return result


def modes(sample):
    """Only one exact, complete catalogue match allows comparison."""
    if not sample or not sample.get("patch_key") or not sample["patch_key"][0]:
        return ()
    key = sample["patch_key"]
    index = lib.catalog_index()
    entry = index.get(key)
    if not entry or (entry.fields, entry.token) != key:
        return ()
    group = lib.variants().get(entry.key, ())
    if (len(group) < 2 or entry not in group or len({m.fields for m in group}) != len(group)
            or any(not m.token or m.key != entry.key or index.get((m.fields, m.token)) != m for m in group)):
        return ()
    return (entry, *(m for m in group if m != entry))


def _labels(token):
    labels = {}
    for name, slots in profiles.parse(token).items():
        for i, slot in enumerate(slots):
            labels[slot-1] = name if len(slots) == 1 else name + (" fort", " fin")[i]
    return tuple(labels.get(i, "Réservé") for i in range(profiles.span(token)))


def mode_rows(sample, image, alternative):
    """A new interpretation of the same bytes. Never read a neighbour's data."""
    current, other = _labels(sample["patch_key"][1]), _labels(alternative.token)
    for i in range(max(len(current), len(other))):
        address = sample["address"] + i
        inside = i < len(current)
        yield (address if address <= 512 else None, current[i] if inside else None,
               sample["values"][i] if inside else None,
               image[i] if inside and image is not None else None,
               other[i] if i < len(other) else None)


class FixtureCheck:
    def __init__(self):
        self.active = False
        self.fid = 1
        self.page = 0
        self.legacy = False
        self.digits = None
        self.clear()

    def clear(self, message=""):
        self.pending = self.report = self.origin = None
        self.binding, self.modes = None, ()
        self._session = object()
        self.variant = self.page = self.first_slot = 0
        self.page_size = 1
        self.due = self.until = self.frame_until = 0.
        self.message = message

    def close(self):
        self.legacy = False
        self.active = False
        self.digits = None
        self.clear()

    def open(self, panel):
        self.active = True
        self.digits = None
        self.target(selected(panel) or self.fid)

    def target(self, fid):
        self.page = 0
        self.fid = fid
        self.clear()

    def stamp(self, panel):
        return (self.active, self.fid, self.digits, self.page, selected(panel) if self.active else None,
                self._session, self.variant)

    def align(self, sample):
        identity = ((sample["fid"], sample["revision"], sample["universe"], sample["address"],
                     sample["patch_key"]) if sample else None)
        group = modes(sample)
        if identity != self.binding or group != self.modes:
            self.binding, self.modes = identity, group
            self._session = object()
            self.variant = self.page = self.first_slot = 0

    def tick(self, panel, now):
        if not self.active:
            return
        key = context(panel)
        if key is None or key != self.origin:
            dirty = self.report is not None or self.pending is not None or self.origin is not None
            self.clear()
            self.origin = key
            if dirty:
                panel.draw()
        if not key:
            return
        if self.pending and now >= self.pending[1]:
            self.error(now, "Lecture trop lente · nouvelle tentative")
            panel.draw()
        elif self.report and now >= self.until:
            self.report = None
            self.message = "Actualisation du projecteur…"
            panel.draw()
        elif self.frame_until and now >= self.frame_until:
            panel.draw()
        if (self.pending or now < self.due or panel.contact or panel.pending or panel.approval
                or panel.pad or panel.guide or self.digits is not None):
            return
        tag = next(TAGS)
        self.pending = tag, now + TTL
        self.due = now + PERIOD
        query = readings.query(READ, tag, {"fid": self.fid})
        if not panel.desk.poll_display(query if self.legacy else query + " LIBRARY"):
            self.error(now, "Lecture du projecteur indisponible")
            panel.draw()

    def error(self, now, reason):
        self.pending = self.report = None
        self.message = reason
        self.due = now + 1.

    def receive(self, panel, line, now):
        if not self.pending or not self.active:
            return
        tag, expiry = self.pending
        if not line.startswith((f"OK AIFIXTURE #{tag} ", f"ERR AIFIXTURE #{tag} ")):
            return
        self.pending = None
        if not self.origin or context(panel) != self.origin:
            self.clear()
        elif now >= expiry:
            self.error(now, "Lecture trop lente · nouvelle tentative")
        elif not self.legacy and line == f"ERR AIFIXTURE #{tag} identifiant de projecteur invalide":
            # A detached engine from an older version only knows the plain read.
            self.legacy = True
            self.clear("Lecture du mode sans nom de bibliothèque…")
        elif line == f"ERR AIFIXTURE #{tag} projecteur absent":
            self.error(now, f"FID {self.fid} absent du patch")
        elif line == f"ERR AIFIXTURE #{tag} limite de calcul atteinte":
            self.error(now, "Limite de lecture atteinte")
        else:
            try:
                if now >= self.until:
                    self.align(None)
                self.report = read_fixture(line, tag, self.fid, panel.state.revision, library=not self.legacy)
            except (ValueError, IndexError, KeyError, TypeError, OverflowError):
                self.error(now, "Lecture incohérente · actualisation")
            else:
                self.until = expiry
                self.message = ""
        panel.draw()

    def action(self, panel, key):
        if key == "fid:edit":
            self.digits = ""
        elif self.digits is not None:
            if key == "fid:back":
                self.digits = self.digits[:-1]
            elif key == "fid:cancel":
                self.digits = None
            elif key == "fid:go" and self.digits and 1 <= int(self.digits) <= 65535:
                self.target(int(self.digits))
                self.digits = None
            elif key.startswith("fid:num:") and key[-1] in "0123456789" and len(self.digits) < 5:
                self.digits = (self.digits + key[-1]).lstrip("0")
        elif key == "fid:selection" and (current := selected(panel)):
            self.target(current)
        elif key == "fid:plus" and self.fid < 65535:
            self.target(self.fid + 1)
        elif key == "fid:minus" and self.fid > 1:
            self.target(self.fid - 1)
        elif key in ("fid:modes", "fid:variant") and key in panel.paint.names:
            if self.modes and self.origin == context(panel) and self.modes == modes(self.report):
                if key == "fid:modes":
                    self.variant = 0 if self.variant else 1
                elif self.variant and len(self.modes) > 2:
                    self.variant = self.variant % (len(self.modes)-1) + 1
                self.page = self.first_slot = 0
        elif key in ("fid:next", "fid:prev") and key in panel.paint.names:
            self.page = max(0, self.page + (1 if key == "fid:next" else -1))
            self.first_slot = self.page*self.page_size
        elif key == "read":
            self.clear()
            panel.next_read = 0
        panel.tab = ""
        panel.draw()

    def draw(self, panel, button, width, top, foot, height, k, now):
        p = panel.paint
        s = panel.state
        active = not panel.locked() and panel.connected()
        valid = self.origin and self.origin == context(panel) and now < self.until
        sample = self.report if valid else None
        self.align(sample)
        image = None
        self.frame_until = 0.
        p.box(0, top, width, foot, BLACK)
        button((width - 212*k, 1, width - top, top - 4), "fixture", "Retour   Échap", True, True, CYAN, size=14)
        button((width - top, 1, width - 1, top - 4), "hide", "×", size=21)
        p.txt(width * .55, top * .48, "Diagnostic projecteur", YELLOW, 17, bold=True,
              width=width - 540*k)
        split = width - 300*k
        a, z = split + 5*k, width - 5*k
        available = z - a
        step = (foot - top) / 9
        y = top + 3*k
        p.box(split, top, width, foot-2, DARK)
        p.box(0, top, split-3, foot-2, DARK)
        p.box(0, top, split-3, y+step, BAR)
        name = f"FID {self.fid}"
        if sample:
            start = sample["address"]
            span = sample["end"] - start + 1
            if self.modes:
                name += f"  U{sample['universe']}.{start:03d}  ·  {span} can."
            else:
                name += f"    U{sample['universe']}.{start:03d}   ·   " + (f"{span} canaux DMX" if span > 1 else "1 canal DMX")
        right = split-13*k
        if self.modes and self.digits is None:
            button((split-110*k, y, split-6*k, y+step), "fid:modes", "Modes", True,
                   bool(self.variant), YELLOW if self.variant else CYAN)
            right -= 106*k
        p.txt(12*k, y+step/2, name, WHITE, 17, "w", True, right-157*k)
        if sample:
            p.txt(right, y+step/2, f"Rév. {sample['revision']}", SOFT, 13, "e", width=135*k)
        y += step + 3*k
        if self.digits is not None:
            self.keypad(p, button, a, top, z, step)
        else:
            button((a, top, a+48*k, top+step), "fid:minus", "−", self.fid > 1, size=20)
            button((a+48*k, top, z-48*k, top+step), "fid:edit", f"FID  {self.fid}", accent=YELLOW)
            button((z-48*k, top, z, top+step), "fid:plus", "+", self.fid < 65535, size=19)
            current = selected(panel)
            label = f"Sélection   ·   FID {current}" if current else "Aucune sélection"
            button((a, top+step, z, top+step*2), "fid:selection", label, bool(current), size=14)
        if sample:
            image, verdict = compare(panel, sample, now)
            if image is not None:
                self.frame_until = frame_limit(panel)
            source = "Simulation" if s.simulated else "Pilote" if s.frame_request else "USB"
            self.table(p, button, 0, y, split-3, foot, k, sample, image, source)
            if self.digits is None:
                self.details(p, panel, sample, a, z, top, step, available, image, verdict, source, k)
        else:
            mid = (split-3)/2
            primary = "Pupitre verrouillé" if panel.locked() else "Moteur déconnecté" if not active else ""
            p.txt(mid, (foot+y)/2 - 21*k, primary or self.message or "Lecture du projecteur…",
                  ORANGE if primary or self.message else WHITE, 18, bold=True, width=split-28*k)
            p.txt(mid, (foot+y)/2 + 15*k, "FID = numéro du projecteur dans le patch.",
                  SOFT, 15, width=split-28*k)
        p.box(0, foot, width, height, KEY)
        p.box(0, foot, width, foot+2, LINE)
        bottom = foot + 39*k
        if panel.error or not active:
            hint = "Pupitre verrouillé" if panel.locked() else panel.message
            color = RED
        elif sample and sample.get("patch_identity"):
            hint = "Patch   ·   " + sample["patch_identity"]
            color = CYAN
        elif not sample or image is None:
            hint = "Vérifie l’univers, l’adresse et le mode sur le projecteur."
            color = SOFT
        else:
            hint = "Deux lectures distinctes. Vérifie sur un état stable, hors fondu."
            color = CYAN
        p.txt(12*k, (foot+bottom)/2, hint, color, 14, "w", width=width-26*k)
        armed_pro = panel.state and panel.state.managed and panel.state.armed and panel.state.mode in ("LAB","OUT")
        p.txt(12*k, (bottom+height)/2, "Lecture seule   ·   Allumage physique non vérifié",
              SOFT, 14, "w", width=width-(444 if armed_pro else 238)*k)

    def keypad(self, p, button, a, top, z, step):
        number = self.digits
        ok = bool(number and int(number) <= 65535)
        p.box(a, top, z, top+step*1.2, BAR)
        p.txt((a+z)/2, top+step*.6, "FID    " + (number or "—"), YELLOW if not number or ok else RED, 19, bold=True)
        for i, glyph in enumerate("789456123←0×"):
            x = a + (z-a)*(i%3)/3
            y = top + step*(1.3 + (i//3)*1.35)
            op = {"←":"back", "×":"cancel"}.get(glyph, "num:"+glyph)
            button((x, y, x+(z-a)/3, y+step*1.35), "fid:"+op, glyph, size=18)
        p.txt((a+z)/2, top+step*7.15, "Numéro de 1 à 65 535", SOFT if not number or ok else RED,
              14, width=z-a-8)
        button((a, top+step*7.6, z, top+step*8.9), "fid:go", "Lire le projecteur", ok, accent=CYAN)

    def details(self, p, panel, sample, a, z, top, step, available, image, verdict, source, k):
        def line(offset, label, color, size=14, bold=False):
            p.txt(a+10*k, top+step*offset, label, color, size, "w", bold, available-18*k)

        p.box(a, top+step*2.15, z, top+step*4.5, KEY)
        identical = image is not None and image == bytes(sample["values"])
        if image is not None and not identical:
            first = next(i for i, pair in enumerate(zip(image, sample["values"]), sample["address"])
                         if pair[0] != pair[1])
            known = any(first in row["addresses"] for row in sample["channels"].values())
            source += ("   ·   " if known else "   ·   Réservé ") + f"{first:03d}"
        line(2.57, source, CYAN, 14, True)
        color = GREEN if identical else ORANGE
        line(3.33, verdict, color, 18, True)
        detail = "Valeurs du moteur seul"
        if image is not None:
            detail = f"#{panel.serial}   ·   {panel.frame_age_ms} ms au relevé"
        line(4.1, detail, SOFT, 12)
        p.box(a, top+step*4.6, z, top+step*8.89, KEY)
        dim = TITLE[sample["dimmer"]]
        if sample["dimmer"] == "virtual":
            dim += "   " + percentage(sample["virtual_level_16bit"])
        elif sample["dimmer"] == "physical":
            channel = sample["channels"]["DIM"]
            dim += "   " + percentage(channel["code"], (1 << channel["bits"])-1)
        line(5.04, dim, WHITE, 14, True)
        line(5.74, "Grand master   " + percentage(sample["master_16bit"]), SOFT)
        for i, (label, color) in enumerate(explain(sample)):
            line(6.48+i*.63, label, color, 13, True)

    def comparisons(self, p, x, y, width, head, dy, rows, source):
        bounds = (0, .15, .405, .54, .74, 1.)

        def cell(i, text, color, size=13, bold=False, mono=False):
            center = x + width * (bounds[i]+bounds[i+1])/2
            p.txt(center, mid, text, color, size, bold=bold, mono=mono,
                  width=width*(bounds[i+1]-bounds[i])-4)

        p.box(x, y, x+width, y+head, KEY)
        mid = y+head/2
        for i, title in enumerate(("Adresse", "Patch", "Calcul", source, "Hypothèse")):
            cell(i, title, (SOFT, WHITE, SOFT, CYAN, YELLOW)[i], bold=True)
        y += head
        for j, (addr, current, calc, usb, other) in enumerate(rows):
            mismatch = usb is not None and usb != calc
            mid = y+dy/2
            p.box(x+2, y, x+width-2, y+dy-1,
                  "#462f27" if mismatch else "#202026" if j%2 == 0 else "#19191f")
            cell(0, f"{addr:03d}" if addr else "Hors U", SOFT if addr else ORANGE, mono=True)
            for col, attr in ((1, current), (4, other)):
                tint = INK.get(attr, WHITE if col == 1 else YELLOW) if attr else DIM
                cell(col, attr or "—", tint, 14, True)
            cell(2, "—" if calc is None else str(calc), DIM if calc is None else WHITE, 14, True, True)
            cell(3, "—" if usb is None else str(usb),
                 DIM if usb is None else ORANGE if mismatch else CYAN, 14, True, True)
            if other and current != other:
                left = x+width*bounds[4]
                p.box(left, y+2, left+3*p.scale, y+dy-3, YELLOW)
            y += dy

    def table(self, p, button, x, y, r, b, k, sample, image, source):
        width = r-x
        head = 32*k
        bottom = b - 42*k
        count = max(1, int((bottom-y-head)/(32*k)))
        option = self.modes[self.variant] if self.variant else None
        self.page_size = count
        if option:
            # Keep the chosen address on screen when the old page height changes.
            self.page = self.first_slot // count
        rows = (tuple(mode_rows(sample, image, option)) if option else
                sorted(sample["channels"].items(), key=lambda item: item[1]["addresses"][0]))
        pages = (len(rows)+count-1)//count
        self.page = min(self.page, pages-1)
        offset = self.page*count
        dy = min(46*k, (bottom-y-head)/count)
        visible = rows[offset:offset+count]
        if option:
            self.comparisons(p, x, y, width, head, dy, visible, source)
            label = f"Si {option.mode}   ·   {option.span} can."
            if len(self.modes) > 2:
                label = f"M{self.variant}/{len(self.modes)-1}   ·   "+label
            if sample["address"]+option.span > 513:
                label = "Dépasse 512   ·   "+label
            if pages > 1:
                label = f"P{self.page+1}/{pages}   ·   "+label
        else:
            fine = any(d["bits"] == 16 for _, d in rows)
            self.channels(p, x, y, r, k, sample, image, source, head, dy, visible, fine)
            single = "Octets DMX   ·   Fort / fin" if fine else "Octets DMX   ·   0 à 255"
            label = f"Page {self.page+1} / {pages}" if pages > 1 else single
        p.box(x, bottom, r, b, KEY)
        if pages > 1:
            button((x, bottom, x+58*k, b), "fid:prev", "←", self.digits is None and self.page > 0, size=18)
            button((r-58*k, bottom, r, b), "fid:next", "→", self.digits is None and self.page+1 < pages, size=18)
            x, r = x+58*k, r-58*k
        if option and len(self.modes) > 2 and self.digits is None:
            button((r-140*k, bottom, r, b), "fid:variant", "Mode suivant ›", accent=CYAN, size=14)
            r -= 140*k
        p.txt((x+r)/2, (bottom+b)/2, label, YELLOW if option else SOFT, 13,
              width=r-x-8*k, bold=bool(option))

    def channels(self, p, x, y, r, k, sample, image, source, head, dy, rows, fine):
        width = r-x
        centers = (.133, .373, .572, .753, .917)
        p.box(x, y, r, y+head, KEY)
        captions = ("Attribut", "Adresse", "Calcul", source, "Code" if fine else "Niveau")
        for i, name in enumerate(captions):
            p.txt(x+width*centers[i], y+head/2, name, CYAN if i==3 else SOFT, 13, bold=True,
                  width=width*(.21 if i==0 else .16))
        y += head
        for i, (attr, row) in enumerate(rows):
            addresses, calc = row["addresses"], row["bytes"]
            usb = [image[n-sample["address"]] for n in addresses] if image is not None else None
            different = usb is not None and usb != calc
            mid = y + dy*.5
            p.box(x+2, y, r-2, y+dy-1, "#462f27" if different else "#202026" if i%2 == 0 else "#19191f")
            p.box(x+2, y, x+5*k, y+dy-1, INK.get(attr, LINE))
            p.txt(x+10*k, mid, NAMES.get(attr, attr), INK.get(attr, SOFT), 14,
                  "w", True, width=width*.26-14*k)
            p.txt(x+width*centers[1], mid, " / ".join(f"{n:03d}" for n in addresses),
                  SOFT, 13, width=width*.205-4, mono=True)
            for col, values in ((2,calc),(3,usb)):
                text = " / ".join(map(str, values)) if values is not None else "—"
                color = WHITE if col == 2 else ORANGE if different else CYAN if values is not None else DIM
                p.txt(x+width*centers[col], mid, text, color, 13, bold=True, width=width*.174-3, mono=True)
            level = row["code"] if fine else percentage(row["code"], 255)
            p.txt(x+width*centers[4], mid, level, SOFT, 13, width=width*.148-4, mono=True)
            y += dy
