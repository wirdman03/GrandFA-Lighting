"""Répertoire hors ligne. Une fiche ne détecte, ne pilote et n'installe rien.

Un identifiant représente une seule configuration de matériel, pas une offre
commerciale. Les numéros « repères » retrouvent les entrées de la sélection
initiale, packs compris. Ils ne sont jamais envoyés au moteur.
"""
from dataclasses import dataclass
from functools import lru_cache
import re
import unicodedata


ART = "Art-Net"
SACN = "sACN"
NETWORK = (ART, SACN)
PRO = "USB Pro"
OPEN = "Open DMX"
OLA = "OLA"
DIRECT = "Sortie intégrée"
BRIDGE = "Via OLA"
CHAIN = "Après une sortie DMX"
PAIRED = "Via un émetteur PixLite"
REVIEW = "Intégration à étudier"
TESTED = "Testé sur Mac"
FILTERS = (TESTED, DIRECT, BRIDGE, CHAIN, PAIRED, REVIEW)
REPORTS = ("À essayer", "Fonctionne", "Partiellement", "Ne fonctionne pas")
OLA_SERIAL = "https://docs.openlighting.org/ola/conf/ola-usbserial.conf.html"
OLA_USB = "https://docs.openlighting.org/ola/conf/ola-usbdmx.conf.html"
OLA_FTDI = "https://docs.openlighting.org/ola/conf/ola-ftdidmx.conf.html"
OLA_EU = "https://github.com/OpenLightingProject/ola/blob/master/plugins/usbdmx/README.md"
ENTTEC_USB = "https://support.enttec.com/dmx/usbdmx/usbdmx-compare-enttecs-dmx-usb-devices"
FTDI = "https://support.enttec.com/dmx/usbdmx/install-ftdi-drivers"
MA_NODES = "https://www.malighting.com/news/the-perfect-node-for-your-application/"
MA_KEYS = "https://help.malighting.com/grandMA3/2.4/HTML/key_dmx_key_intended_use.html"
SHOWTEC = "https://www.highlite.com/en/news/base/firmware-update.html"
SWISSON = "https://www.swisson.com/en/products/data-distribution/ethernet-dmx-node/"
STAGE = "https://images.thomann.de/pics/atg/atgdata/document/manual/"
DVC = "https://www.daslight.com/en/hardware.htm"
SUN = "https://www.sunlitepro.com/hardware.htm"
ENT = "https://support.enttec.com/user-manuals/"
CHAM = "https://chamsyslighting.com/product/"
OBS = "https://www.obsidiancontrol.com/products/"
LEGACY = "https://support.enttec.com/legacy-product/legacy-products/"
ODE2 = "https://cdn.enttec.com/pdf/manuals/70405-70406_ODE_MK2_User_Manual_09122020.pdf"
ADV = "https://www.advateklighting.com/products/"


@dataclass(frozen=True)
class Model:
    key: str
    brand: str
    name: str
    status: str
    routes: tuple[str, ...]
    span: int
    note: str
    source: str
    refs: tuple[int, ...] = ()
    aliases: str = ""
    output: str = "DMX"
    upstream: tuple[str, ...] = ()

    @property
    def dmx_port(self):
        return self.output in ("DMX", "Pixels et AUX")

    @property
    def title(self):
        return f"{self.brand} {self.name}"

    @property
    def kind(self):
        if self.status in (CHAIN, PAIRED, REVIEW):
            return self.status
        if self.routes[0] in NETWORK:
            return "Réseau"
        return "USB" if self.routes[0] != OLA else BRIDGE

    @property
    def proof(self):
        if self.status == TESTED:
            return "USB Pro direct vérifié sur Mac Apple Silicon avec un PAR et une lyre SHEHDS."
        if self.status == CHAIN:
            return "Choisis une interface en amont. Ce matériel reçoit le DMX sur la ligne."
        if self.status == PAIRED:
            return "Les données réseau vont à l’émetteur PixLite. Le récepteur se raccorde à cet émetteur."
        if self.status == REVIEW:
            return "Aucun pilote de sortie GrandFA confirmé pour ce modèle."
        if self.status == BRIDGE:
            return "Passerelle OLA externe requise. À vérifier sur le boîtier."
        return "Sortie prévue dans GrandFA. Essai sur ce matériel à confirmer."

    def driver_for(self, route):
        if route not in self.routes:
            return ""
        if route in (PRO, OPEN):
            return FTDI
        if route == OLA:
            if self.key == "ent-open":
                return OLA_FTDI
            if self.key in ("eu-mk2", "eu-wifi"):
                return OLA_EU
            return OLA_USB if self.brand in ("Eurolite", "Sunlite") else OLA_SERIAL
        return ""

    @property
    def plugin(self):
        if OLA not in self.routes:
            return ""
        if self.key == "ent-open":
            return "ftdidmx"
        return "usbdmx" if self.brand in ("Eurolite", "Sunlite") else "usbserial"


