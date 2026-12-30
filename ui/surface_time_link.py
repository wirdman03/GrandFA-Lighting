"""Layer-specific encoder links and a local long-press menu."""

from dataclasses import dataclass
import time

if __package__:
    from . import profiles
    from .surface_paint import BLACK, DARK, LINE, WHITE, SOFT, YELLOW
    from . import surface_panels as panels
else:
    import profiles
    from surface_paint import BLACK, DARK, LINE, WHITE, SOFT, YELLOW
    import surface_panels as panels

MODES = ("Single", "Feature", "AtFilter")
PREFIX = "timelink:"


@dataclass(frozen=True, slots=True)
class Scope:
    mode: str
    mask: tuple | None
    active: bool
    multi: bool

    @property
    def label(self):
        suffix = (" A" if self.active else "") + (" M" if self.multi else "")
        return self.mode + suffix

    def options(self, group):
        text = " FEATURE" if group else ""
        if self.mask is not None:
            if not self.mask or any(a not in profiles.ATTRIBUTES for a in self.mask):
                raise ValueError("Choisir au moins un attribut dans le filtre At")
            text = " FILTER " + ",".join(self.mask)
        return text + (" ACTIVE" if self.active else "") + (" MULTI" if self.multi else "")


class LinkTiming:
    def __init__(self, v, title="Link Timing"):
        self.v = v
        self.title = title
        self.reset()

    def reset(self):
        self.mode = "Single"
        self.active = False
        # An unrestricted filter usually contains many blank attributes.
        # Never synthesize a value just to attach a time to it.
        self.filtered_active = True
        self.multi = False
        self.close()

    def close(self):
        self.contact = None
        self.visible = False

    def selection(self):
        armed = self.v.at_filter.armed
        return armed if armed is not None else (frozenset(profiles.ATTRIBUTES), False)

    def snapshot(self):
        if self.mode == "AtFilter":
            mask, only = self.selection()
            return Scope(self.mode, tuple(sorted(mask)), self.filtered_active or only, self.multi)
        return Scope(self.mode, None, self.active, self.multi)

    def notify(self):
        scope = self.snapshot()
        v = self.v
        v.feedback = self.title + " · " + scope.label
        if scope.mask is not None:
            v.feedback += f" · {len(scope.mask)} attributs"
        v.shade = YELLOW if scope.mode != "Single" or scope.multi or scope.active else SOFT
        v.request()

    def cycle(self):
        self.mode = MODES[(MODES.index(self.mode) + 1) % len(MODES)]
        self.notify()

    def press(self, event):
        v = self.v
        zone = v.paint.names.get("bar:link")
        if zone:
            self.contact = (event.x, event.y, time.monotonic(), v.signature("bar:link", zone))
        return True

    def valid(self):
        v = self.v
        zone = v.paint.names.get("bar:link")
        return (
            self.contact
            and zone
            and v.timing.layer
            and not v.modal
            and v.active
            and v.encoders
            and not v.keys
            and not v.guard.active
            and self.contact[3] == v.signature("bar:link", zone)
        )

    def show(self):
        self.contact = None
        self.visible = True
        self.v.modal = "timing"
        self.v.focused = None
        self.v.request()

    def tick(self, now):
        if self.contact and now - self.contact[2] >= 0.55:
            if self.valid():
                self.show()
            else:
                self.contact = None

    def motion(self, x, y):
        if not self.contact:
            return False
        if not self.valid():
            self.contact = None
        elif max(abs(x - self.contact[0]), abs(y - self.contact[1])) >= 12:
            self.show()
        return True

    def release(self, x, y):
        if not self.contact:
            return False
        if self.valid():
            if (
                time.monotonic() - self.contact[2] >= 0.55
                or max(abs(x - self.contact[0]), abs(y - self.contact[1])) >= 12
            ):
                self.show()
            elif self.v.paint.at(x, y)[0] == "bar:link":
                self.cycle()
        self.contact = None
        return True

    def action(self, key):
        v = self.v
        if key == "time:close":
            v.timing.cancel()
            return
        if not key.startswith(PREFIX):
            return
        op = key[len(PREFIX) :]
        if op in MODES:
            self.mode = op
        elif op == "multi":
            self.multi = not self.multi
        elif op == "active":
            if self.mode == "AtFilter":
                if self.selection()[1]:
                    v.feedback = "Active Only est imposé par le filtre At."
                    v.request()
                    return
                self.filtered_active = not self.filtered_active
            else:
                self.active = not self.active
        elif op == "filter":
            v.timing.cancel()
            v.at_filter.open()
            return
        elif op == "done":
            v.timing.cancel()
        else:
            return
        self.notify()

    def key(self, k):
        if k == "escape":
            self.v.timing.cancel()
        else:
            value = {
                "1": "Single",
                "2": "Feature",
                "3": "AtFilter",
                "return": "done",
                "kp_enter": "done",
                "a": "active",
                "m": "multi",
                "f": "filter",
            }.get(k)
            if value:
                self.action(PREFIX + value)
        return "break"

    def draw(self, p, box):
        v = self.v
        x0, y0, x1, y1 = box
        s = p.scale
        w, h = min(562 * s, x1 - x0 - 16 * s), min(323 * s, y1 - y0 - 16 * s)
        zone = v.paint.names.get("bar:link")
        x = max(x0 + 7 * s, min(x1 - w - 7 * s, (zone[0] + zone[2] - w) / 2 if zone else (x0 + x1 - w) / 2))
        y = y1 - h - 6 * s
        r, b = x + w, y + h
        p.region("time:close", box, "Fermer")
        p.box(x - 5, y - 5, r + 5, b + 5, BLACK)
        p.box(x, y, r, b, DARK, LINE)
        p.region("blank", (x, y, r, b))
        panels.heading(
            p,
            (x + 1, y + 1, r - 1, y + h * 0.13),
            self.title + "   ·   " + v.timing.layer.title(),
            "blank",
            (("time:close", "×", 42, False),),
            "wheel",
            v.timing.color,
        )
        scope = self.snapshot()
        gap = 4 * s
        x += gap
        r -= gap
        step = (r - x) / 3
        for j, name in enumerate(MODES):
            p.button(
                (x + step * j, y + h * 0.15, x + (j + 1) * step, y + h * 0.34),
                PREFIX + name,
                name,
                name == self.mode,
                size=15,
            )
        mid = (x + r) / 2
        for j, (name, title, enabled) in enumerate(
            (("active", "Active Only", scope.active), ("multi", "MultiStep Only", scope.multi))
        ):
            l = x if j == 0 else mid
            z = mid if j == 0 else r
            p.button(
                (l, y + h * 0.35, z, y + h * 0.54),
                PREFIX + name,
                ("✓  " if enabled else "") + title,
                enabled,
                size=14,
            )
        mask, only = self.selection()
        desc = ", ".join(sorted(mask)) if mask else "Aucun attribut"
        if len(mask) == len(profiles.ATTRIBUTES):
            desc = "Tous les attributs"
        cap = f"At Filter   ·   {len(mask)}/{len(profiles.ATTRIBUTES)}"
        p.txt(
            x + 9 * s,
            y + h * 0.62,
            cap + ("    ·    Active Only" if only else ""),
            YELLOW if scope.mask is not None else WHITE,
            14,
            "w",
            width=r - x - 16 * s,
        )
        p.txt(x + 9 * s, y + h * 0.72, desc, SOFT, 13, "w", width=r - x - 16 * s)
        p.button(
            (x, y + h * 0.8, mid, b - gap),
            PREFIX + "filter",
            "At Filter…",
            size=14,
            tip="Modifier le filtre puis choisir Préparer",
        )
        p.button(
            (mid, y + h * 0.8, r, b - gap),
            PREFIX + "done",
            "Please",
            size=15,
            bg="#2c552d",
            fg=WHITE,
            tip="Revenir aux encodeurs",
        )
