"""Nuanciers du pupitre. Les triplets décrivent un mélange numérique,
sans prétendre reproduire le spectre d’un filtre physique.
"""
from dataclasses import dataclass
from functools import lru_cache
import re
import unicodedata

if __package__:
    from . import gel_library as gels
    from .surface_paint import BAR, BLACK, DARK, DIM, SELECT, SOFT, WHITE, YELLOW
else:
    import gel_library as gels
    from surface_paint import BAR, BLACK, DARK, DIM, SELECT, SOFT, WHITE, YELLOW


PREFIX = "color:book:"
CHIP = PREFIX + "chip:"
GROUPS = ("Toutes", "GrandFA", "Pastels", "Scène", "Nature", "LEE", "Rosco")
VIEWS = ("Vignettes", "Liste", "Compact")
SORTS = ("Collection", "Code", "Nom")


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
    reference: str = ""

    @property
    def code(self):
        return self.reference or f"{self.key:03d}"

    @property
    def available(self):
        return self.reference not in gels.INFO_ONLY

    @property
    def rgb(self):
        return tuple(n * 257 for n in bytes.fromhex(self.color[1:]))

    @property
    def hint(self):
        title = f"{GROUPS[self.group]} · {self.code} {self.name}"
        if not self.available:
            return title + " · Filtre physique uniquement"
        warning = " · Approximation RVB" if self.reference else ""
        return title + warning + " · " + self.color.upper()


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
ORIGINALS = tuple(Swatch(i, key, name, "#"+code)
                  for i, items in enumerate(COLLECTIONS, 1) for key, name, code in items)
# Stable, non-overlapping keys independent of the order in each catalogue.
FILTERS = tuple(Swatch(group, base+int(ref[1:]), name, "#"+hexval, ref)
                for group, base, table in ((5, 1000, gels.LEE), (6, 10000, gels.ROSCO))
                for ref, name, hexval in table)
SWATCHES = ORIGINALS + FILTERS
BY_ID = {s.key: s for s in SWATCHES}
BY_REF = {s.code: s for s in SWATCHES}

# Les termes usuels en français complètent les noms des références en anglais.
_TERMS = {
    "blue": "bleu", "green": "vert verte", "red": "rouge", "purple": "pourpre violet",
    "pink": "rose", "yellow": "jaune", "amber": "ambre", "straw": "paille", "fire": "feu",
    "rose": "rose", "grey": "gris", "white": "blanc", "mauve": "violet",
    "dark": "sombre fonce", "deep": "profond intense", "lavender": "lavande",
    "primary": "primaire", "warm": "chaud", "cool": "froid", "clear": "transparent",
    "light": "clair", "steel": "acier", "gold": "or", "salmon": "saumon",
    "peach": "peche", "sky": "ciel", "full": "complet", "half": "demi 1/2",
    "quarter": "quart 1/4", "eighth": "huitieme 1/8", "1/2": "demi half",
    "1/4": "quart quarter", "1/8": "huitieme eighth", "frost": "diffusion",
    "chocolate": "chocolat", "lilac": "lilas", "flame": "flamme", "moonlight": "lune",
    "mint": "menthe", "peacock": "paon", "turquoise": "turquoise", "golden": "dore",
}


def _keywords(s):
    name = folded(s.name).replace("-", " ").replace(".", "")
    if not s.reference:
        return name + " " + folded(GROUPS[s.group]) + (" lanterne" if s.group == 1 else "")
    aliases = "lee filters" if s.group == 5 else ("rosco roscolux" if s.key < 11000 else "rosco cinegel")
    translations = " ".join(_TERMS.get(w, "") for w in name.replace("(", " ").replace(")", " ").split())
    abbr = " ".join(word for phrase, word in (("ct blue", "ctb"), ("ct orange", "cto"),
                                               ("ct straw", "cts")) if phrase in name)
    return f"{aliases} {name} {translations} {abbr} {s.reference.casefold()}"


