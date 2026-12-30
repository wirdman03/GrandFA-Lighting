"""Remplacement de modes sans modification des ID. Le moteur tranche la compatibilité."""
from functools import lru_cache
import tkinter as tk
from tkinter import ttk
from typing import NamedTuple

if __package__:
    from . import profiles
    from .patchbay import BG, PANEL, FIELD, DIM, INK, GOLD, LIVE, ERROR, CUSTOM, ModeEditor, table
    from .patch_bulk import KEEP, MODES, PatchBulk, choose, place
else:
    import profiles
    from patchbay import BG, PANEL, FIELD, DIM, INK, GOLD, LIVE, ERROR, CUSTOM, ModeEditor, table
    from patch_bulk import KEEP, MODES, PatchBulk, choose, place


CURRENT = "Mode actuel"
PLACEMENTS = (KEEP, *MODES[:2])


def mapping(token):
    """Un DIM virtuel ne revendique aucun octet dans l'univers."""
    attrs = profiles.parse(token)
    if "DIM" not in attrs and profiles.ADDITIVE.intersection(attrs):
        attrs["DIM"] = ()
    return attrs


class Attribute(NamedTuple):
    name: str
    before: tuple | None
    after: tuple | None

    @property
    def kind(self):
        if self.after is None:
            return "missing"
        if (self.before == ()) != (self.after == ()):
            return "virtual"
        if self.before is None:
            return "added"
        if len(self.before) > len(self.after):
            return "loss"
        if len(self.before) < len(self.after):
            return "gain"
        return "moved" if self.before != self.after else "kept"

    @property
    def bits(self):
        def label(offsets):
            if offsets is None:
                return "—"
            if not offsets:
                return "virt."
            return str(len(offsets)*8)
        a, b = label(self.before), label(self.after)
        return a if a == b else a+" → "+b


@lru_cache(maxsize=256)
def compare(before, after):
    src, dst = mapping(before), mapping(after)
    deltas = [Attribute(name, src.get(name), dst.get(name))
              for name in profiles.ATTRIBUTES if name in src or name in dst]
    order = ("missing", "virtual", "loss", "added", "gain", "moved", "kept")
    return tuple(sorted(deltas, key=lambda d: order.index(d.kind)))


class Replacement(NamedTuple):
    rows: tuple
    changes: tuple
    fixed: dict
    reserved: dict
    proposed: dict
    submitted: tuple
    command: str
    moves: int
    modes: int
    losses: tuple
    additions: int


def prepare(scan, source, selection, mode, universe, start, last, exclusions, target, frozen=()):
    """Préparer exactement la chaîne qui sera vérifiée puis confirmée."""
    if scan.revision is None or not scan.scene_done or scan.route_cursor is not None:
        raise ValueError("Terminer la lecture du patch et des routes.")
    if mode not in PLACEMENTS:
        raise ValueError("Choisir une règle d’adressage.")
    ids = choose(scan, source, selection)
    overrides = dict(frozen)
    outside = overrides.keys() - ids
    if outside:
        raise ValueError(f"ID {min(outside)} figé hors du lot. Inclure cet ID ou libérer les modes figés.")
    replacements = {}
    for ident in sorted(ids):
        token = overrides.get(ident, target)
        if token == CURRENT:
            token = scan.fixtures[ident].token
        profiles.span(token)  # grammaire fermée, aucune métadonnée ou commande libre
        replacements[ident] = token
    result = place(scan, ids, mode, universe, start, last, exclusions, replacements)
    command = "PROFILESET " + " ".join(":".join(g.parts(False)) for g in result.changes)
    if len(command.encode("ascii")) > 60000:
        raise ValueError("Le lot dépasse 60 000 octets. Réduire le nombre d’ID ou choisir un mode plus court.")
    moves = modes = additions = 0
    losses = []
    for g in result.changes:
        f = scan.fixtures[g.ident]
        moves += (f.universe, f.start) != (g.universe, g.start)
        modes += f.token != g.token
        for attr in compare(f.token, g.token):
            if attr.kind == "loss":
                losses.append((g.ident, attr.name))
            if attr.kind == "added":
                additions += 1
    return Replacement(*result, command, moves, modes, tuple(losses), additions)


def offsets(values, start=1):
    if values is None:
        return "—"
    if not values:
        return "Virtuel"
    return " + ".join(f"{start+n-1:03}" for n in values)


def short(token):
    return token if token in profiles.BUILTINS else "Perso."


def holes(token):
    return profiles.span(token) - sum(len(v) for v in profiles.parse(token).values())


def amount(value, word):
    return f"{value} {word}" + ("s" if value > 1 else "")


