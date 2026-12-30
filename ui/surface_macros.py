"""Grille de macros et Xkeys. Aucune exécution sans aperçu puis accord explicite."""
from dataclasses import dataclass
import math
import time
import tkinter as tk
from tkinter import ttk

if __package__:
    from . import desk_prompt as simpledialog
    from . import action_diff as diff, action_editor as editor, surface_paint as paint
else:
    import desk_prompt as simpledialog
    import action_diff as diff
    import action_editor as editor
    import surface_paint as paint


@dataclass(frozen=True)
class Shortcut:
    number: int
    caption: str
    detail: str
    tip: str
    key: str
    enabled: bool
    selected: bool


# L'ordre des numéros de touche diffère de celui des deux rangs à l'écran.
SLOTS = {code: i for i, code in enumerate((*range(291, 299), *range(191, 199)))}
COUNT = len(SLOTS)
LAST = 65535


class MacroPool:
    def __init__(self, v):
        self.v = v
        self.base = 1
        self.epoch = 0
        self.window = None
        self.reset()

    def _close(self):
        if self.window is not None:
            frame, self.window = self.window, None
            if self.v.modal == "macro":
                self.v.modal = None
            if frame.winfo_exists():
                frame.destroy()
                if self.v.active and not self.v.desk.closing:
                    self.v.canvas.focus_set()

    def reset(self):
        self._close()
        self.epoch += 1
        self.origin = self.pending = self.plan = self.page = None
        self.pages = {}
        self.ready = self.failed = False
        self.until = 0

    def cancel(self):
        """Abandonner un aperçu, y compris pendant la relecture ou le contrôle."""
        if self.page is not None or (self.pending and self.pending.ident and self.pending.kind == "VIEW"):
            self._close()
            self.pending = self.plan = self.page = None
            self.epoch += 1
            self.v.request()

    def _context(self):
        v = self.v
        if not v.live or not (v.keys or v.screen.uses("macro") or v.screen.uses("xkeys")):
            return None
        d = v.data
        return (v.desk.proc, v.context(), d.revision, d.blind, d.selected, d.first, self.base)

    def _valid(self):
        return (self.origin is not None and self.origin == self._context()
                and self.v.modal == ("macro" if self.window is not None else None))

    def _error(self, reason):
        self.reset()
        self.origin = self._context()
        self.failed = True
        self.v.reject(reason)
        self.v.request()

    def _missing(self):
        """ACTIONVIEW pagine des objets triés, les Xkeys des numéros avec leurs trous."""
        if not self.pages:
            return 0
        total = self.pages[0].total
        for n in range(self.base, min(self.base + COUNT, LAST + 1)):
            low, high = 0, (total - 1) // editor.PAGE
            for page in self.pages.values():
                if not page.rows:
                    return None
                if n < min(page.rows):
                    high = min(high, page.start // editor.PAGE - 1)
                elif n > max(page.rows):
                    low = max(low, page.start // editor.PAGE + 1)
                else:
                    break
            else:
                if low <= high:
                    # Le n-ième objet ne peut avoir un numéro inférieur à n.
                    high = min(high, (n - 1) // editor.PAGE)
                    if low <= high:
                        return ((low + high) // 2) * editor.PAGE
        return None

    def _issue(self, kind, ident=0, start=0):
        tag = next(diff.TAGS if kind == "DIFF" else editor.TAGS)
        self.pending = editor.Request(kind, tag, ident, start, self.plan)
        self.deadline = time.monotonic() + 10
        try:
            if kind == "VIEW":
                line = f"ACTIONVIEW {ident} {start} {tag}"
                send = self.v.desk.dispatch if ident else self.v.desk.poll_display
            elif kind == "DIFF":
                view = diff.View(self.v.universe, 0, "PROGRAMMER")
                self.comparison = diff.Request(tag, self.plan, view, self.page.blind)
                line, send = self.comparison.command(), self.v.desk.dispatch
            else:
                line = f"ACTION{kind} {self.plan.revision} {tag} {self.plan.command}"
                send = self.v.send if kind == "EDIT" else self.v.desk.dispatch
            if send(line) is False:
                raise OSError
        except (OSError, ValueError):
            self._error("Envoi impossible. Vérifier l’état avant de reprendre.")
        self.v.request()

    def tick(self, now):
        if self.pending and now >= self.deadline:
            self._error("Délai dépassé. Vérifier l’état avant de reprendre.")
            return
        if self.pending and self.pending.kind == "EDIT":
            return  # L'envoi provoque lui-même une relecture de SURFACE.
        current = self._context()
        if current != self.origin:
            reviewing = self.window is not None
            self.reset()
            self.origin = current
            if reviewing:
                self.v.reject("Contexte modifié. Reprendre l’aperçu.")
            self.v.request()
        if self.window is not None and (now >= self.until or not self._valid()):
            self.cancel()
            self.v.reject("Aperçu expiré. Relire la macro.")
        if current is not None and not (self.v.modal or self.pending or self.ready or self.failed):
            self._issue("VIEW", start=self._missing())

    def _read(self, request, fields):
        page = editor.action_page(fields, request.ident, request.start)
        data = self.v.data
        if ((page.revision, page.blind, page.selection, next(iter(page.ids), 0))
                != (data.revision, data.blind, data.selected, data.first)):
            raise ValueError("Le contexte a changé. Relire les macros.")
        for other in self.pages.values():
            if (page.total != other.total or page.ids != other.ids
                    or (page.start == other.start and page.rows != other.rows)
                    or (page.start < other.start and max(page.rows) >= min(other.rows))
                    or (page.start > other.start and min(page.rows) <= max(other.rows))):
                raise ValueError("Index des macros incohérent.")
        if not page.ident:
            self.pages[page.start] = page
            self.ready = self._missing() is None
            if self.ready:
                self.epoch += 1
        else:
            if not page.body or page.ident not in page.rows or page.blind:
                raise ValueError("Macro indisponible. Consulter l’Atelier.")
            self.page = page
            self.plan = editor.Plan("RUN", page.ident, page.body, page.revision, self.epoch)
            self._issue("DIFF")

    def receive(self, line):
        request = self.pending
        if not request:
            return False
        verb = "ACTION" + request.kind
        ack = request.kind == "EDIT"
        head = line.split(" ", 4)
        tag = f"#{request.tag}"
        if ack and head[:4] == ["OK", "RUN", verb, tag]:
            self.reset()
            self.v.request()
            return False  # Le bureau doit observer le journal et l'autosauvegarde.
        if head[:3] not in (["OK", verb, tag], ["ERR", verb, tag]):
            return False
        if ack:
            self.reset()
            self.v.request()
            return False
        self.pending = None
        try:
            now = time.monotonic()
            if not self._valid() or now >= self.deadline:
                raise ValueError("La cible a changé ou le délai est dépassé.")
            if len(line) > 12000 or not line.isprintable() or head[0] != "OK":
                raise ValueError("Opération refusée. Vérifier la macro dans l’Atelier.")
            if request.kind == "VIEW":
                self._read(request, line.split(" ")[3:])
            elif request.kind == "DIFF":
                frame = self.comparison.parse(line)
                self.until = now + editor.TTL
                self._review(self.plan, frame)
            elif request.kind == "CHECK":
                if (now >= self.until or self.window is None or request.plan is not self.plan
                        or self.plan.epoch != self.epoch):
                    raise ValueError("Accord expiré. Reprendre l’aperçu.")
                editor.check_reply(line.split(" ")[3:], self.plan, self.page)
                self._close()
                self.page = None
                self._issue("EDIT")
        except (ValueError, tk.TclError) as exc:
            self._error(str(exc))
        self.v.request()
        return True

    def _approve(self, plan):
        if plan is not self.plan or self.window is None or self.pending:
            return
        if not self._valid() or time.monotonic() >= self.until:
            self.cancel()
            self.v.reject("Cible modifiée ou aperçu expiré. Reprendre l’aperçu.")
            return
        self.run.state(["disabled"])
        self._issue("CHECK")

    def _editor(self, number=0):
        d = self.v.desk
        fresh = d.action_editor is None
        d.open_action_editor()
        if number and fresh and d.action_editor is not None:
            d.action_editor.target.set(str(number))
            d.action_editor.mode.set(next(k for k, op in editor.MODES.items() if op == "MACRO"))

    def _edit_review(self, plan):
        if self.plan is plan and self.window is not None and not self.pending:
            self.cancel()
            self._editor(plan.ident)

    def _review(self, plan, frame):
        v, page = self.v, self.page
        if v.root.grab_current() is not None:
            raise ValueError("Terminer le dialogue ouvert avant de relire la macro.")
        self.window = panel = tk.Frame(v.root, bg=paint.DARK, highlightthickness=2,
                                        highlightbackground=paint.YELLOW, padx=16, pady=12)
        v.modal = "macro"
        panel.place(relx=.5, rely=.5, relwidth=.78, relheight=.78, anchor="center")
        panel.lift()
        title = f"Macro {plan.ident}    /    Aperçu hors ligne    ·    Univers {v.universe}    ·    R{plan.revision}"
        tk.Label(panel, text=title, bg=paint.DARK, fg=paint.YELLOW,
                 font=(paint.FAMILY, -17, "bold")).pack(anchor="w", pady=(0, 8))
        buttons = tk.Frame(panel, bg=paint.DARK)
        buttons.pack(side="bottom", fill="x", pady=(9, 0))
        stop = ttk.Button(buttons, text="Annuler", command=self.cancel)
        stop.pack(side="left")
        ttk.Button(buttons, text="Atelier…", command=lambda: self._edit_review(plan)).pack(side="left", padx=8)
        self.run = ttk.Button(buttons, text=f"Exécuter la macro {plan.ident}",
                              command=lambda: self._approve(plan))
        self.run.pack(side="right")
        text = tk.Text(panel, bg=paint.EMPTY, fg=paint.WHITE, wrap="word", padx=10, pady=8,
                       relief="flat", font=(paint.MONO, -14), width=1, height=1)
        bar = ttk.Scrollbar(panel, orient="vertical", command=text.yview)
        bar.pack(side="right", fill="y")
        text.configure(yscrollcommand=bar.set)
        text.pack(fill="both", expand=True)
        ids = ", ".join(map(str, page.ids)) or "—"
        if page.selection > len(page.ids):
            ids += "…"
        text.tag_configure("header", foreground=paint.CYAN)
        text.tag_configure("impact", foreground=paint.YELLOW)
        text.insert("end", editor._impact(plan, page.blind, True) + "\n\n", "impact")
        text.insert("end", f"Sélection initiale ({page.selection})   {ids}\n\n", "header")
        for i, step in enumerate(plan.body.split(" ; "), 1):
            text.insert("end", f"{i:>2}    {step}\n")
        text.insert("end", f"\nProgrammeur à 0 ms    ·    {len(frame.changes)} canaux modifiés\n", "header")
        text.insert("end", "Cet aperçu se limite à un univers. Les autres univers, la sélection et les "
                           "mémoires peuvent aussi changer. Le rendu en direct peut différer.\n\n")
        for slot in frame.changes:
            before, after, delta = frame.values(slot)
            text.insert("end", f"{v.universe}.{slot:03}      {before:3}  →  {after:3}    ({delta:+})\n")
        text.configure(state="disabled")
        panel.grab_set()
        stop.focus_set()

    def _source(self, n):
        return next((page for page in self.pages.values() if n in page.rows), None)

    def _cell(self, n):
        if n > LAST:
            return Shortcut(0, "", "", "", "", False, False)
        if self.failed or not self.ready or not self._valid():
            label = "Relire" if self.failed else "Lecture"
            return Shortcut(n, "", label, f"Macro {n} · {label}", "", False, False)
        page = self._source(n)
        if not page:
            return Shortcut(n, "", "Libre", f"Préparer la macro {n} dans l’Atelier", "", False, False)
        steps, width = page.rows[n]
        selected = bool((self.pending and self.pending.ident == n) or (self.plan and self.plan.ident == n))
        enabled = not (page.blind or self.pending or self.window)
        detail = "Aveugle" if page.blind else f"{steps} action" + ("s" if steps > 1 else "")
        tip = f"Macro {n} · {detail} · {width} octets · " + ("Atelier" if page.blind else "aperçu avant exécution")
        return Shortcut(n, f"Macro {n}", detail, tip, f"xkey:read:{self.epoch}:{n}" if enabled else "",
                        enabled, selected)

    def shortcut(self, code):
        """Lecture sans effet. Conserver la clé affichée jusqu'au relâchement."""
        return self._cell(self.base + SLOTS[code])

    def _move(self, n):
        if not 1 <= n <= LAST:
            return
        pages = self.pages if self._valid() and not self.failed else {}
        self.reset()
        self.base = n
        self.origin = self._context()
        # Borner le cache même après de nombreux sauts entre des numéros éloignés.
        self.pages = pages if len(pages) <= 16 else {0: pages[0]}
        self.ready = self._missing() is None
        self.v.request()

    def action(self, key):
        if not key or not key.startswith("xkey:"):
            return False
        if self.v.modal or self.pending:
            return True
        if key == "xkey:editor":
            self._editor()
        elif key == "xkey:retry":
            self.reset()
            self.v.request()
        elif key == "xkey:seek":
            n = simpledialog.askinteger("Macros", "Premier numéro à afficher", parent=self.v.root,
                                        initialvalue=self.base, minvalue=1, maxvalue=LAST)
            if n and self._context() is not None:
                self._move(n)
        elif self._valid():
            parts = key.split(":")
            if (len(parts) != 4 or parts[2] != str(self.epoch) or not 1 <= len(parts[3]) <= 5
                    or not parts[3].isascii() or not parts[3].isdecimal()):
                return True
            verb, n = parts[1], int(parts[3])
            if verb in ("next", "prev") and 1 <= n <= COUNT:
                self._move(self.base + n if verb == "next" else max(1, self.base - n))
            elif self.ready and self.base <= n < min(LAST+1, self.base + COUNT):
                if verb == "edit":
                    self._editor(n)
                elif key == self._cell(n).key:
                    self._issue("VIEW", n, self._source(n).start)
        return True

    def draw(self, p, box):
        x, y, right, bottom = box
        s = p.scale
        w, h = right - x, bottom - y
        p.box(*box, paint.BLACK)
        if w < 80*s or h < 54*s:
            p.button(box, "xkey:editor", "Macros", edge=paint.CYAN, tip="Atelier de macros")
            return
        head = min(round(30*s), h*.39)
        columns = max(1, min(COUNT, round(w/(84*s))))
        rows = max(1, min(math.ceil(COUNT/columns), round((h-head)/(70*s))))
        if columns * rows < COUNT and w / math.ceil(COUNT/rows) >= 63*s:
            columns = math.ceil(COUNT/rows)
        count = min(COUNT, columns*rows)
        width, height = w/columns, min((h-head)/rows, 120*s)
        last = min(LAST, self.base + count - 1)
        arrow = min(37*s, w*.21)
        seek = min(110*s, (w-2*arrow)*.57)
        edge = right - 2*arrow - seek
        title = "Relire" if self.failed else "Macros"
        p.button((x, y, edge, y+head), "xkey:retry" if self.failed else "xkey:editor",
                 title, size=13, bg=paint.BAR, edge=paint.RED if self.failed else paint.CYAN,
                 tip="Actualiser les macros" if self.failed else "Atelier de macros")
        p.button((edge, y, edge+seek, y+head), "xkey:seek",
                 f"{self.base}–{last}" if seek > 55*s else str(self.base), size=12,
                 tip="Choisir le premier numéro de macro")
        for i, (key, name, available) in enumerate((("prev", "‹", self.base > 1), ("next", "›", last < LAST))):
            l = right - (2-i)*arrow
            p.button((l, y, l+arrow, y+head), f"xkey:{key}:{self.epoch}:{count}" if available else "",
                     name, size=18, fg=paint.WHITE if available else paint.DIM)
        for i in range(columns * rows):
            l, t = x + (i % columns)*width, y + head + (i // columns)*height
            a, b = l + width, t + height
            cell = self._cell(self.base + i) if i < count else None
            if not cell or not cell.number:
                p.bevel(l+1, t+1, a-1, b-1, paint.EMPTY, 3, paint.DARK)
                continue
            used = bool(cell.caption)
            fill = paint.SELECT if cell.selected else "#323237" if used else paint.EMPTY
            line = paint.YELLOW if cell.selected else "#3b3b41" if used else paint.DARK
            p.bevel(l+1, t+1, a-1, b-1, fill, 3, line)
            color = paint.YELLOW if cell.selected else paint.WHITE if used else paint.DIM
            p.txt(l+6*s, t+min(12*s, height*.28), cell.number, color, 12, "w", True, width-12*s)
            if used:
                p.box(l+4, t+1, a-4, t+3, paint.YELLOW if cell.selected else paint.CYAN)
            p.txt((l+a)/2, t+height*.67, cell.detail, paint.SOFT if used else paint.DIM, 12, width=width-6*s)
            action = cell.key
            if not action and self.ready and self._valid() and not (self.pending or self.window):
                action = f"xkey:edit:{self.epoch}:{cell.number}"
            p.region(action, (l, t, a, b), cell.tip)