def node(key, brand, name, n, source, ref=0, *, routes=NETWORK, hint="", aliases="", output="DMX"):
    """n est le plafond du profil, sous réserve de la configuration locale."""
    return Model(key, brand, name, DIRECT, routes, n,
                 hint or "Choisis le mode réseau vers DMX sur le boîtier. Affecte ses sorties aux univers affichés.",
                 source, (ref,) if ref else (), aliases, output)


def via(key, brand, name, source, hint, ref=0, aliases="", *, output="DMX"):
    return Model(key, brand, name, BRIDGE, (OLA,), 1, hint, source, (ref,) if ref else (), aliases, output)


def passive(key, brand, name, source, hint, ref=0, aliases="", *, chain=False):
    return Model(key, brand, name, CHAIN if chain else REVIEW, (), 0, hint, source,
                 (ref,) if ref else (), aliases, "")


# Les ports de sortie d'un splitter dupliquent un univers. Ils ne s'ajoutent
# jamais au nombre d'univers que le pilote peut générer.
MODELS = (
    *(node("adv-"+slug, "Advatek", f"PixLite {name} Mk3", span, ADV+path, output="Pixels et AUX",
           hint=hint+" En DMX classique, utilise uniquement le port AUX réglé en sortie.",
           aliases="PixLite Mk3 "+name+" "+slug+" MKIII")
      for slug, name, span, path, hint in (
          ("a4", "A4-S", 24, "a4-s-mk3", "Quatre sorties pixels. Vérifie le type de ruban et son adressage dans Advatek Assistant."),
          ("e4", "E4-S", 24, "e4-s-mk3", "Quatre sorties pixels, jusqu’à six univers chacune."),
          ("e16", "E16-S", 96, "e16-s-mk3", "Seize sorties pixels, jusqu’à six univers chacune."),
          ("t8", "T8-S", 96, "t8-s", "Huit liaisons longue distance vers les récepteurs R2F-S ou R4D-S."),
          ("t16x", "T16X-S", 96, "t16x-s", "Seize liaisons longue distance vers les récepteurs R1F-S ou R2F-S."),
      )),
    *(node("adv-"+slug, "Advatek", "PixLite "+name+" Mk2", span, source, output="Pixels",
           hint="Génération Mk2. Vérifie le nombre de pixels, le mode et l’univers de départ dans Advatek Assistant.",
           aliases="Pixlite Mk2 "+name+" MKII")
      for slug, name, span, source in (
          ("4", "4", 24, ADV+"pixlite-4"),
          ("4rug", "4 Rugged", 16, "https://www.advateklighting.com/en-us/products/shop/pixlite-4-rugged-mk2"),
          ("16", "16", 96, ADV+"pixlite-16-mk2"),
          ("16plug", "16 Plug and Play", 96, ADV+"shop/pixlite-16-plug-and-play-mk2"),
          ("16lr", "16 Long Range", 96, ADV+"t16-long-range"),
      )),
    *(Model("adv-"+slug, "Advatek", "PixLite "+name, PAIRED, (), 0,
            f"Émetteur compatible · {names}. Vérifie le branchement longue distance avant d’affecter les pixels.",
            ADV+slug, output="", upstream=keys)
      for slug, name, names, keys in (
          ("r1f-s", "R1F-S", "T16X-S Mk3", ("adv-t16x",)),
          ("r2f-s", "R2F-S", "T8-S ou T16X-S Mk3", ("adv-t8", "adv-t16x")),
          ("r4d-s", "R4D-S", "T8-S Mk3", ("adv-t8",)),
      )),
    Model("ent-pro", "ENTTEC", "DMX USB Pro", TESTED, (PRO, OLA), 1,
          "70304 · Port série virtuel. Un univers, un sens à la fois. Firmware 1.44 testé en DMX seul.",
          ENTTEC_USB, (43, 48), "70304 DMX Pro Interface Bundle pack VCP FTDI"),
    Model("ent-open", "ENTTEC", "Open DMX USB", DIRECT, (OPEN, OLA), 1,
          "70303 · Sortie seule. Le pilote série doit gérer 250 000 bit/s, 8N2 et BREAK. Cadence produite par le poste.",
          ENTTEC_USB, (40, 46), "70303 Open DMX Interface Bundle pack FTDI"),
    via("ent-mk2", "ENTTEC", "DMX USB Pro Mk2", ENTTEC_USB,
        "70314 · Plugin usbserial. Associe chaque sortie dans OLA, un univers par ligne. Double sortie directe non intégrée.",
        aliases="70314 USB Pro Mk II 2"),
    node("ent-ode3", "ENTTEC", "ODE Mk3", 2, ENT+"ode-mk3", 32, aliases="70407 ODE MK III"),
    *(node("ent-ode1-"+num, "ENTTEC", "Open DMX Ethernet Mk1"+suffix, 1,
           LEGACY+"open-dmx-ethernet-mk1-ode-7030570306-legacy-product",
           routes=(ART,), aliases="ODE Mk1 "+num)
      for num, suffix in (("70305", ""), ("70306", " PoE"))),
    *(node("ent-ode2-"+num, "ENTTEC", "ODE Mk2"+suffix, 1, ODE2,
           aliases="Open DMX Ethernet Mk2 "+num)
      for num, suffix in (("70405", ""), ("70406", " PoE"))),
    node("ent-din", "ENTTEC", "DIN Ethergate", 2,
         "https://cdn.enttec.com/pdf/assets/71030/71030_DIN_ETHERGATE_USER_MANUAL.pdf", aliases="71030"),
    node("ent-storm8", "ENTTEC", "Storm 8", 8, LEGACY+"storm-8-70055-legacy-product", aliases="70055"),
    node("ent-din2", "ENTTEC", "DIN Ethergate Mk2", 2, ENT+"din-ethergate-mk2",
         hint="Deux univers DMX en mode normal. Le mode Overdrive nécessite du matériel et des réglages spécifiques.",
         aliases="71031"),
    node("ent-storm10", "ENTTEC", "Storm 10", 10, ENT+"storm-10"),
    node("ent-octo3", "ENTTEC", "OCTO Mk3", 32, ENT+"octo-mk3", output="Pixels",
         hint="Données réseau vers pixels SPI. Configure le type de ruban et l’ordre des couleurs sur le contrôleur."),
    node("ent-pixmini2", "ENTTEC", "Pixelator Mini Mk2", 128, ENT+"pixelator-mini-mk2", output="Pixels",
         hint="Sortie vers des modules pixels. Répartis les univers en lignes de 16 au maximum."),
    node("ent-splay", "ENTTEC", "S-PLAY SP1-1", 32, ENT+"s-play-sp1-1", output="Capture",
         hint="Pour la réception des univers par le S-PLAY. Son enregistrement et ses déclencheurs restent à configurer sur place."),
    passive("ent-dsplit", "ENTTEC", "D-Split", "https://www.enttec.com/products/",
            "Le répartiteur duplique la même ligne DMX. Les branches partagent les adresses.", chain=True),
    passive("ent-rds4", "ENTTEC", "DIN RDS4 Mk2", ENT+"din-rds4-mk2",
            "Répartiteur DMX / RDM. Il ne crée aucun univers supplémentaire.", chain=True),
    passive("ent-emu", "ENTTEC", "EMU Hardware Interface", ENT+"emu-hardware-interface",
            "Le fabricant décrit la liaison avec EMU. La prise Ethernet ne suffit pas à établir une entrée Art-Net.", aliases="70681"),
    passive("ent-io", "ENTTEC", "I/O Extender", ENT+"io-extender",
            "Extension d’entrées et de relais du S-PLAY. Pour enregistrer des univers, choisis le contrôleur S-PLAY.", aliases="70096"),
    passive("ent-dinpix", "ENTTEC", "DIN Pixie", ENT+"din-pixie",
            "En mode d’entrée DMX, le contrôleur convertit les niveaux vers SPI. Son API USB vers pixels est distincte.", chain=True),
    *(node("ent-"+slug, "ENTTEC", model, span, ENT+slug, output="Pixels",
           hint="Réception réseau pour les pixels. Vérifie sur le contrôleur le câblage, le sens des ports et la plage de chaque sortie.")
      for slug, model, span in (("octo-mk2", "OCTO Mk2", 16), ("octo-lite", "OCTO Lite", 8),
                                ("pixelator-mini", "Pixelator Mini", 32))),
    *(node("ent-"+slug, "ENTTEC", model, span, ENT+slug, output="Capture",
           hint="Entrée pour enregistrement réseau. Sélectionne le mode de capture sur le S-PLAY. Vérifie la limite du firmware.")
      for slug, model, span in (("s-play-lite", "S-PLAY Lite", 16), ("s-play-mini", "S-PLAY Mini", 2))),
    *(node("ch-"+slug, "ChamSys", "GeNetix "+name, ports,
           ("https://uk.chamsyslighting.com/product/" if slug == "gn5" else CHAM)+"genetix-"+slug+"/", ref,
           hint="Utilise le réseau et règle les ports en sortie DMX. La liaison USB avec MagicQ est distincte.",
           aliases=f"{ports} Port Node")
      for slug, name, ports, ref in (("gn2", "GN2", 2, 11), ("gn5", "GN5", 5, 30),
                                     ("gn10", "GN10", 10, 0), ("gn4ip", "GN4IP", 4, 0))),
    *(passive("quickq-"+n+"plus", "ChamSys", f"QuickQ {n}+", CHAM+f"quickq-{n}-plus/",
              "Console autonome. L’émission réseau annoncée pour la console ne prouve pas la conversion d’une entrée GrandFA.",
              ref, f"Quick Q {n} Plus")
      for n, ref in (("10", 9), ("20", 7), ("30", 5))),
    passive("ch-compact", "ChamSys", "MagicQ Compact Connect", CHAM+"magicq-compact-connect/",
            "Surface de contrôle pour MagicQ. La prise en charge des commandes et des sorties physiques demande une intégration spécifique.", 15),
    *(passive("ch-magic-"+name.lower(), "ChamSys", "MagicQ MagicDMX "+name, CHAM+"magicdmx-"+name.lower()+"/",
              "Clé USB conçue pour MagicQ. Il manque un accès documenté aux trames depuis un logiciel tiers.",
              ref, "Magic DMX "+name+" Dongle")
      for name, ref in (("Full", 41), ("Basic", 0))),
    *(node("obs-"+slug, "Obsidian", "NETRON "+name, ports, OBS+slug, ref,
           hint="Sélectionne les sources réseau et le routage de chaque sortie dans NETRON. Vérifie la fusion.",
           aliases="Obsidian Control Systems "+name)
      for slug, name, ports, ref in (("en4", "EN4", 4, 27), ("en6-ip", "EN6 IP", 6, 19), ("en12", "EN12", 12, 29))),
    node("obs-rdm10", "Obsidian", "NETRON RDM10", 2, OBS+"rdm-10", 17,
         hint="Utilise le nœud intégré à deux univers. Répartis-les sur les dix sorties. La configuration RDM reste séparée."),
    passive("obs-nx", "Obsidian", "NX DMX", OBS+"nx-dmx",
            "Interface USB de l’écosystème ONYX. Le pilote ONYX ne définit pas à lui seul un protocole USB pour GrandFA.", 24),
    *(node("showtec-"+str(n)+"-"+str(pin), "Showtec", f"NET-{n}/{pin}"+(" Pocket" if n == 2 else ""),
           n, SHOWTEC, ref, hint=f"{n} sorties XLR {pin} broches. Choisis le sens réseau vers DMX et vérifie le protocole du firmware.")
      for n, pin, ref in ((2, 3, 33), (2, 5, 31), (8, 3, 28), (8, 5, 50))),
    *(node("showtec-"+m.lower(), "Showtec", "NET-2 "+m, 2, SHOWTEC) for m in ("Panel", "Install")),
    *(node(f"botex-net8-{pin}", "Botex", f"NETcon 8-{pin}", 8,
           STAGE+"464561_c_464561_464598_v4_en_online.pdf", ref,
           hint=f"Huit sorties XLR {pin} broches. Vérifie le sens, les adresses d’univers et le maintien des niveaux à la perte du réseau.")
      for pin, ref in ((3, 37), (5, 34))),
    passive("botex-lumos", "Botex", "LUMOS I", STAGE+"598130_c_598130_en_online.pdf",
            "Console. Confirme la référence exacte et la possibilité d’affecter une entrée réseau externe à ses sorties.", 6, "Lumos 1"),
    passive("botex-led", "Botex", "LED Stripe All-in-One Control", STAGE+"554122_v2_r2_en_online.pdf",
            "Récepteur DMX pour ruban. Fais correspondre adresse et mode 4 ou 9 canaux avec la fiche du ruban.", 12,
            "LED strip one control", chain=True),
    *(node("sw-"+n+b.lower(), "Swisson", f"XND-{n}{b}", int(n), SWISSON, ref,
           hint="Vérifie la direction de chaque port et son univers. Le câblage dépend de la variante du boîtier.",
           aliases="ENode Ethernet Node 19 pouces")
      for n, b, ref in (("8", "R5", 26), ("8", "R3", 0), ("8", "R8", 0), ("4", "R5", 0), ("4", "R3", 0),
                        ("4", "R8", 0), ("4", "B5", 0), ("4", "B3", 0), ("4", "B8", 0))),
    *(node("ma-node"+str(n), "MA Lighting", f"grandMA3 onPC {n}Port Node {k}k PoE", n,
           MA_NODES, ref, hint="Passerelle en mode Art-Net ou sACN uniquement. Aucune session MA-Net ni activation de paramètres.",
           aliases=f"grandma onPC {n} Port Node {k}k PoE")
      for n, k, ref in ((2, 2, 35), (4, 4, 0), (8, 4, 0))),
    node("ma-din", "MA Lighting", "grandMA3 4Port Node DIN-Rail", 4, MA_NODES,
         hint="Mode réseau vers DMX uniquement. Aucune session MA-Net."),
    passive("ma-process", "MA Lighting", "grandMA3 processing unit M",
            "https://www.malighting.com/product/grandma3-processing-unit-m-4010510/",
            "Processeur grandMA3. Un connecteur réseau ne démontre pas un mode passerelle indépendant.", 4,
            "processing unit M used occasion"),
    *(passive("ma-key"+end.strip(), "MA Lighting", "grandMA3 onPC DMX-key"+end, MA_KEYS,
              "Interface prévue pour grandMA3 onPC. Le mode USB Pro d’ENTTEC ne convient pas à cette clé.", ref,
              "grandma onPC DMX key"+end)
      for end, ref in (("", 45), (" starter", 47))),
    *(node(f"etc-mk2-{n}", "ETC", f"Response Mk2 · {n} Port", n,
           "https://www.etcconnect.com/products/networking/response-mk2/features.aspx",
           routes=(SACN,), hint="Règle la sortie en sACN. Vérifie l’univers de départ et la priorité sur chaque port.",
           aliases="Electronic Theatre Controls E1.31")
      for n in (1, 2, 4, 8)),
    node("etc-net3-4", "ETC", "Net3 4-Port Gateway", 4,
         "https://www.etcconnect.com/Products/Legacy/Networking/Net3-4-Port-Gateway/Features.aspx",
         routes=(SACN,), hint="Sélectionne sACN en mode Net3. Vérifie les quatre affectations et le sens de chaque port."),
    node("etc-2", "ETC", "2-Port Gateway", 2,
         "https://www.etcconnect.com/Products/Legacy/Networking/Gateways/2-Port/Features.aspx",
         routes=(SACN,), hint="Sélectionne le mode sACN et la sortie DMX sur le boîtier."),
    node("eu-dxt1", "Eurolite", "DXT PoE Art-Net Node I", 1,
         "https://www.steinigke.de/download/70064854-Anleitung-136234-1.000-eurolite-dxt-poe-art-net-node-i-de_en.pdf",
         23, routes=(ART,), hint="Confirme la version I et sélectionne le sens Art-Net vers DMX.", aliases="70064854"),
    node("eu-dxt2", "Eurolite", "DXT DMX Pixel Art-Net Node II", 2,
         "https://www.steinigke.de/mpn70064851-eurolite-dxt-dmx-pixel-art-net-node-ii.html",
         routes=(ART,), aliases="70064851"),
    via("eu-mk2", "Eurolite", "USB-DMX512 PRO Interface MK2", OLA_USB,
        "Plugin usbdmx. Détection MK2 désactivée par défaut. Dans OLA, identifie précisément cette interface avant usage. Un port FTDI seul ne suffit pas.",
        42, "USB 512 Pro Interface MK2 USB DMX 512 MK II"),
    via("eu-pro", "Eurolite", "USB-DMX512 PRO", OLA_USB,
        "Plugin usbdmx pour la version PRO d’origine. Vérifie la variante. Le câble PRO et la MK2 sont distincts."),
    via("eu-wifi", "Eurolite", "freeDMX Wi-Fi",
        "https://github.com/OpenLightingProject/ola/blob/master/plugins/usbdmx/README.md",
        "Plugin usbdmx, selon version d’OLA. Vérifie que le boîtier est reconnu avant tout routage."),
    passive("eu-update", "Eurolite", "USB-DMX512 Interface / Update-Ad",
            "https://www.steinigke.de/en/data/mpn51860118-eurolite-usb-dmx512-interface-update-adaptor.pdf",
            "Adaptateur 51860118. Pilote de sortie à identifier. Aucune opération de mise à jour du matériel.", 20, "51860118 Update Adaptor"),
    passive("eu-cable", "Eurolite", "USB-DMX512 PRO Cable Interface",
            "https://www.steinigke.de/en/data/mpn51860122-eurolite-usb-dmx512-pro-cable-interface.pdf",
            "Câble 51860122 à processeur intégré. La prise en charge OLA du boîtier PRO ne suffit pas à identifier ce câble.",
            21, "51860122 USB 512 Pro Cable Interface"),
    passive("eu-wireless", "Eurolite", "QuickDMX Wireless Transceiver",
            "https://www.steinigke.de/mpn70064703-eurolite-quickdmx-funksender-empfaenger.html",
            "Place l’émetteur après la sortie DMX. Utilise un récepteur QuickDMX appairé côté projecteur.", 3,
            "70064703 transceiver sans fil", chain=True),
    passive("eu-usbtr", "Eurolite", "QuickDMX USB Wireless T/R",
            "https://www.steinigke.de/download/51913863-Anleitung-120846-1.000-eurolite-led-fld-1508-uv-panel-de_en.pdf",
            "Accessoire pour une prise QuickDMX compatible. Vérifie le sens et le matériel hôte. Aucune sortie USB d’ordinateur établie.", 8,
            "USB wireless TR"),
    passive("ent-splay-nano", "ENTTEC", "S-PLAY Nano", ENT+"s-play-nano",
            "Enregistrement d’un univers en entrée DMX physique. Le choix de la source et le lancement de la capture se font sur le S-PLAY.", chain=True),
    *(node("obs-"+slug, "Obsidian", "NETRON "+name, count, OBS+slug)
      for slug, name, count in (("ep4", "EP4", 4), ("ep1", "EP1", 1), ("ep2", "EP2", 2),
                                ("en6d", "EN6D", 6), ("en12i", "EN12i", 12))),
    *(node("clen-"+slug, "CLENLED", name, ports * 4, url, output="Pixels",
           hint=f"{ports} ports. Estimation RVB à 170 pixels par univers et 680 par port. Vérifie la puce, l’ordre des couleurs et la limite du contrôleur.",
           aliases=alt)
      for slug, name, ports, url, alt in (
          ("an804pro", "AN804PRO", 8, "https://www.clenled.com/controller/an804pro-artnet%26rdm-controller.html", "CL-AN804PRO"),
          ("804ps", "CL-804PS", 8, "https://www.clenled.com/controller/-cl-804ps-art-net-controller.html", "CL804PS"),
          ("an804ps", "CL-AN804PS", 8, "https://www.clenled.com/web/index.php?classid=87&id=287&lanstr=en&topclassid=16", "3U"),
          ("404r", "CL-404R", 4, "https://clenled.com/controller/cl-404r-artnet-rdm-controller.html", "CL404R"),
          ("c1000f4", "CL-C1000F4", 4, "https://www.clenled.com/controller/cl-c1000f4-four-port-waterproof-controller.html", "C1000F4"),
          ("an404", "AN404", 4, "https://www.clenled.com/web/index.php?classid=87&id=221&lanstr=en&topclassid=16", "CL-AN404"),
      )),
    node("cameo-node1", "Cameo", "NODE 1", 1, "https://www.cameolight.com/en/dmx-tools/node-1-clnode1",
         routes=(ART,), hint="Art-Net via la carte réseau USB-C du NODE 1. Utilise son interface réseau sur le poste.", aliases="CLNODE1"),
    *(passive("cameo-"+suffix, "Cameo", name, "https://www.cameolight.com/en/dmx-controller/dvc-"+suffix+"-cldvc"+suffix,
              "La fiche décrit l’usage avec Daslight. Un pilote système seul ne définit pas le protocole de sortie USB.",
              ref, "Daslight CLDVC"+suffix)
      for suffix, name, ref in (("d5", "DVC D5", 10), ("pro", "DVC PRO", 38))),
    *(passive("das-"+suffix.lower(), "Daslight", "DVC "+suffix, DVC,
              "L’Art-Net émis par le logiciel ne prouve pas une entrée réseau de la boîte. Protocole USB tiers à confirmer.",
              ref, "DVC"+suffix+" SUT")
      for suffix, ref in (("Fun", 13), ("Gold", 14), ("GZM", 0))),
    passive("lr512", "Light Rider", "LR512 WiFi DMX Interface", "https://www.lightrider.com/",
            "L’application possède sa propre liaison Wi-Fi. Il manque une entrée DMX sur IP documentée ou une API USB exploitable.", 16),
    passive("sun-sushi", "Sunlite", "SUSHI USB-DMX", "https://www.dmxsoft.com/",
            "Relève la version exacte, notamment SUSHI-Z1. L’ancien plugin OLA USBDMX2 vise un autre boîtier.",
            22, "SUSHI-Z1 SUT Nicolaudie"),
    *(passive("sun-"+code.lower(), "Sunlite", code+" "+name, SUN,
              "La licence et les sorties du logiciel Sunlite Suite ne confirment pas une entrée GrandFA. API de sortie à établir.",
              ref, "Sunlite Suite 3 Nicolaudie SUT "+code)
      for code, name, ref in (("FC", "First Class Interface", 49), ("BC", "Basic Class", 0), ("EC", "Economy Class", 0))),
    via("sun-usbdmx2", "Sunlite", "USBDMX2", OLA_USB,
        "Plugin usbdmx pour le modèle USB DMX2 historique uniquement. Ne pas confondre avec SUSHI et les boîtiers Suite."),
    *(passive("avo-t"+str(n), "Avolites", f"T{n}+ Titan & Prism", f"https://www.avolites.com/product/t{n}-plus/",
              "Interface et activation pour Titan ou Prism. Aucune API de sortie GrandFA confirmée pour cette version.", ref, f"T{n} Plus")
      for n, ref in ((1, 25), (2, 18))),
    passive("amaran-5", "Amaran", "USB-C to 5-Pin DMX Adapter",
            "https://help.aputure.com/migration/en/usb-dmx-adapters",
            "Adaptateur côté projecteur amaran compatible. Sa fiche USB-C se branche au luminaire. Prévois une sortie DMX distincte.",
            36, "USB to 5 Pin adaptateur 5 broches", chain=True),
    *(passive(f"stair-{pin}", "Stairville", f"DMX Splitter 8 USB {pin} pin",
              STAGE+"414203_c_414203_461295_v2_r1_en_online.pdf",
              "Répartit la ligne DMX sur huit branches. Les prises USB fournissent de l’alimentation. Un univers commun.",
              ref, f"DMX Splitter USB {pin} pin", chain=True)
      for pin, ref in ((3, 44), (5, 39))),
    passive("limbic", "Limbic Media", "MaestroDMX", "https://maestrodmx.com/products/maestrodmx",
            "Contrôleur autonome. Les sorties pour projecteurs ne suffisent pas à établir une entrée pour les univers de GrandFA.", 1),
    passive("moon2", "LumenRadio", "MoonLite²", "https://lumenradio.com/products/moonlite2/",
            "Émetteur CRMX ou W-DMX alimenté en DMX. Appaire le récepteur côté projecteur. Pas de pilotage Bluetooth direct.", 2,
            "MoonLite 2 CRMX W-DMX", chain=True),
    passive("moon", "LumenRadio", "MoonLite", "https://lumenradio.com/products/moonlite/",
            "Utilise un émetteur DMX puis une liaison CRMX appairée. Bluetooth direct à étudier.", chain=True),
    via("lr-nova", "LumenRadio", "CRMX Nova TX USB", OLA_SERIAL,
        "Plugin usbserial. Vérifie la variante TX USB et l’appairage du récepteur dans le système CRMX.", output="Radio"),
    node("lr-aurora", "LumenRadio", "Aurora", 1, "https://lumenradio.com/products/aurora/", output="Radio",
         hint="Réception sur le Wi-Fi de l’Aurora. Choisis le mode émission CRMX et vérifie l’appairage."),
    node("lr-stardust", "LumenRadio", "Stardust", 8, "https://lumenradio.com/products/stardust/", output="Radio",
         hint="Utilise l’entrée réseau puis l’émetteur CRMX. Associe chaque sortie radio à son univers sur le boîtier."),
    passive("etc-gadget", "ETC", "Gadget II", "https://www.etcconnect.com/Products/Networking/Gadget-II/Features.aspx",
            "Interface USB pour les logiciels ETC. Aucune liaison USB native vers GrandFA établie.", aliases="Gadget 2 ETCnomad"),
)
BY_KEY = {m.key: m for m in MODELS}
BRANDS = tuple(sorted({m.brand for m in MODELS}, key=str.casefold))