class PatchProfiles(PatchBulk):
    """Une vue sœur de Lots, avec ses propres lectures et un seul PATCHEDIT."""
    verb = "PROFILESET"
    owner_key = "profiles"
    title = "Remplacer les modes"
    heading = "PATCH   /   MODES"
    modes = PLACEMENTS
    action = "Remplacement"
    result = "modifiés"
    instruction = ("Choisir les ID en haut et le mode commun. Figer des lignes pour leur garder une cible "
                   "différente. Vérifier pour limiter l’aperçu au lot.")

    def extra_controls(self, line, label, button, choice):
        self.editor = self.review = None
        self.frozen = {}
        self.profile = tk.StringVar(self.win, CURRENT)
        self.custom = self.patch.custom
        self.fields.append(self.profile)
        row = line(PANEL)
        label(row, "Mode commun")
        self.choice = choice(row, self.profile, (CURRENT, *profiles.BUILTINS, CUSTOM), 14)
        self.personalize = button(row, "Personnaliser…", self.edit_mode)
        self.copy = button(row, "Copier un mode", self.copy_mode)
        self.freeze = button(row, "Figer les lignes", self.freeze_rows)
        self.release = button(row, "Tout libérer", self.unfreeze)
        self.previous = None
        self.attr_key = None

    def build(self):
        super().build()
        self.win.geometry("978x608")
        self.win.minsize(914, 584)
        self.functions = ttk.Button(self.reload.master, text="Fonctions GDTF…", command=self.compare_functions)
        self.functions.pack(side="right", before=self.reload, padx=4)
        self.summary.configure(width=1)
        self.summary.pack_configure(fill="x", expand=True)
        self.strip.configure(height=58)
        self.hint.configure(wraplength=454)
        self.next_loss_button = ttk.Button(self.legend.master, text="Baisse suivante", command=self.next_loss)
        self.adjust()

    def build_table(self, middle):
        style = ttk.Style(self.win)
        style.configure("Modes.Treeview", rowheight=27, font=("Helvetica", -13))
        style.configure("Modes.Treeview.Heading", font=("Helvetica", -12, "bold"))
        # Les deux ascenseurs restent indépendants sur un lot de 1 024 lignes.
        middle.columnconfigure(0, weight=3)
        middle.columnconfigure(1, weight=2)
        middle.rowconfigure(0, weight=1)
        left = tk.Frame(middle, bg=BG)
        right = tk.Frame(middle, bg=BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        right.grid(row=0, column=1, sticky="nsew")
        self.tree = table(left, (
            ("id", "ID", 54), ("mode", "Actuel", 63), ("target", "Cible", 70),
            ("old", "Départ", 78), ("new", "Arrivée", 78), ("span", "Canaux", 82),
            ("status", "Détail", 68)), style="Modes.Treeview", height=3, selectmode="extended")
        self.attrs = table(right, (
            ("attr", "Attribut", 84), ("old", "Avant", 75), ("new", "Après", 75),
            ("bits", "Bits", 69)), style="Modes.Treeview", height=3, selectmode="browse")
        for key, color in (("kept", DIM), ("moved", INK), ("loss", GOLD), ("gain", LIVE),
                           ("missing", ERROR), ("virtual", ERROR), ("added", LIVE), ("import", ERROR)):
            self.attrs.tag_configure(key, foreground=color, background=FIELD if key != "kept" else PANEL)
            self.tree.tag_configure(key, foreground=color, background=FIELD if key != "kept" else PANEL)

    def token(self):
        name = self.profile.get()
        return self.custom if name == CUSTOM else name

    def target(self, fixture):
        token = self.frozen.get(fixture.ident, self.token())
        if token == CURRENT:
            return fixture.token
        try:
            profiles.span(token)
        except ValueError:
            # Une variable Tk invalide ne doit pas empêcher le retrait d’un
            # aperçu. prepare contrôle séparément la saisie avant transmission.
            return fixture.token
        return token

    def values(self):
        return (*super().values(), self.custom, tuple(sorted(self.frozen.items())))

    def adjust(self):
        for entry in self.destination_fields:
            entry.configure(state="disabled" if self.mode.get() == KEEP else "normal",
                            disabledbackground=BG, disabledforeground=DIM)
        self.release.state(["!disabled" if self.frozen and not self.sending() else "disabled"])

    def compare_functions(self):
        if __package__:
            from .gdtf_compat import open_review
        else:
            from gdtf_compat import open_review
        open_review(self)

    def clear_review(self):
        if self.review:
            self.review.close()

    def enable(self):
        super().enable()
        can_read = self.ready and not (self.pending or self.asking or self.editor) and (not self.plan or self.checked)
        self.functions.state(["!disabled" if can_read else "disabled"])
        if not can_read:
            self.clear_review()
        self.adjust()
        for item in (self.copy, self.freeze):
            item.state(["!disabled" if self.ready and not self.plan and not self.asking else "disabled"])
        self.personalize.state(["disabled" if self.sending() or self.asking else "!disabled"])
        if self.editor:
            self.check.state(["disabled"])

    def edit_mode(self):
        if self.sending() or self.asking:
            return
        if self.editor:
            self.editor.win.lift()
            return
        self.cancel()
        token = self.token()
        if token == CURRENT:
            rows = self.tree.selection()
            token = self.scan.fixtures[int(rows[0])].token if len(rows) == 1 else self.custom
        self.editor = ModeEditor(self, token, "Utiliser ce mode")
        self.editor.win.bind("<Destroy>", self.editor_closed, add="+")
        self.enable()

    def editor_closed(self, event):
        if not self.closed and self.editor is None and isinstance(event.widget, tk.Toplevel):
            self.enable()

    def use_mode(self, token):
        if not self.closed and not self.sending():
            profiles.parse(token)
            if token in profiles.BUILTINS:
                self.profile.set(token)
            else:
                self.custom = token
                self.profile.set(CUSTOM)

    def copy_mode(self):
        rows = self.tree.selection()
        if not self.ready or self.plan or len(rows) != 1:
            self.say("Choisir un seul ID dans le tableau pour copier son mode actuel.", GOLD)
            return
        item = self.scan.fixtures[int(rows[0])]
        self.use_mode(item.token)
        self.say(f"Mode de l’ID {item.ident} repris pour les ID du lot sans cible figée.", LIVE)

    def freeze_rows(self):
        if not self.ready or self.plan or self.asking:
            return
        chosen = {int(i) for i in self.tree.selection()}
        if not chosen:
            self.say("Sélectionner les lignes dont le mode doit rester fixé dans ce lot.", GOLD)
            return
        if len(chosen | self.frozen.keys()) > 1024:
            self.say("Maximum 1 024 ID figés dans le lot.", ERROR)
            return
        self.frozen.update(dict.fromkeys(chosen, self.token()))
        self.update_targets()
        self.adjust()
        self.say(f"{amount(len(chosen), 'ID figé')} sur le mode choisi. Le mode commun s’applique aux autres ID du lot. "
                 "Vérifier la sélection en haut.", LIVE)

    def unfreeze(self):
        if self.asking or self.sending() or not self.frozen:
            return
        self.cancel()
        self.frozen.clear()
        self.update_targets()
        self.adjust()
        self.say("Modes figés retirés. Le mode commun s’applique à tout le lot.")

    def edited(self, *_):
        self.clear_review()
        super().edited()
        self.adjust()
        if not self.plan and self.token() != self.previous:
            self.update_targets()

    def update_targets(self):
        self.clear_review()
        self.previous = self.token()
        if self.plan or not self.ready:
            return
        for ident in self.visible:
            item = self.scan.fixtures[ident]
            self.fill_row(item, None, existing=True)
        self.legend.configure(text=f"{amount(len(self.frozen), 'ID figé')} (*)   ·   Simulation locale")
        self.draw()

    def refresh(self, proof=None):
        if self.closed or self.sending():
            return
        self.frozen.clear()
        super().refresh(proof)

    def proposal(self):
        if self.editor:
            raise ValueError("Terminer la personnalisation ou fermer son éditeur.")
        *fields, name, custom, frozen = self.signature
        if name not in (*profiles.BUILTINS, CURRENT, CUSTOM):
            raise ValueError("Choisir un mode du catalogue ou utiliser « Personnaliser… ».")
        return prepare(self.scan, *fields, custom if name == CUSTOM else name, frozen)

    def show_plan(self):
        self.clear_review()
        self.next_loss_button.pack_forget()
        super().show_plan()
        self.previous = self.token()
        if self.plan:
            p = self.plan
            self.legend.configure(text=f"{len(p.changes)} ID   ·   {amount(p.moves, 'déplacement')}   ·   "
                                  f"{amount(p.additions, 'ajout')}   ·   {amount(len(p.losses), 'passage')} "
                                  "de 16 à 8 bits   ·   Canaux absolus",
                                  fg=GOLD if p.losses else INK)
            if p.losses:
                self.next_loss_button.pack(side="right", before=self.legend, padx=4, pady=1, ipady=3)
                self.next_loss(first=True)
        elif self.ready:
            self.legend.configure(text=f"{amount(len(self.frozen), 'ID figé')} (*)   ·   Simulation locale", fg=INK)
        else:
            self.legend.configure(text="Un changement de mode peut modifier les sorties dès son application.", fg=GOLD)

    def next_loss(self, first=False):
        if not self.plan or not self.plan.losses:
            return
        current = self.tree.selection()
        ids = {str(i) for i, _ in self.plan.losses}
        rows = self.tree.get_children()
        start = 0 if first or not current else rows.index(current[0])+1
        iid = next(item for item in rows[start:]+rows[:start] if item in ids)
        self.tree.selection_set(iid)
        self.tree.focus(iid)
        self.tree.see(iid)
        self.draw()

    def browse(self, event=None):
        super().browse(event)
        if not self.plan and self.ready and self.visible:
            iid = str(next(iter(self.visible)))
            self.tree.focus(iid)
            self.tree.selection_set(iid)
            self.draw()

    def add_row(self, f, g):
        self.fill_row(f, g, existing=False)

    def fill_row(self, f, g, existing):
        token = g.token if g else self.target(f)
        before, after = profiles.span(f.token), profiles.span(token)
        info = compare(f.token, token)
        kind = info[0].kind
        if f.ident in self.scan.imported and (f != g if g else f.token != token):
            kind = "import"
        elif kind == "kept" and g and f != g:
            kind = "moved"
        message = {"missing":"Absent", "virtual":"Virtuel", "import":"Import", "loss":"16 → 8",
                   "gain":"8 → 16", "added":"Ajout", "moved":"Modifié", "kept":"="}[kind]
        values = (f.ident, short(f.token), short(token)+("*" if f.ident in self.frozen else ""),
                  f"{f.universe}.{f.start:03}", f"{g.universe}.{g.start:03}" if g else "—",
                  str(before) if before == after else f"{before} → {after}", message)
        if existing:
            self.tree.item(str(f.ident), values=values, tags=(kind,))
        else:
            self.tree.insert("", "end", iid=str(f.ident), values=values, tags=(kind,))

    def draw(self, event=None):
        super().draw(event)
        if self.review and self.tree.selection() != (str(self.review.key[-1].ident),):
            self.clear_review()
        selected = self.tree.selection()
        if not selected:
            self.attr_key = None
            self.attrs.delete(*self.attrs.get_children())
            return
        row = self.tree.focus()
        ident = int(row if row in selected else selected[0])
        f = self.scan.fixtures[ident]
        g = self.arrivals[ident] if self.plan else None
        token = g.token if g else self.target(f)
        key = f, g, token, ident in self.scan.imported
        if key != self.attr_key:
            self.attr_key = key
            self.attrs.delete(*self.attrs.get_children())
            for d in compare(f.token, token):
                self.attrs.insert("", "end", iid=d.name, tags=(d.kind,), values=(
                    d.name, offsets(d.before, f.start if g else 1), offsets(d.after, g.start if g else 1), d.bits))
            self.attrs.yview_moveto(0)
        origin = "Import de scène   ·   " if ident in self.scan.imported else ""
        holes_now, holes_new = holes(f.token), holes(token)
        info = f"ID {ident}   ·   {origin}Trous {holes_now} → {holes_new}"
        if g:
            info += f"   ·   U{f.universe} → U{g.universe}   ·   Bleu fixe   /   Or réservé   /   Vert lot   /   Menthe ID"
        else:
            info += "   ·   Table de droite en positions relatives, octet fort puis fin. Vérifier pour les adresses."
        self.detail.configure(text=info)

    def accept(self, verb, tag, cursor, words):
        super().accept(verb, tag, cursor, words)
        if verb == "PATCHCHECK" and self.checked and self.plan.losses:
            self.say(f"Attention, {amount(len(self.plan.losses), 'passage')} de 16 à 8 bits. "
                     "Examiner les lignes orange et les canaux avant d’appliquer.", GOLD)

    def confirmation(self, scan, plan):
        loss = ""
        if plan.losses:
            ident, attr = plan.losses[0]
            loss = (f"Perte de précision sur {amount(len(plan.losses), 'attribut')} de 16 à 8 bits, "
                    f"dont {attr} de l’ID {ident}.\n\n")
        wheel_attrs = {"GOBO", "GOBO2", "COLOR", "COLOR2", "PRISM"}
        wheels = sum(not wheel_attrs.isdisjoint(mapping(g.token)) for g in plan.changes)
        warning = (f"Roues possibles sur {wheels} ID. Presets et recettes conservent les niveaux. "
                   "Un même code peut changer de fonction. Vérifier les associations dans Plages GDTF "
                   "après remplacement ou annulation.\n\n" if wheels else "")
        return ("Remplacer les modes",
                f"Appliquer le lot à {len(plan.changes)} ID sur la révision {scan.revision} ?\n\n"
                f"{amount(plan.modes, 'changement')} de mode, {amount(plan.moves, 'déplacement')} "
                f"et {amount(plan.additions, 'ajout')} d’attribut. "
                f"{self.mode.get()}.\n\n{loss}{warning}"
                "Les sorties peuvent changer immédiatement, y compris en lecture. Vérifier les modes physiques, "
                "les octets fins et les réglages optiques. Les références restent sur les mêmes ID.\n\n"
                "Une seule annulation pour tout le lot.")

    def close(self):
        self.clear_review()
        if self.editor:
            self.editor.close()
        super().close()
