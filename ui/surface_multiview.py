"""Sept espaces de travail locaux. Le rappel d’un bouton ne vise que ses écrans."""

from copy import copy
from dataclasses import dataclass, replace
import json
from types import MappingProxyType as _freeze

if __package__:
    from . import surface_views as views
else:
    import surface_views as views


MAX_DISPLAYS = 7
MAX_BYTES = views.MAX_BYTES * MAX_DISPLAYS
_IDS = range(1, MAX_DISPLAYS + 1)


def _display(number):
    return views._number(number, MAX_DISPLAYS, "Numéro d’écran")


def _targets(displays):
    if type(displays) not in (list, tuple, set, frozenset, range):
        raise ValueError("Choisir un à sept écrans.")
    result = set()
    for number in displays:
        if _display(number) in result:
            raise ValueError("Écran de destination répété.")
        result.add(number)
    if not result:
        raise ValueError("Choisir au moins un écran.")
    return tuple(sorted(result))


def _single(slots):
    return _freeze({n: _freeze({1: view}) for n, view in slots.items()})


def _primary(groups):
    return _freeze({n: next(iter(group.values())) for n, group in groups.items()})


def _encode(groups):
    if all(tuple(group) == (1,) for group in groups.values()):
        return views._encode(_primary(groups))
    version = views._version(v for group in groups.values() for v in group.values()) + 1
    fine = version > 2
    rows = []
    for slot, group in groups.items():
        displays = [
            {"screen": number, "panes": [views._wire(p,fine) for p in view.panes], **views._view_options(view)}
            for number, view in group.items()
        ]
        rows.append({"slot": slot, "name": next(iter(group.values())).name, "displays": displays})
    doc = {"format": views.FORMAT, "version": version, "views": rows}
    if fine:
        doc["grid"] = 2
    return (json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def _decode(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("Fichier de vues vide ou trop grand.")
    try:
        doc = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=views._unique,
            parse_float=views._invalid,
            parse_constant=views._invalid,
            parse_int=lambda n: int(n) if len(n) <= 10 else views._invalid(n),
        )
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("Fichier de vues illisible.") from None
    if type(doc) is dict and doc.get("version") in (1,3,5,7):
        return _single(views._decode(raw))  # also enforce the original byte limit
    fine = views._grid_doc(doc, 2)
    rows = doc["views"]
    if type(rows) is not list or not 1 <= len(rows) <= views.MAX_SLOTS:
        raise ValueError("Un à dix boutons de vue attendus.")
    groups = {}
    for row in rows:
        views._keys(row, ("slot", "name", "displays"))
        slot = views._slot(row["slot"])
        if slot in groups:
            raise ValueError("Numéro de vue répété.")
        displays = row["displays"]
        if type(displays) is not list or not 1 <= len(displays) <= MAX_DISPLAYS:
            raise ValueError("Un à sept écrans attendus par vue.")
        group = {}
        for display in displays:
            workspace = views._read_workspace(display, ("screen", "panes"), doc["version"] == 8)
            if slot == 2 and workspace:
                raise ValueError("Présentation inattendue pour la vue 2.")
            number = _display(display["screen"])
            if number in group:
                raise ValueError("Écran de destination répété.")
            entries = display["panes"]
            if type(entries) is not list or len(entries) > views.MAX_PANES:
                raise ValueError("Liste de panneaux invalide.")
            panes = []
            for entry in entries:
                panes.append(views._unwire(entry, fine, doc["version"] >= 6, advanced=doc["version"] == 8))
            group[number] = views.View(row["name"], tuple(panes), workspace)
        groups[slot] = _freeze(dict(sorted(group.items())))
    return _freeze(dict(sorted(groups.items())))


@dataclass(frozen=True, slots=True)
class _Desk:
    """All mutable working state is replaced together on a confirmed write."""

    screen: int
    areas: _freeze
    baseline: _freeze
    active: _freeze
    groups: _freeze
    slots: _freeze

    @classmethod
    def blank(cls, groups):
        empty = _freeze({n: () for n in _IDS})
        return cls(1, empty, empty, _freeze({}), groups, _primary(groups))

    def with_groups(self, groups):
        # A changed target or name invalidates the whole button. Keep drafts,
        # even on screens other than the one currently on the console.
        active = dict(self.active)
        baseline = dict(self.baseline)
        for number, slot in self.active.items():
            group = groups.get(slot, {})
            if group != self.groups[slot]:
                del active[number]
                updated = group.get(number)
                if number not in self.groups[slot] and len(group) == 1:
                    # A single-screen recall may have been redirected here.
                    updated = next(iter(group.values()))
                baseline[number] = updated.panes if updated is not None else ()
        return replace(
            self, groups=groups, slots=_primary(groups), active=_freeze(active), baseline=_freeze(baseline)
        )

    def with_button(self, slot, *, recall, screen=None):
        group = self.groups[slot]
        if screen is not None and len(group) == 1:
            group = {screen: self.slots[slot]}
        panes = {n: view.panes for n, view in group.items()}
        screen = next(iter(group)) if recall and self.screen not in group else self.screen
        return replace(
            self,
            screen=screen,
            areas=_freeze({**self.areas, **panes}) if recall else self.areas,
            baseline=_freeze({**self.baseline, **panes}),
            active=_freeze({**self.active, **dict.fromkeys(group, slot)}),
        )


class DisplayViews(views.SurfaceViews):
    """Un brouillon par écran, une seule banque locale de boutons de vue."""

    def __init__(self, path=None):
        super().__init__(path)
        self._setting.limit = MAX_BYTES
        self._saved = self._desk.groups

    @property
    def stamp(self):
        """Immutable state compared before applying a modal edit on any screen."""
        return self._desk

    @property
    def screen(self):
        return self._desk.screen

    def select_display(self, n):
        self._desk = replace(self._desk, screen=_display(n))

    @property
    def areas(self):
        return self._desk.areas

    @property
    def modified(self):
        return frozenset(n for n in _IDS if self.areas[n] != self._desk.baseline[n])

    @property
    def rearranged(self):
        """Only a change to the layout requires confirmation on a view recall."""
        return frozenset(n for n in self.modified if views.layout(self.areas[n]) != views.layout(self._desk.baseline[n]))

    def set_picker(self, pane, settings):
        """Update just the local draft. Keep its view button and its saved baseline."""
        if self.pane(pane.id) != pane or pane.kind != "color":
            raise ValueError("Le sélecteur de couleurs a changé de fenêtre.")
        self._present(pane, replace(pane, picker=settings))

    def set_pool(self, pane, settings):
        if self.pane(pane.id) != pane or (pane.kind not in views.BANK_TYPES and pane.kind != "banks"):
            raise ValueError("La banque a changé de fenêtre.")
        self._present(pane, replace(pane, pool=settings))

    def _present(self, pane, current):
        if current == pane:
            return
        panes = tuple(current if p.id == pane.id else p for p in self.panes)
        self._desk = replace(self._desk, areas=_freeze({**self.areas,self.screen:panes}))

    @property
    def dirty(self):
        return self._desk.groups != self._saved

    # The inherited grid operations read these three values. No second,
    # potentially stale copy of the selected display is needed.
    @property
    def _panes(self):
        return self.areas[self.screen]

    @property
    def _active(self):
        return self._desk.active.get(self.screen)

    @property
    def _slots(self):
        return self._desk.slots

    def _apply(self, panes):
        if panes != self.panes:
            views._validate(panes)
            active = dict(self._desk.active)
            active.pop(self.screen, None)
            self._desk = replace(
                self._desk, areas=_freeze({**self.areas, self.screen: panes}), active=_freeze(active)
            )

    def arrange_current(self, panes, expected):
        """Keep the original view button until Store View or an explicit recall."""
        if self.stamp != expected or self.active is None:
            raise ValueError("La vue a changé. Reprends le geste sur la nouvelle disposition.")
        views._validate(panes)
        if self.panes != panes:
            self._desk = replace(self._desk, areas=_freeze({**self.areas,self.screen:panes}))

    def targets(self, slot):
        return tuple(self._desk.groups.get(views._slot(slot), ()))

    def _workspace(self, number):
        slot = self._desk.active.get(number)
        if slot is None:
            return ""
        group = self._desk.groups[slot]
        # A one-display view may have been called on another display.
        saved = self.slots[slot] if len(group) == 1 else group[number]
        if slot == 2:
            return "preset" if len(group) == 1 and saved.name == views.PRESET_HOME.name else "frames"
        return saved.workspace

    @property
    def workspace(self):
        return self._workspace(self.screen)

    def store(self, slot, name, displays=None):
        slot, name = views._slot(slot), views._name(name)
        targets = (self.screen,) if displays is None else _targets(displays)
        group = _freeze({n: views.View(name, self.areas[n], self._workspace(n) if slot != 2 else "")
                         for n in targets})
        groups = _freeze(dict(sorted({**self._desk.groups, slot: group}.items())))
        self._desk = self._desk.with_groups(groups).with_button(slot, recall=False)
        return self.slots[slot]

    def recall(self, slot, screen=None):
        view = self._view(slot)
        if screen is not None:
            _display(screen)
        self._desk = self._desk.with_button(slot, recall=True, screen=screen)
        return self._desk.groups[slot].get(self.screen, view)

    def delete(self, slot):
        view = self._view(slot)
        if len(self.slots) == 1:
            raise ValueError("Garder au moins une vue mémorisée.")
        groups = _freeze({n: group for n, group in self._desk.groups.items() if n != slot})
        self._desk = self._desk.with_groups(groups)
        return view

    def reset(self):
        self._desk = _Desk.blank(_single(views.DEFAULTS))
        return self.recall(1)

    def _save_change(self, change, *args):
        candidate = copy(self)
        result = change(candidate, *args)
        self._reload_required = True
        candidate.save()
        self._desk = candidate._desk
        self._original, self._saved = candidate._original, candidate._saved
        self._reload_required = False
        return result

    def store_saved(self, slot, name, displays=None):
        return self._save_change(DisplayViews.store, slot, name, displays)

    def _replace_active(self, slot, panes, expected):
        """Replace only the displayed part of one button. Preserve every other draft."""
        slot = views._slot(slot)
        if self.stamp != expected or self.active != slot or self.dirty:
            raise ValueError("La vue a changé. Rouvre son éditeur.")
        previous = self._desk.groups[slot]
        current = self.screen
        # A single-screen view can have been recalled on a different display.
        destination = next(iter(previous)) if len(previous) == 1 else current
        if destination not in previous:
            raise ValueError("L’écran ne fait plus partie de cette vue.")
        view = replace(previous[destination], panes=panes)
        group = _freeze({**previous, destination: view})
        groups = _freeze({**self._desk.groups, slot: group})
        # A replacement in a multi-display view only changes the area in
        # front of the operator. Other screens still show their own saved
        # part. A single redirected view can instead be stale on its peers.
        updated = (replace(self._desk, groups=groups, slots=_primary(groups))
                   if len(group) > 1 else self._desk.with_groups(groups))
        self._desk = replace(
            updated,
            areas=_freeze({**updated.areas, current: panes}),
            baseline=_freeze({**updated.baseline, current: panes}),
            active=_freeze({**updated.active, current: slot}),
        )
        return view

    def replace_active_saved(self, slot, panes, expected):
        return self._save_change(DisplayViews._replace_active, slot, panes, expected)

    def delete_saved(self, slot):
        return self._save_change(DisplayViews.delete, slot)

    def reset_saved(self):
        return self._save_change(DisplayViews.reset)

    def load(self):
        self.reload_saved()
        self._desk = _Desk.blank(self._saved)
        return self.recall(min(self.slots))

    def reload_saved(self):
        self._reload_required = True
        try:
            raw = self._setting.read()
        except FileNotFoundError:
            if self._setting.directory is not None:
                raise
            raw = None
        groups = _single(views.DEFAULTS) if raw is None else _decode(raw)
        self._desk = self._desk.with_groups(groups)
        self._original, self._saved = raw, groups
        self._reload_required = False

    def save(self):
        if self._reload_required:
            raise ValueError("Relire les vues avant de les enregistrer.")
        groups = self._desk.groups
        data = _encode(groups)
        if _decode(data) != groups:
            raise ValueError("Écart avant publication des vues.")
        if self._setting.directory is None:
            views._create_parent(self.path.parent)
        self._setting.publish(data, self._original)
        self._original, self._saved = data, groups