def norm(s):
    s = unicodedata.normalize("NFKD", s.casefold()).replace("+", "plus").replace("œ", "oe")
    return "".join(c for c in s if c.isalnum())


@lru_cache(maxsize=len(MODELS))
def index(m):
    title = norm(m.title)
    return title, norm(m.name), " ".join((title, norm(m.aliases), norm(m.kind), norm(m.status),
                                         norm(" ".join(m.routes)), norm(m.brand), norm(m.output), m.plugin))


def search(query="", brand="", category="", *, outputs_only=False, upstream_of=None):
    """Accent, tirets, espaces, ordre des mots et + / Plus n'identifient jamais un port."""
    query = query[:120].strip()
    needle = norm(query)
    words = tuple(filter(None, map(norm, query.split())))
    ref = int(query[1:]) if re.fullmatch(r"#[0-9]{1,3}", query) else None
    if query.startswith("#") and ref is None:
        return ()
    results = []
    for m in MODELS:
        if outputs_only and (not m.routes or not m.dmx_port):
            continue
        if upstream_of is not None and not feeds(m, upstream_of):
            continue
        if brand and m.brand != brand:
            continue
        if category and category not in (m.status, m.kind, *m.routes):
            continue
        title, model, terms = index(m)
        if ref is not None:
            if ref not in m.refs:
                continue
        elif needle and needle not in terms and not all(word in terms for word in words):
            continue
        if needle and needle in (model, title):
            score = 0
        elif needle and m.routes and needle == norm(m.routes[0]) and m.routes[0] in (PRO, OPEN):
            score = 1
        elif needle and needle in title:
            score = 2
        else:
            score = 3
        results.append((score, title, m.key))
    return tuple(BY_KEY[k] for _, _, k in sorted(results))


