"""Lecture ponctuelle du mélange d’un attribut, sans abonnement aux paquets."""
import tkinter as tk
from tkinter import ttk
from typing import NamedTuple

if __package__:
    from . import routes as r
    from .mix import owner as check_owner, signed
else:
    import routes as r
    from mix import owner as check_owner, signed


class Layer(NamedTuple):
    route: r.Route
    cursor: tuple | None
    weight: tuple | None
    levels: tuple | None


class Mix(NamedTuple):
    now: int
    bus: tuple | None
    dmx: tuple
    layers: tuple
    trace: dict

    @property
    def top(self):
        return self.layers[-1].route if self.layers[-1].weight else None


def _num(text, high=65535, low=0):
    n = r.number(text, "Nombre", low, high)
    if str(n) != text:
        raise ValueError
    return n


def _pair(text, a=65535, b=65535):
    if text == "-":
        return None
    x, y = text.split(":")
    return _num(x, a), _num(y, b)


def _layer(token, target, now):
    route, order, weight, levels = token.split("!")
    fields = route.split("@")
    row = r._route(fields)
    if (fields[0] != "R" or fields[4] != row.source or row.proto == "VIDEO"
            or (row.fixture, row.attr, row.downstream, row.width) !=
               (target.fixture, target.attr, target.downstream, target.width)):
        raise ValueError
    for i in (1, 5, 6, 7, 8, 9, 10, 11, 12, 14, 15, 16, 17, 18):
        if fields[i] != "-" and fields[i].startswith("0") and len(fields[i]) > 1:
            raise ValueError
    cursor = _pair(order, 255, r.MAX64)
    if cursor and (row.proto == "USB" or row.proto == "ARTNET" and row.at is None):
        raise ValueError
    if row.at is not None:
        # Une fin sACN peut avancer la date du paquet sans rajeunir le niveau.
        if ((row.state == "CLOCK") != (row.at > now)
                or row.age is not None and (not 0 <= now-row.age <= row.at
                    or row.proto != "SACN" and row.at != now-row.age)
                or row.width == 1 and row.value % 257
                or row.proto != "USB" and (cursor is None or cursor[1] < row.at)):
            raise ValueError
    active = row.state in ("LIVE", "HOLD", "RETURN")
    fraction = _pair(weight, 100000000, 100000000)
    if active != bool(fraction) or fraction and (not fraction[1] or fraction[0] > fraction[1]):
        raise ValueError
    if fraction:
        n, d = fraction
        if row.state == "RETURN":
            # Une seconde fin sACN ne redémarre pas le retour. La date de
            # la dernière fin ne donne donc qu’un minimum de temps écoulé.
            elapsed = row.age-row.hold if row.reason == "TIMEOUT" else now-row.at
            if d % row.fade or d//row.fade > 10000 or n*row.fade > d*(row.fade-elapsed):
                raise ValueError
        elif d > 10000:
            raise ValueError
    return Layer(row, cursor, fraction, _pair(levels))


def _trace(words):
    trace = {}
    for token in words:
        key, value = token.split("=")
        if key in trace:
            raise ValueError
        if key in ("value", "base", "underlying", "priority", "age_ms"):
            _num(value, {"priority": 255, "age_ms": r.MAX64}.get(key, 65535))
        elif key in ("trim", "adjust"):
            if len(value) > 6 or str(signed(value)) != value:
                raise ValueError
        elif key in ("release", "returning", "adjust_release"):
            if value not in ("true", "false"):
                raise ValueError
        elif key == "mode":
            if value not in ("HTP", "LTP", "SUPER", "SWAP"):
                raise ValueError
        elif key == "rise_ms":
            n, d = value.split("/")
            if not _num(n, 10000) < _num(d, 10000):
                raise ValueError
        elif key in ("owner", "adjust_owner", "underlying_owner"):
            check_owner(value, adjustment=key == "adjust_owner")
        else:
            raise ValueError
        trace[key] = value
    if not {"owner", "value"} <= trace.keys():
        raise ValueError
    return trace


