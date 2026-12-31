"""Application menu for the local programming desk. Every route ends at a real control."""

from pathlib import Path
import unicodedata

if __package__:
    from . import brand, build_info
    from .surface_paint import BLACK, DARK, EMPTY, KEY, BAR, SELECT, LINE, WHITE, SOFT, YELLOW, GREEN
else:
    import brand, build_info
    from surface_paint import BLACK, DARK, EMPTY, KEY, BAR, SELECT, LINE, WHITE, SOFT, YELLOW, GREEN


# First three columns form a bank. Local display/preferences are separated on the right.
HOME = (
    ("Patch", "patch"),
    ("Live Patch", "live"),
    ("Connector\nConfiguration", "connect"),
    ("Desk Lights &\nColor Theme", "lights"),
    ("Network", "network"),
    ("In & Out", "io"),
    ("DMX\nProtocols", "net_dmx"),
    ("Settings", "settings"),
    ("Backup", "backup"),
    ("Quick\nSave", "save"),
    ("Show\nCreator", "create"),
    ("Preferences and\nTimings", "timing"),
)
PAGES = {
    "live": (
        ("Patch", "patchbay"),
        ("Insert New\nFixtures", "fixture_add"),
        ("RDM", "rdm"),
        ("DMX\nUniverses", "dmx_wall"),
        ("Park / Test", "overrides"),
        ("Fixture Types", "fixture_types"),
        ("Calibration", "calibration"),
        ("Motion", "motion"),
        ("Pixel Mapping", "pixel_routes"),
        ("3D", "scene"),
    ),
    "connect": (
        ("Ports", "port_overview"),
        ("DMX Routes", "routes"),
        ("DMX Protocols", "net_dmx"),
        ("DMX Sheet", "dmx_wall"),
        ("MIDI", "midi_ports"),
        ("OSC", "osc_ports"),
        ("Remote", "remotes"),
        ("Timecode", "timeline"),
        ("USB DMX", "usb_link"),
        ("Pixel Mapping", "pixel_routes"),
        ("Park / Test", "overrides"),
        ("Latency", "latency"),
        ("Boîtiers DMX", "interface_picker"),
    ),
    "network": (
        ("Session", "cluster"),
        ("AI Control\nMCP", "mcp"),
        ("Team", "collaboration"),
        ("Host", "team_host"),
        ("Remote", "remotes"),
        ("DMX Protocols", "net_dmx"),
        ("Ports", "port_overview"),
        ("OSC", "osc_ports"),
        ("Latency", "latency"),
    ),
    "io": (
        ("MIDI", "midi_ports"),
        ("OSC", "osc_ports"),
        ("Remote", "remotes"),
        ("Ports", "port_overview"),
        ("MadMapper\nOSC", "mapper_link"),
        ("MadMapper\nMIDI", "mapper_midi"),
        ("Rehearsal", "mapper_rehearsal"),
        ("MadMapper\nSheet", "mapper"),
        ("Timecode", "timeline"),
        ("MTC Out", "mtc_send"),
        ("LTC", "line_time"),
        ("Tempo", "tempo"),
    ),
    "settings": (
        ("User\nConfiguration", "operator"),
        ("Configure\nDisplay", "display"),
        ("Command\nSection", "keys"),
        ("Desk Lock", "lock"),
        ("Executors", "wing"),
        ("Masters", "mix"),
        ("Macros", "action_editor"),
        ("Help", "help"),
        ("DMX\nDiagnostic", "classic"),
        ("Views", "views"),
        ("Session", "session_end"),
        ("Close Show", "exit"),
    ),
    "backup": (
        ("Load Show", "load"),
        ("Save Show", "save"),
        ("Recovery", "recovery"),
        ("History", "history"),
        ("Sessions", "cluster"),
        ("Displays", "spaces"),
        ("Show · Video", "show"),
        ("Close Show", "exit"),
    ),
    "create": (
        ("Selection Grid", "gridview"),
        ("Programmer", "programmer"),
        ("Presets", "preset_batch"),
        ("Palettes", "palettes"),
        ("Recipes", "recipes"),
        ("Phaser Editor", "pattern"),
        ("Layout", "layouts"),
        ("Macros", "action_editor"),
        ("Sequences", "cues"),
        ("Executors", "wing"),
        ("3D", "scene"),
        ("Show · Video", "show"),
    ),
    "timing": (
        ("Sequences", "cues"),
        ("Tracking", "tracking"),
        ("Cue Parts", "parts"),
        ("Masters", "mix"),
        ("Timecode", "timeline"),
        ("Tempo", "tempo"),
        ("Latency", "latency"),
        ("Phaser Editor", "pattern"),
        ("Presets", "preset_refs"),
        ("Programmer", "programmer"),
        ("Views", "views"),
        ("Displays", "spaces"),
    ),
    "lights": (
        ("Standard", "look.default"),
        ("Graphite", "look.graphite"),
        ("Contraste", "look.contrast"),
        ("Nuit", "look.night"),
        ("100 %", "light.100"),
        ("90 %", "light.90"),
        ("80 %", "light.80"),
        ("70 %", "light.70"),
    ),
}
TITLES = {key: text.replace("\n", " ") for text, key in HOME}
TITLES["power"] = "GrandFA"
LOCAL = {
    "patch",
    "fixture_types",
    "mapper",
    "display",
    "operator",
    "close",
    "back",
    "lock",
    "classic",
    "detach",
    "keys",
    "views",
    "spaces",
    "exit",
    "help",
    "load",
    "save",
    "save_check",
    "save_busy",
    "session_end",
}
DIALOGS = frozenset(
    key
    for rows in (HOME, *PAGES.values())
    for _, key in rows
    if key not in PAGES and key not in LOCAL and "." not in key
)
PALETTES = {
    "default": {},
    "graphite": {
        EMPTY: "#101417",
        DARK: "#192127",
        KEY: "#233039",
        BAR: "#30434f",
        SELECT: "#415864",
        LINE: "#4f626e",
    },
    "contrast": {
        EMPTY: "#050505",
        DARK: "#141414",
        KEY: "#202020",
        BAR: "#303030",
        SELECT: "#404040",
        LINE: "#777777",
        SOFT: WHITE,
    },
    "night": {
        EMPTY: "#110f11",
        DARK: "#171419",
        KEY: "#251e24",
        BAR: "#332a2d",
        SELECT: "#4e3941",
        LINE: "#614a4f",
        SOFT: "#d8baa8",
        WHITE: "#f8ddd0",
    },
}


