"""Nuanciers originaux du pupitre. Les triplets décrivent un mélange numérique,
sans prétendre reproduire le spectre d’un filtre physique.
"""
from dataclasses import dataclass
from functools import lru_cache
import unicodedata

if __package__:
    from .surface_paint import BAR, BLACK, DARK, DIM, SELECT, SOFT, WHITE, YELLOW
else:
    from surface_paint import BAR, BLACK, DARK, DIM, SELECT, SOFT, WHITE, YELLOW


PREFIX = "color:book:"
CHIP = PREFIX + "chip:"
GROUPS = ("Toutes", "Lanterne", "Pastels", "Scène", "Nature")
VIEWS = ("Big Icons", "List", "Small Icons")
SORTS = ("None", "Key", "Name")


@lru_cache(maxsize=256)
def folded(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold().replace("œ","oe"))
                   if not unicodedata.combining(c))


@dataclass(frozen=True, slots=True)
class Swatch:
    group: int
    key: int
    name: str
    color: str

    @property
    def rgb(self):
        return tuple(n * 257 for n in bytes.fromhex(self.color[1:]))

    @property
    def hint(self):
        return f"{GROUPS[self.group]} · {self.key:03d} {self.name} · {self.color.upper()}"


# Conserver les numéros lors d’un réordonnancement de la page.
COLLECTIONS = (
    (
        (1, "Rouge", "ff0000"), (8, "Orange", "ff6500"), (9, "Ambre", "ffad00"), (4, "Jaune", "ffff00"),
        (10, "Lime", "a2ff00"), (2, "Vert", "00ff00"), (11, "Menthe", "00ff91"), (5, "Cyan", "00ffff"),
        (12, "Azur", "008dff"), (3, "Bleu", "0000ff"), (13, "Violet", "8000ff"), (6, "Magenta", "ff00ff"),
        (14, "Rose", "ff0077"), (15, "Écru", "ffecbc"), (7, "Blanc", "ffffff"), (16, "Glace", "badcff"),
    ),
    (
        (106, "Poudré", "ffc2cb"), (112, "Pêche", "ffb987"), (102, "Vanille", "ffdc9c"), (105, "Paille", "fff7a9"),
        (114, "Tilleul", "dbffa0"), (101, "Amande", "acffac"), (109, "Jade", "85ffcd"), (115, "Givre", "bcfff3"),
        (103, "Lagon", "8ceaff"), (113, "Ciel", "abcfff"), (108, "Perle", "c9caff"), (104, "Lilas", "e2aeff"),
        (110, "Lavande", "c8b4ff"), (116, "Orchidée", "ffaff1"), (111, "Bonbon", "ff8dca"), (107, "Pétale", "ffa1ac"),
    ),
    (
        (207, "Velours", "c10e38"), (203, "Braise", "fd3b13"), (214, "Cuivre", "ff7b36"), (205, "Bougie", "ffb96c"),
        (211, "Bal", "ffd675"), (201, "Face", "ffe3ca"), (215, "Ivoire", "fff5dc"), (212, "Acier", "b7cde3"),
        (206, "Poursuite", "90aaff"), (208, "Électrique", "2c47ff"), (216, "Minuit", "241180"), (202, "Opéra", "6529b3"),
        (209, "Néon", "e21aff"), (204, "Cabaret", "ff2a99"), (213, "Grenat", "8d1941"), (210, "Rideau", "aa0011"),
    ),
    (
        (301, "Aurore", "ff8090"), (309, "Corail", "ff674c"), (314, "Dune", "efa853"), (302, "Soleil", "ffe562"),
        (307, "Prairie", "9ade34"), (311, "Fougère", "43b331"), (308, "Forêt", "008a45"), (304, "Pin", "008879"),
        (303, "Rivière", "00c6b6"), (313, "Écume", "6de0ef"), (315, "Léman", "0088cb"), (306, "Océan", "07418e"),
        (310, "Orage", "4d6096"), (305, "Crépuscule", "8835dc"), (316, "Iris", "ab68ff"), (312, "Bruyère", "b74f91"),
    ),
)
SWATCHES = tuple(Swatch(i, key, name, "#"+code)
                 for i, items in enumerate(COLLECTIONS, 1) for key, name, code in items)