_SEARCH = {s.key: _keywords(s) for s in SWATCHES}
_CODE = re.compile(r"\b(lee(?:\s+filters)?|roscolux|rosco|[lr])\s*[-#:]?\s*([0-9]{1,4})\b")
_HEX = re.compile(r"#?[0-9a-f]{6}")


def _reference(match):
    brand, number = match.groups()
    return ("l" if brand.startswith("l") else "r") + str(int(number)).zfill(3 if brand.startswith("l") else 2)


@lru_cache(maxsize=96)
def items(group, query, sort):
    query = _CODE.sub(_reference, folded(query)).replace(".", "").replace("-", " ")
    words = query.split()

    def matches_word(s, word):
        if word in ("lee", "rosco"):
            return s.group == (5 if word == "lee" else 6)
        if _HEX.fullmatch(word):
            return s.color[1:] == word.lstrip("#")
        if word.startswith("#"):
            return s.color.startswith(word)
        if re.fullmatch(r"[lr][0-9]{2,4}", word):
            return s.code.casefold() == word
        if word.isdecimal() and len(word) <= 4:
            if s.reference:
                return int(word) == int(s.reference[1:]) or word in _SEARCH[s.key].split()
            return word in s.code
        return word in _SEARCH[s.key]

    matches = [s for s in SWATCHES if (not group or group == s.group)
               and all(matches_word(s, word) for word in words)]
    if sort == 1:
        matches.sort(key=lambda s: s.key)
    elif sort == 2:
        matches.sort(key=lambda s: (folded(s.name), s.key))
    return tuple(matches)