def caption(directory):
    name = Path(directory).name
    return (
        "".join(
            c if unicodedata.category(c)[0] != "C" and c not in "\u2028\u2029" else " " for c in name[:160]
        )
        or "Local"
    )


class MainMenu:
    def __init__(self, v):
        self.v = v
        self.page = ""
        self.pos = 0
        self.look = "default"
        self.light = 100
        self.network = None

    def open(self, page="", *, tab="stations", origin=""):
        if self.network:
            self.network.reset()
        self.page = page
        if page=="network":
            if self.network is None:
                if __package__:
                    from .surface_network import NetworkPage
                else:
                    from surface_network import NetworkPage
                self.network=NetworkPage(self)
            self.network.open(tab,origin)
        self.pos = 0
        self.v.request()

    def _save_item(self, text):
        phase = getattr(self.v, "save_phase", "ready")
        if phase == "check":
            return "Verify Save", "save_check"
        if phase == "writing":
            return "Saving…", "save_busy"
        if phase == "pending":
            return "Checking…", "save_busy"
        return text, "save"

    def items(self):
        if self.page == "power":
            return (
                ("Desk Lock", "lock"),
                self._save_item("Quick Save"),
                ("Detach", "detach") if self.v.desk.shared else ("Backup", "backup"),
                ("Close Show", "exit"),
            )
        if self.page == "network" and self.network:
            return self.network.items() or PAGES["network"]
        rows = PAGES.get(self.page, HOME)
        if self.page in ("", "backup"):
            return tuple(self._save_item(text) if key == "save" else (text, key) for text, key in rows)
        if self.page == "settings":
            return tuple(
                (
                    (("Detach", "detach") if self.v.desk.shared else ("Session", "cluster"))
                    if key == "session_end"
                    else (text, key)
                )
                for text, key in rows
            )
        return rows

    def back(self):
        if self.page=="network" and self.network:
            origin=self.network.origin
            self.network.reset()
            if origin=="connect":
                self.open("connect")
                return
        if self.page in ("", "power"):
            self.v.modal = None
        else:
            self.pos = next((i for i, x in enumerate(HOME) if x[1] == self.page), 0)
            self.page = ""
        self.v.request()

    def key(self, key):
        if self.page=="network" and self.network:
            if key=="f5":
                self.network.select("net.read")
                return "break"
            if key in ("prior","next"):
                tabs=("stations","interfaces","control","usb")
                idx=tabs.index(self.network.tab)+(1 if key=="next" else -1)
                self.network.select("net."+tabs[idx%len(tabs)])
                return "break"
            if key in ("up","down","left","right"):
                step=({"up":-1,"down":1,"left":-3,"right":3} if self.network.tab=="control"
                      else {"up":-3,"down":3,"left":-1,"right":1})
                self.pos=(self.pos+step[key])%len(self.items())
                self.v.request()
                return "break"
        if key in (
            "escape",
            "backspace",
            "left",
            "right",
            "up",
            "down",
            "tab",
            "return",
            "kp_enter",
            "space",
        ):
            if self.page=="power" and key in ("up","down","left","right"):
                order=(3,2,0)
                if key=="down":
                    self.pos=1
                elif key=="up":
                    self.pos=0
                else:
                    index=order.index(self.pos) if self.pos in order else 1
                    self.pos=order[(index+(1 if key=="right" else -1))%3]
            elif key in ("escape", "backspace"):
                self.back()
            elif key in ("return", "kp_enter", "space"):
                self.v.pick_menu(self.items()[self.pos][1])
            else:
                self.pos = (self.pos + {"up": -4, "down": 4, "left": -1}.get(key, 1)) % len(self.items())
            self.v.request()
        return "break"

    def scheme(self):
        palette = PALETTES[self.look]
        colors = {}
        for c in (EMPTY, DARK, KEY, BAR, SELECT, LINE, SOFT, WHITE):
            rgb = palette.get(c, c)
            if self.light != 100:
                rgb = "#" + "".join(f"{int(rgb[i:i+2],16)*self.light//100:02x}" for i in (1, 3, 5))
            if c != rgb:
                colors[c] = rgb
        self.v.paint.theme = colors
        self.v.entry.configure(background=colors.get(KEY, KEY), foreground=colors.get(WHITE, WHITE))

    def select(self, key):
        if key == "back":
            self.back()
            return True
        if self.page=="network" and self.network and self.network.select(key):
            return True
        if self.page=="connect" and key=="usb_config":
            self.open("network",tab="usb",origin="connect")
            return True
        if self.page == "" and key in ("display", "usb_link"):
            return False
        if key not in {k for _, k in self.items()} and key != "close":
            return True
        if key in PAGES:
            self.open(key)
            return True
        if self.page == "lights" and key != "close":
            if key.startswith("look."):
                self.look = key[5:]
            else:
                self.light = int(key[6:])
            self.scheme()
            self.pos = next(i for i, item in enumerate(self.items()) if item[1] == key)
            self.v.request()
            return True
        if self.page == "network" and self.network:
            # All branches reaching the desk now leave this page. Drop any
            # pending private replies before the destination dialog can run.
            self.network.reset()
        return False

    def shutdown(self,p,box):
        a,t,r,b=box
        p.region("menu:close", box, "Fermer")
        zoom=p.scale
        s=min(zoom,(r-a)/508,(b-t)/228)
        if s<=0:
            return
        p.scale=s
        try:
            a,t=a+5*s,t+4*s
            r,b=a+498*s,t+219*s
            p.box(a-2,t-2,r+2,b+2,BLACK)
            p.region("blank",(a,t,r,b))
            p.box(a,t,r,b,DARK)
            p.box(a,t,r,t+41*s,brand.NAVY)
            stamp = brand.draw(p, brand.WORD, a+64*s, t+20*s, 120*s, 39*s)
            pad = 126*s if stamp else 0
            p.txt(a+12*s+pad,t+21*s,"Shutdown Menu",WHITE,17,"w",True,width=r-a-69*s-pad)
            p.button((r-46*s,t,r,t+42*s),"menu:close","×",size=21,tip="Fermer")
            slots=((329,47,491,129),(7,136,167,179),(168,47,328,129),(7,47,167,129))
            titles=("Lock",None,"Detach" if self.v.desk.shared else "Backup","Shutdown")
            for i,(label,key) in enumerate(self.items()):
                l,y,h,z=slots[i]
                bounds=(a+l*s,t+y*s,a+h*s,t+z*s)
                p.button(bounds,"menu:"+key,titles[i] or label,active=self.pos==i,
                         fg=WHITE if key=="exit" else None, size=15, tip=label,
                         edge="#ae5252" if key=="exit" else "")
            p.txt(a+181*s,t+158*s,"Lock   ·   Pause ou F9",YELLOW,14,"w",True,width=305*s)
            p.txt(a+11*s,t+199*s,"Shutdown ferme GrandFA. L’ordinateur reste allumé.",
                  SOFT,12,"w",width=474*s)
        finally:
            p.scale=zoom

    def draw(self, p, box):
        left, top, right, bottom = box
        if self.page=="power":
            self.shutdown(p,box)
            return
        if self.page=="network" and self.network:
            self.network.draw(p,box,caption(self.v.desk.directory))
            return
        p.region("menu:close", box, "Fermer")
        s = p.scale
        items = self.items()
        rows = (len(items)+3) // 4
        full = rows * 135 + 57
        m = min(s, (right - left - 12) / 782, (bottom - top - 10) / full)
        w = 782 * m
        h = full * m
        x, y = (left + right - w) / 2, (top + bottom - h) / 2
        r, b = x + w, y + h
        p.region("blank", (x, y, r, b))
        trim = brand.NAVY
        p.box(x - 3, y - 3, r + 3, b + 3, "#020202")
        p.rounded(x, y, r, b, trim, 10 * m)
        p.rounded(x + 4 * m, y + 50 * m, r - 4 * m, b - 4 * m, BLACK, 6 * m)
        p.box(x + 4 * m, y + 50 * m, r - 4 * m, y + 64 * m, BLACK)
        close = r - 51 * m
        p.line(close, y, close, y + 50 * m, color=brand.EDGE)
        a = (close + r) / 2
        for j in (-1, 1):
            p.line(
                a - 8 * m,
                y + (25 - j * 8) * m,
                a + 8 * m,
                y + (25 + j * 8) * m,
                color="#ededf1",
                w=max(2, round(6 * m)),
            )
        p.region("menu:close", (close, y, r, y + 50 * m), "Fermer")
        label_x = x + 15 * m
        if self.page and self.page != "power":
            p.line(x + 50 * m, y, x + 50 * m, y + 50 * m, color=BLACK)
            p.line(x + 31 * m, y + 12 * m, x + 17 * m, y + 25 * m, x + 31 * m, y + 38 * m, color=brand.LIGHT, w=3)
            p.region("menu:back", (x, y, x + 50 * m, y + 50 * m), "Menu")
            label_x += 50 * m
        title = TITLES.get(self.page, "Menu")
        if self.page=="connect":
            p.button((close-202*m,y+3*m,close-4*m,y+47*m),"menu:usb_config",
                     "USB Configuration", size=15*m/s)
            close -= 206*m
        if not self.page:
            end = close - 5 * m
            p.button(
                (end - 171 * m, y + 4 * m, end, y + 46 * m),
                "menu:display",
                "Configure Display",
                size=15 * m / s,
            )
            p.button(
                (end - 296 * m, y + 4 * m, end - 175 * m, y + 46 * m),
                "menu:usb_link",
                "USB DMX",
                size=15 * m / s,
                bold=True,
            )
            close = end - 300 * m
        name = caption(self.v.desk.directory)
        subtitle = build_info.VERSION
        if brand.draw(p, brand.WORD, label_x+60*m, y+25*m, 127*m, 44*m):
            label_x += 136*m
            subtitle = subtitle.removeprefix(build_info.NAME + " ")
        if self.page == "lights":
            subtitle = "Pupitre local   ·   Éclairage des commandes à l’écran"
        p.txt(
            label_x,
            y + 17 * m,
            f"{title} [{name}]",
            brand.LIGHT,
            min(20, 20 * m / s),
            "w",
            True,
            width=close - label_x - 10,
        )
        p.txt(label_x, y + 39 * m, subtitle, SOFT, min(16, 16 * m / s), "w", width=close - label_x - 10)
        for index, (title, key) in enumerate(items):
            row, col = divmod(index, 4)
            a = x + (21 + 177 * col + (32 if col == 3 else 0)) * m
            t = y + (66 + 135 * row) * m
            c = a + 176 * m
            d = t + 105 * m
            selected = key in ("look." + self.look, "light." + str(self.light))
            item = "menu:" + key
            held = self.v.focused and self.v.focused[0] == item
            bg = SELECT if held or selected else KEY
            p.rounded(a, t, c, d, bg, 10 * m)
            if col < 3:
                p.box(a + (8 * m if col == 0 else 0), t, c - (8 * m if col == 2 else 0), d, bg)
            p.box(a + 6 * m, t + 1, c - 6 * m, t + 4 * m, YELLOW if selected else BAR)
            if key not in ("save", "save_check", "save_busy", "exit", "lock", "detach", "classic", "keys") and "." not in key:
                for k in (0, 1, 2):
                    q = c - (9 + 6 * k) * m
                    p.box(q, t + 5 * m, q + 3 * m, t + 8 * m, "#82828b")
            if index == self.pos:
                p.rounded(a - m, t - m, c + m, d + m, "", 8 * m, SOFT, max(1, round(m * 2)))
            p.txt(
                (a + c) / 2,
                (t + d) / 2,
                title,
                YELLOW if selected else "#dadade",
                17 * m / s,
                width=c - a - 12 * m,
            )
            p.region(item, (a, t, c, d), title.replace("\n", " "))