BY_ID = {s.key: s for s in SWATCHES}


@lru_cache(maxsize=96)
def items(group, query, sort):
    words = folded(query).split()
    def matches_word(s, word):
        if word.isdecimal() and len(word) <= 3:
            return word in f"{s.key:03d}"
        if word.startswith("#"):
            return s.color.startswith(word)
        return word in folded(s.name) or word in folded(GROUPS[s.group]) or word == s.color[1:]

    matches = [s for s in SWATCHES if (not group or group == s.group)
               and all(matches_word(s, word) for word in words)]
    if sort == 1:
        matches.sort(key=lambda s: s.key)
    elif sort == 2:
        matches.sort(key=lambda s: (folded(s.name), s.key))
    return tuple(matches)


class Book:
    def __init__(self):
        self.group = self.view = self.sort = self.page = 0
        self.query = ""
        self.capacity = 1

    @property
    def state(self):
        return self.group, self.view, self.sort, self.query, self.page, self.capacity

    @property
    def matches(self):
        return items(self.group, self.query, self.sort)

    @property
    def pages(self):
        return max(1, (len(self.matches) + self.capacity - 1) // self.capacity)

    @property
    def visible(self):
        start = self.page * self.capacity
        return self.matches[start:start+self.capacity]

    def filter(self, text):
        self.query = " ".join(text.split())
        self.page = 0

    def turn(self, step):
        self.page = max(0, min(self.page+step, self.pages-1))

    def setting(self, name):
        if name == "prev":
            return self.turn(-1)
        if name == "next":
            return self.turn(1)
        if name in ("clear", "empty"):
            return self.filter("")
        if name == "view":
            self.view = (self.view + 1) % len(VIEWS)
        elif name == "sort":
            self.sort = (self.sort + 1) % len(SORTS)
        elif name == "group":
            self.group = (self.group + 1) % len(GROUPS)
        elif name in {f"group:{i}" for i in range(len(GROUPS))}:
            self.group = int(name[-1])
        else:
            return
        self.page = 0

    def lookup(self, key):
        return next((s for s in self.visible if key == CHIP+str(s.key)), None)

    def draw(self, p, box, rgb, held):
        a,t,r,b = box
        scale = p.scale
        width, height = r-a, b-t
        p.box(*box, BLACK)
        if width < 134 or height < 45:
            p.txt((a+r)/2,(t+b)/2,"Agrandir · Book",SOFT,12,width=width-8)
            return
        self._controls(p, (a,t,r,t+min(30*scale,height*.35)))
        t += min(30*scale, height*.35)+1
        rail = max(58, min(116*scale, width*.23))
        x = a+rail+2
        room = b-t
        compact = room < 120*scale
        if self.view == 1:
            cols, rows = 1, max(1,int(room/(27*scale)))
        else:
            size = (76,50) if self.view == 0 else (34,30)
            cols = max(1, int((r-x)/(size[0]*scale)))
            rows = max(1, int(room/(size[1]*scale)))
        self.capacity = cols*rows
        self.turn(0)
        self._groups(p,(a,t,x-2,b),compact)
        if not self.matches:
            p.button((x,t,r,b),PREFIX+"empty" if self.query else None,
                     "Effacer le filtre" if self.query else "Aucun résultat",fg=YELLOW,
                     tip="Aucune couleur trouvée · Effacer le filtre")
            return
        cw,ch = (r-x)/cols,room/rows
        for i,swatch in enumerate(self.visible):
            row, col = divmod(i,cols)
            tile = x+col*cw,t+row*ch,x+(col+1)*cw,t+(row+1)*ch
            key = CHIP+str(swatch.key)
            focused = rgb == swatch.rgb
            self._tile(p,tile,swatch,focused,held == key)
            p.region(key if rgb is not None else PREFIX+"sample:"+str(swatch.key),tile,
                     swatch.hint+" · RGB ou CMY uniquement, autres canaux inchangés")

    def _controls(self,p,box):
        a,t,r,b = box
        s = p.scale
        width = r-a
        clear = min(width*.15, 48*s)
        slot = min(width*.265, 123*s)
        x,y,z = r-clear-2*slot,r-clear-slot,r-clear
        big = slot > 97*s
        view = VIEWS[self.view] if big else ("Big","List","Small")[self.view]
        sort = ("Sort by " if big else "") + SORTS[self.sort]
        p.button((a,t,x,b),PREFIX+"filter", self.query or "Filter",bool(self.query),size=12,
                 tip="Filtrer par nom, numéro ou code couleur")
        p.button((x,t,y,b),PREFIX+"view",view,size=12,bg=BAR,tip="View · "+VIEWS[self.view])
        p.button((y,t,z,b),PREFIX+"sort",sort,size=12,bg=BAR,tip="Sort by · "+SORTS[self.sort])
        p.button((z,t,r,b),PREFIX+"clear","Clear" if clear >= 36 else "⌫",size=11,
                 fg=WHITE if self.query else DIM,tip="Clear Filter · Effacer le filtre")

    def _groups(self,p,box,compact):
        a,t,r,b = box
        nav = min(30*p.scale,(b-t)*.46)
        end = b-nav
        if compact:
            p.button((a,t,r,end),PREFIX+"group",GROUPS[self.group],True,size=11,
                     tip="Collection suivante · "+GROUPS[self.group])
        else:
            row = (end-t)/len(GROUPS)
            for i,name in enumerate(GROUPS):
                p.button((a,t+i*row,r,t+(i+1)*row),PREFIX+"group:"+str(i),name,i == self.group,
                         tip="Toutes les couleurs" if not i else "Nuancier · "+name,size=12)
        mid = (a+r)/2
        space = (r-a)*.29 if r-a >= 85 else 0
        for left,right,name,label,active in ((a,mid-space/2,"prev","‹",self.page>0),
                                            (mid+space/2,r,"next","›",self.page+1<self.pages)):
            p.button((left,end,right,b),PREFIX+name,label,size=15,
                     fg=WHITE if active else DIM,tip=f"Page {self.page+1} sur {self.pages}")
        if space:
            pages = f"{self.page+1}/{self.pages}"
            p.txt(mid,(end+b)/2,pages if p.face(11).measure(pages) <= space else self.page+1,
                  SOFT,11,width=space)

    def _tile(self,p,box,swatch,active,held):
        a,t,r,b = box
        scale = p.scale
        edge = WHITE if held else YELLOW if active else None
        p.box(a+1,t+1,r-1,b-1,SELECT if edge else DARK)
        if self.view == 1:
            mid = (t+b)/2
            x = a+min((r-a)*.25,68*scale)
            p.box(a+4,t+4,x-1,b-4,swatch.color)
            p.txt(x+4,mid,f"{swatch.key:03d}",SOFT,11,"w",mono=True)
            p.txt(x+37*scale,mid,swatch.name,WHITE,12,"w",width=r-x-43*scale)
            if r-x >= 245*scale:
                p.txt(r-8,mid,swatch.color.upper(),SOFT,11,"e",mono=True)
        else:
            foot = min(19*scale,(b-t)*.46) if self.view == 0 else 0
            p.box(a+3,t+3,r-3,b-foot-3,swatch.color)
            if foot:
                p.txt((a+r)/2,b-foot/2-1,swatch.name,WHITE,11,width=r-a-5)
                if b-t-foot > 21:
                    p.box(a+3,t+3,a+31,t+18,BAR)
                    p.txt(a+17,t+10,f"{swatch.key:03d}",WHITE,10,mono=True)
        if edge:
            p.box(a+1,t+1,r-1,b-1,"",edge,2)