def gel(text):
    """Résoudre une référence complète. Jamais de premier résultat approximatif."""
    raw = text.strip()
    if (not 1 <= len(raw) <= 96 or not raw.isprintable()
            or not re.fullmatch(r'[\w# /.,:\-"]+', raw)
            or not re.fullmatch(r'(?:[^"]|"[^"]+")+', raw)):
        raise ValueError('Saisir un filtre, par exemple At Gel L106 ou At Gel "Lee Filters" 106.')
    query = " ".join(folded(raw.replace('"', " ")).split())
    found = None
    code = _CODE.fullmatch(query)
    if code:
        found = BY_REF.get(_reference(code).upper())
    elif re.fullmatch(r"[0-9]{1,3}", query):
        # Sans marque, les numéros sont les numéros historiques de GrandFA.
        found = BY_REF.get(query.zfill(3))
    else:
        collection = next((i for i,g in enumerate(GROUPS[1:], 1)
                           if query.startswith(folded(g) + " ")), 0)
        if query.startswith("lee filters "):
            collection, query = 5, query[12:]
        elif collection:
            query = query[len(GROUPS[collection])+1:]
        if collection and query.isdecimal() and query.isascii() and len(query) <= 4:
            matches = [s for s in SWATCHES if s.group == collection
                       and int(s.reference[1:] or s.code) == int(query)]
        else:
            matches = [s for s in SWATCHES if (not collection or s.group == collection)
                       and folded(s.name) == query]
        if len(matches) > 1:
            raise ValueError("Plusieurs couleurs portent ce nom. Précise la collection ou le code.")
        if matches:
            found = matches[0]
    if found is None:
        raise ValueError("Teinte inconnue. Utilise le nom exact ou le code du nuancier, par exemple L106.")
    if not found.available:
        raise ValueError("Filtre physique uniquement. Aucune valeur couleur envoyée.")
    return found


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
        return items(self.scope, self.query, self.sort)

    @property
    def scope(self):
        # Un code complet reste joignable même depuis une autre collection.
        # Effacer la recherche restaure le choix local, enregistré dans la vue.
        code = _CODE.search(folded(self.query))
        if code:
            return 5 if _reference(code).startswith("l") else 6
        return self.group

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
        elif name == "group" or name in {f"group:{i}" for i in range(len(GROUPS))}:
            group = ((self.scope + 1) % len(GROUPS) if name == "group" else int(name.partition(":")[2]))
            if _CODE.search(folded(self.query)) and group != self.scope:
                self.query = ""
            self.group = group
        else:
            return
        self.page = 0

    def lookup(self, key):
        return next((s for s in self.visible if s.available and key == CHIP+str(s.key)), None)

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
        compact = room < (24*len(GROUPS)+30)*scale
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
            focused = swatch.available and rgb == swatch.rgb
            self._tile(p,tile,swatch,focused,held == key)
            live = rgb is not None and swatch.available
            tip = swatch.hint
            if swatch.available:
                tip += " · RGB ou CMY uniquement, autres canaux inchangés"
            p.region(key if live else PREFIX+"sample:"+str(swatch.key),tile,tip)

    def _controls(self,p,box):
        a,t,r,b = box
        s = p.scale
        width = r-a
        clear = min(width*.15, 48*s)
        slot = min(width*.265, 123*s)
        x,y,z = r-clear-2*slot,r-clear-slot,r-clear
        big = slot > 97*s
        view = VIEWS[self.view] if big else ("Grand","Liste","Petit")[self.view]
        sort = ("Tri · " if big else "") + SORTS[self.sort]
        prompt = "Nom, marque ou code" if x-a >= 146*s else "Chercher"
        p.button((a,t,x,b),PREFIX+"filter", self.query or prompt,bool(self.query),size=12,
                 tip=f"{len(self.matches)} résultats · Nom, fabricant, code ou hexadécimal · L106, R80")
        p.button((x,t,y,b),PREFIX+"view",view,size=12,bg=BAR,tip="Afficher · "+VIEWS[self.view])
        p.button((y,t,z,b),PREFIX+"sort",sort,size=12,bg=BAR,tip="Trier par · "+SORTS[self.sort])
        p.button((z,t,r,b),PREFIX+"clear","Effacer" if clear >= 43*s else "⌫",size=11,
                 fg=WHITE if self.query else DIM,tip="Effacer le filtre")

    def _groups(self,p,box,compact):
        a,t,r,b = box
        nav = min(30*p.scale,(b-t)*.46)
        end = b-nav
        if compact:
            p.button((a,t,r,end),PREFIX+"group",GROUPS[self.scope],True,size=11,
                     tip="Collection suivante · "+GROUPS[self.scope])
        else:
            row = (end-t)/len(GROUPS)
            for i,name in enumerate(GROUPS):
                p.button((a,t+i*row,r,t+(i+1)*row),PREFIX+"group:"+str(i),name,i == self.scope,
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
        code = swatch.code
        ink = SOFT if swatch.available else YELLOW
        label = swatch.name if swatch.available else "Filtre seul"
        if self.view == 1:
            mid = (t+b)/2
            x = a+min((r-a)*.25,68*scale)
            p.box(a+4,t+4,x-1,b-4,swatch.color if swatch.available else BAR)
            keyw = min((r-x)*.62, max(43, 50*scale))
            p.txt(x+4,mid,code,ink,11,"w",mono=True,width=keyw-6)
            display_hex = swatch.available and r-x >= 245*scale
            aside = (74*scale if display_hex else 0) + 6
            p.txt(x+keyw,mid,label,WHITE,12,"w",width=max(0,r-x-keyw-aside))
            if display_hex:
                p.txt(r-8,mid,swatch.color.upper(),SOFT,11,"e",mono=True)
        else:
            foot = min(19*scale,(b-t)*.46) if self.view == 0 else 0
            p.box(a+3,t+3,r-3,b-foot-3,swatch.color if swatch.available else BAR)
            if foot:
                p.txt((a+r)/2,b-foot/2-1,label,WHITE,11,width=r-a-5)
                if b-t-foot > 19*scale:
                    code_w = min(r-a-6,max(28, (len(code)*7+8)*scale))
                    p.box(a+3,t+3,a+3+code_w,t+3+15*scale,BAR)
                    p.txt(a+3+code_w/2,t+3+7.5*scale,code,ink,10,mono=True,width=code_w-2)
            elif not swatch.available:
                p.txt((a+r)/2,(t+b)/2,"—",YELLOW,11,width=r-a-5)
        if edge:
            p.box(a+1,t+1,r-1,b-1,"",edge,2)