def _dmx(text, target, level):
    universe, coarse, hi, fine, lo = text.split(":")
    if universe != str(target.downstream):
        raise ValueError
    if coarse == "-":
        if target.attr != "DIM" or target.width != 1 or (hi, fine, lo) != ("-", "-", "-"):
            raise ValueError
        return target.downstream, None, None
    first = _num(coarse, 512, 1), _num(hi, 255)
    if target.width == 1:
        if first[1] != (level+128)//257 or (fine, lo) != ("-", "-"):
            raise ValueError
        return target.downstream, first, None
    second = _num(fine, 512, 1), _num(lo, 255)
    if first[0] == second[0] or first[1]*256+second[1] != level:
        raise ValueError
    return target.downstream, first, second


def parse_mix(msg, tag, page, target):
    """Valider le cliché et recouper la configuration visible, jamais les âges de deux instants."""
    if len(msg) > 24576 or not msg.isascii() or not msg.isprintable():
        raise ValueError
    words = msg.split(" ")
    if (len(words) < 14 or words[:3] != ["OK", "ROUTEMIX", f"#{tag}"]
            or words[-1] != f"revision={page.revision}" or target.proto == "VIDEO"
            or not all(word.startswith(name+"=") for word, name in
                       zip(words[3:7], ("now", "bus", "dmx", "count")))):
        raise ValueError
    now = _num(words[3][4:], r.MAX64)
    bus = _pair(words[4][4:])
    count = _num(words[6][6:], min(page.total, 64), 1)
    if words[7+count:10+count] != ["TRACE", str(target.fixture), target.attr]:
        raise ValueError
    trace = _trace(words[10+count:-1])
    dmx = _dmx(words[5][4:], target, int(trace["value"]))
    layers = tuple(_layer(word, target, now) for word in words[7:7+count])
    seen = set()
    previous = None
    level = bus[0] if bus else None
    for i, layer in enumerate(layers):
        row = layer.route
        key = row.key
        order = (1, row.rank, row.priority, key) if layer.weight else (0, key)
        if (key in seen or previous and order <= previous
                or row.owner and (i != count-1 or not bus)):
            raise ValueError
        seen.add(key)
        previous = order
        if bus and layer.weight:
            n, d = layer.weight
            after = (row.value*n + level*(d-n) + d//2)//d
            if layer.levels != (level, after):
                raise ValueError
            level = after
        elif layer.levels:
            raise ValueError
    if bus and level != bus[1] or not bus and trace.get("mode", "SUPER") != "SUPER":
        raise ValueError
    # Une cible peut chevaucher plusieurs pages. Refuser aussi les trous ou
    # ajouts impossibles sur la page déjà reçue à cette révision.
    if target.key not in page.rows:
        raise ValueError
    start, end = next(iter(page.rows)), next(reversed(page.rows))
    if (sum(k < start for k in seen) > page.start
            or sum(k > end for k in seen) > page.total-page.start-len(page.rows)):
        raise ValueError
    actual = {l.route.key: l.route.setup for l in layers if start <= l.route.key <= end}
    visible = {k: row.setup for k, row in page.rows.items() if k[:3] == target.key[:3]}
    if target.key not in actual or actual != visible:
        raise ValueError
    owner = trace["owner"].split("+")[0]
    last = layers[-1].route
    video = f"VIDEO:{last.proto}:{last.source}"
    hidden = trace.get("underlying_owner", "").split("+")[0]
    if (owner.startswith("VIDEO:") != last.owner or last.owner and owner != video
            or hidden.startswith("VIDEO:") and hidden != video):
        raise ValueError
    if ("age_ms" in trace and trace["age_ms"] != str(last.age)
            or "returning" in trace and (trace["returning"] == "true") != (last.state == "RETURN")):
        raise ValueError
    return Mix(now, bus, dmx, layers, trace)


def _pair_text(pair, separator=" → "):
    return f"{pair[0]}{separator}{pair[1]}" if pair else "—"


def _address(dmx):
    universe, coarse, fine = dmx
    if not coarse:
        return f"U{universe} · DIM virtuel, sans canal propre"
    channels = "   ".join(f"{label} {pair[0]} = {pair[1]}" for label, pair in
                          (("gros", coarse), ("fin", fine)) if pair)
    return f"U{universe}   {channels}"


def _name(row):
    return row.label if row.proto != "SACN" else f"sACN …{row.source[-6:]}"


class RouteMix:
    """La page ROUTES peut se rafraîchir indépendamment de la fiche."""
    def __init__(self, view):
        self.view = view
        self.target = view.selected
        self.revision = view.page.revision
        self.tag = self.sample = self.timer = None
        self.win = tk.Toplevel(view.win, bg=r.BG, padx=12, pady=9)
        self.win.title("GrandFA   /   Mélange des entrées")
        self.win.geometry("930x550")
        self.win.minsize(840, 496)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Escape>", self.close)
        self.win.bind("<Destroy>", self._destroyed, add="+")
        top = r._row(self.win)
        r._label(top, f"ID {self.target.fixture} · {self.target.attr}", r.INK, -17).pack(side="left")
        r._label(top, f"Rév. {self.revision}", r.DIM, -14).pack(side="left", padx=16)
        r._button(top, "Fermer", self.close).pack_configure(side="right")
        self.read_button = r._button(top, "Actualiser le mélange", self.read)
        self.read_button.pack_configure(side="right")
        self.status = self._line(r.GOLD)
        self.bus = self._line(r.INK)
        self.output = self._line(r.INK)
        self.dmx = self._line(r.INK)
        self.trace = tk.StringVar(self.win)
        row = r._row(self.win)
        r._label(row, "TRACE", r.DIM, -13).pack(side="left", padx=(0, 8))
        self.raw = ttk.Entry(row, state="readonly", textvariable=self.trace, exportselection=False)
        self.raw.pack(fill="x", expand=True)
        self.legend = self._line(r.DIM)
        self.detail = self._line(r.INK, height=4, side="bottom")
        box = r._row(self.win)
        box.pack_configure(fill="both", expand=True)
        columns = (("Source", 128), ("Entrée", 94), ("Rang", 55), ("Prio.", 52), ("État", 84),
                   ("Niveau", 73), ("Poids", 145), ("Avant → après", 128))
        self.table = ttk.Treeview(box, columns=[k for k, _ in columns], show="headings",
                                  selectmode="browse", height=3, style="Routes.Treeview")
        for key, width in columns:
            self.table.heading(key, text=key)
            self.table.column(key, anchor="center", width=width)
        bar = ttk.Scrollbar(box, command=self.table.yview)
        bar.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=bar.set)
        self.table.pack(fill="both", expand=True)
        self.table.bind("<<TreeviewSelect>>", self.inspect)

    def _line(self, color, text="", height=1, side="top"):
        label = r._label(self.win, text, color, -14, height=height, width=1, anchor="w", justify="left")
        label.pack(fill="x", side=side, pady=2)
        return label

    def _destroyed(self, event):
        if event.widget is self.win:
            self.close(destroy=False)

    def _stop(self):
        if self.timer:
            self.win.after_cancel(self.timer)
            self.timer = None

    def close(self, _=None, *, destroy=True):
        if self.view.mix is self:
            self.view.mix = None
            self._stop()
            self.tag = self.sample = None
            if destroy:
                self.win.destroy()

    def sync(self):
        v = self.view
        if (v.mix is not self or not v._mix_target() or v.page.revision != self.revision
                or v.selected.setup != self.target.setup):
            self.close()
            return False
        self.read_button.state(["disabled" if self.tag or not v.fresh else "!disabled"])
        return True

    def _clear(self, message):
        self._stop()
        self.tag = self.sample = None
        self.status.configure(text=message, fg=r.GOLD)
        for item in (self.bus, self.output, self.dmx, self.legend, self.detail):
            item.configure(text="")
        self.trace.set("")
        self.table.delete(*self.table.get_children())
        return self.sync()

    def read(self):
        if not self.sync() or self.tag or not self.view.fresh:
            return
        if not self._clear("Lecture ponctuelle du moteur…"):
            return
        self.tag = (next(r.REQUESTS)-1) % r.MAX64 + 1
        self.sent = r.time.monotonic()
        self.timer = self.win.after(3000, self.expire)
        self.read_button.state(["disabled"])
        self.view.desk.dispatch(f"ROUTEMIX {self.tag} {self.revision} {self.target.fixture} {self.target.attr}")

    def expire(self):
        if self.tag and self.sync():
            self._clear("Délai dépassé. Aucune relance automatique.")

    def _past(self):
        self._stop()
        if self.sample and self.sync():
            self.status.configure(text=f"Historique à {self.sample.now} ms · Actualiser pour reprendre une mesure.",
                                  fg=r.GOLD)

    def receive(self, message, fields):
        if not self.tag or fields[2:3] != [f"#{self.tag}"] or not self.sync():
            return False
        elapsed = r.time.monotonic()-self.sent
        if not 0 <= elapsed < 3:
            self.expire()
            return True
        if fields[0] == "ERR":
            self._clear("Lecture refusée · " + " ".join(fields[3:])[:85])
            return True
        try:
            sample = parse_mix(message, self.tag, self.view.page, self.target)
        except ValueError:
            self._clear("Relevé incohérent. Actualiser les entrées et vérifier la cible.")
            return True
        self._stop()
        self.tag = None
        self.sample = sample
        self.status.configure(text=f"Mesure figée à {sample.now} ms · Sources   {len(sample.layers)}",
                              fg=r.DIM)
        self._display()
        if elapsed >= 1.6:
            self._past()
        else:
            self.timer = self.win.after(max(1, int(1600-1000*elapsed)), self._past)
        self.sync()
        return True

    def _display(self):
        sample = self.sample
        top = sample.top
        if not sample.bus:
            text = "Bus ignoré par SUPER"
            self.legend.configure(text="Sources classées par priorité. SUPER écarte leurs niveaux et leurs poids.")
        else:
            text = "Bus " + _pair_text(sample.bus)
            self.legend.configure(text="Poids appliqués du haut vers le bas. Leur somme peut dépasser 1.")
        if top:
            text += f"   ·   En tête   {top.label}"
            if not top.owner:
                text += "   ·   sans la main"
        else:
            text += "   ·   Aucune source active"
        self.bus.configure(text=text)
        trace = sample.trace
        self.output.configure(text=f"Sortie calculée   {trace['value']}   ·   Propriétaire   {trace['owner']}")
        self.dmx.configure(text="Octets calculés   " + _address(sample.dmx))
        self.trace.set(" ".join(f"{key}={value}" for key, value in trace.items()))
        self.raw.xview_moveto(0)
        for i, layer in enumerate(sample.layers):
            row = layer.route
            values = (_name(row), f"{row.upstream}:{row.slot}", row.rank,
                      "—" if row.priority is None else row.priority, r.STATES[row.state],
                      "—" if row.value is None else row.value,
                      _pair_text(layer.weight, "/"), _pair_text(layer.levels))
            self.table.insert("", "end", iid=str(i), values=values)
            if row.key == self.target.key:
                chosen = str(i)
        self.table.selection_set(chosen)
        self.table.focus(chosen)
        self.table.see(chosen)
        self.inspect()

    def inspect(self, _=None):
        if not self.sample:
            return
        selected = self.table.selection()
        if not selected:
            self.detail.configure(text="")
            return
        layer = self.sample.layers[int(selected[0])]
        row = layer.route
        origin = f"{row.label}   ·   {row.width*8} bits   ·   maintien {row.hold} ms   ·   retour {row.fade} ms"
        packet = "Aucun niveau reçu"
        if row.at is not None:
            age = "horloge incohérente" if row.age is None else f"âge du niveau {row.age} ms"
            seq = "sans compteur" if row.proto == "ARTNET" and row.seq == 0 else row.seq
            packet = f"Repère ROUTES   {seq} à {row.at} ms   ·   {age}"
        cursor = "sans compteur USB" if row.proto == "USB" else "aucun"
        if layer.cursor:
            seq, stamp = layer.cursor
            mark = "sans compteur" if row.proto == "ARTNET" and seq == 0 else seq
            cursor = f"{mark} à {stamp} ms"
        state = r.STATES[row.state] + (" · "+r.REASONS[row.reason] if row.reason != "-" else "")
        self.detail.configure(text=f"{origin}\n{packet}\nCurseur d’ordre   {cursor}   ·   {state}\n"
                                   f"Poids   {_pair_text(layer.weight, '/')}   ·   Avant → après   {_pair_text(layer.levels)}")