def feeds(candidate, downstream):
    """Un récepteur de pixels n'a pas d'entrée Art-Net indépendante."""
    if downstream.status == CHAIN:
        return bool(candidate.routes) and candidate.dmx_port
    return downstream.status == PAIRED and candidate.key in downstream.upstream


def natural(raw, upper, label):
    if not isinstance(raw, str) or not re.fullmatch(r"[0-9]{1,5}", raw) or not 1 <= int(raw) <= upper:
        raise ValueError(f"{label} entre 1 et {upper}.")
    return int(raw)


@dataclass(frozen=True)
class Plan:
    model: Model
    route: str
    first: int
    count: int

    def __post_init__(self):
        m = self.model
        if BY_KEY.get(m.key) is not m or self.route not in m.routes:
            raise ValueError("Choisis un mode documenté pour ce modèle.")
        if type(self.first) is not int or type(self.count) is not int or not 1 <= self.first <= 32768:
            raise ValueError("Univers de départ invalide.")
        if not 1 <= self.count <= min(16, m.span) or self.last > 32768:
            raise ValueError("Plage hors des capacités du profil ou de la ligne.")

    @property
    def last(self):
        return self.first + self.count - 1

    @property
    def span(self):
        return f"U{self.first}" if self.count == 1 else f"U{self.first} à U{self.last}"

    @property
    def network(self):
        return self.route in NETWORK

    def summary(self):
        if self.route == ART:
            start, end = self.first - 1, self.last - 1
            addr = str(start) if start == end else f"{start} à {end}"
            return f"{self.span} → Art-Net {addr} · UDP 6454 · vérifier la numérotation du nœud."
        if self.route == SACN:
            return f"{self.span} → mêmes numéros en sACN · UDP 5568 · vérifier le CID du poste."
        if self.route == OLA:
            return f"{self.span} → OLA en local · pilote {self.model.plugin} · une ligne par univers."
        return f"{self.span} → {self.route} · le choix du port reste manuel."


def plan(key, route, first, count):
    m = BY_KEY.get(key)
    if not m or route not in m.routes:
        raise ValueError("Choisis un modèle et une sortie disponibles.")
    return Plan(m, route, natural(first, 32768, "Premier univers"),
                natural(count, min(m.span, 16), "Nombre d’univers"))


def sections(key, route, first, count, *, downstream=None):
    """Découper en lignes que le moteur sait réellement enregistrer, sans écriture."""
    m = BY_KEY.get(key)
    if not m or route not in m.routes:
        raise ValueError("Choisis un modèle et une sortie disponibles.")
    limit = min(128, m.span)
    if downstream is not None:
        if not feeds(m, downstream):
            raise ValueError("Cette sortie ne dessert pas le récepteur choisi.")
        if downstream.status == CHAIN:
            limit = 1
    start = natural(first, 32768, "Premier univers")
    size = natural(count, limit, "Nombre d’univers")
    if start + size - 1 > 32768:
        raise ValueError("Le dernier univers dépasse 32 768.")
    return tuple(Plan(m, route, start + offset, min(16, size - offset))
                 for offset in range(0, size, 16))


def beta_note(model, outcome, route="", version="", platform=""):
    """Brouillon sans adresse, port, numéro de série, identifiant ni spectacle."""
    if outcome not in REPORTS or route and route not in model.routes:
        raise ValueError("Choix de compte rendu invalide.")
    return "\n".join(("GrandFA · retour de bêta", f"Édition · {version or 'à préciser'}",
                      f"Système · {platform or 'à préciser'}", f"Appareil · {model.title}",
                      f"Liaison · {route or model.status}" + (f" / {model.plugin}" if route == OLA else ""),
                      f"Résultat · {outcome}",
                      "Version du pilote ou du firmware · ", "Fonctions essayées · ",
                      "Résultat attendu et résultat observé · ", "Étapes pour reproduire · ",
                      "Retirer les identifiants, adresses et numéros de série avant partage."))
